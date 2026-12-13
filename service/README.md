# Storm rebooking service

Suggests rebooking options for every cancelled booking. It never tickets anything: every option is for an agent to commit. Behaviour comes from [`../REBOOKING_SPEC.md`](../REBOOKING_SPEC.md). The service was first built from the [build prompt](#build-prompt) below; where that prompt and the current spec disagree, the spec wins and the prompt's rule is listed under [Build rules the spec overrides](#build-rules-the-spec-overrides).

Eligibility, seating, splits and fare treatment are deterministic Python. A `:free` OpenRouter model is used only to draft passenger messages, and only when `DRAFT_MESSAGES=true`.

## Layout

| Path | What it does |
|---|---|
| `src/rebooking/loading.py` | CSV parsing, typed rows, policy file |
| `src/rebooking/eligibility.py` | Quarantine and candidate rules R-10 to R-13 |
| `src/rebooking/matching.py` | Together options (R-20, R-21), display order, status per booking |
| `src/rebooking/splitting.py` | Cross-flight split search (R-22, R-24) |
| `src/rebooking/fares.py` | Fare treatment (R-17 to R-19b) |
| `src/rebooking/output.py` | Per-booking objects, audit rows, summary |
| `src/rebooking/messages.py` | `:free` model drafting with placeholders, timeouts, retries, template fallback |
| `src/rebooking/store.py` | Supabase reads, CSV ingest, run persistence (PostgREST, service-role key) |
| `src/rebooking/auth.py` | Supabase Auth check: signed-in user with `app_metadata.role = 'agent'` |
| `src/rebooking/api.py` | FastAPI app |
| `src/rebooking/__main__.py` | CLI (`run`, `ingest`) |
| `migrations/001_rebooking.sql` | Tables and row-level security |
| `tests/` | pytest unit tests |

## Running

```bash
cd service
uv venv .venv && uv pip install --python .venv/bin/python -e '.[test]'

export POLICY_PATH=../den-nov-2026.yaml
export CANCELLED_BOOKINGS_CSV=../files/cancelled_bookings_denver_storm_….csv
export FLIGHT_AVAILABILITY_CSV=../files/flight_seat_availability_….csv

.venv/bin/python -m rebooking run > run.json                 # all bookings, JSON to stdout
.venv/bin/python -m rebooking run --call-date 2026-11-20     # also apply R-01 (waiver expired)
.venv/bin/python -m rebooking run --lap-infant BKG-10023     # agent confirmed a lap infant (R-28)
.venv/bin/uvicorn rebooking.api:app --port 8000              # API
.venv/bin/python -m pytest                                   # tests; the storm-file test runs when the CSV vars are set
```

Quarantined rows are logged to stderr as well as returned in the summary.

### API

All routes except `/health` need `Authorization: Bearer <Supabase access token>` for a user whose `app_metadata.role` is `agent`.

| Route | Returns |
|---|---|
| `GET /health` | `{"status": "ok"}` |
| `POST /runs?call_date=YYYY-MM-DD` | `{run_id, bookings: [...], summary}` for every booking. `call_date` is optional; `run_id` is null unless `PERSIST=true`. |
| `GET /bookings/{booking_id}/options?lap_infant_confirmed=true&call_date=YYYY-MM-DD` | One booking's object. The agent re-asks with `lap_infant_confirmed=true` after checking with the customer. |

## Environment variables

Nothing reads the repo-root `.env` automatically; export what you need.

| Variable | Required | Purpose |
|---|---|---|
| `POLICY_PATH` | yes | Storm policy YAML (`policy_id`, `waiver.in_force_through`, `travel_window`, `flight_rules.usable_flight_status`) |
| `DATA_SOURCE` | no | `csv` (default) or `supabase` |
| `CANCELLED_BOOKINGS_CSV` | `csv` source, `ingest` | Cancelled bookings file |
| `FLIGHT_AVAILABILITY_CSV` | `csv` source, `ingest` | Seat availability file |
| `SUPABASE_URL` | `supabase` source, `PERSIST`, `ingest`, API auth | Project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | `supabase` source, `PERSIST`, `ingest` | Server-side key. Never ship it to a browser. |
| `SUPABASE_ANON_KEY` | API auth | Publishable key, used to verify access tokens |
| `PERSIST` | no | `true` writes the run, audit, results and drafts to Supabase |
| `DRAFT_MESSAGES` | no | `true` drafts one message per booking |
| `OPENROUTER_API_KEY` | no | Without it, every draft uses the template |
| `OPENROUTER_MODEL` | no | Must end in `:free`, otherwise the template is used |
| `OPENROUTER_TIMEOUT_SECONDS` | no | Per attempt, default 8 |
| `OPENROUTER_RETRIES` | no | Default 2, backoff 1 s then 2 s |

The repo-root `.env` uses `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. Map them to `SUPABASE_URL` and `SUPABASE_ANON_KEY`; the service-role key is not in that file.

## Supabase

1. Apply `migrations/001_rebooking.sql` (SQL editor, or `supabase db push`).
2. `python -m rebooking ingest` loads the two CSVs. Rows that fail parsing go to `quarantined_rows` with the raw line, never into the source tables.
3. Run with `DATA_SOURCE=supabase` and, to store the run, `PERSIST=true`.

Tables written per run: `rebooking_runs` (summary), `exclusion_audit` (every exclusion with its reason code; malformed rows keep the raw line), `quarantined_rows`, `rebooking_results` (one JSON object per booking), `drafted_messages` (kept apart so names and model text never sit in a result).

RLS is on for every table. Signed-in users read only when `app_metadata.role = 'agent'`. There are no write policies, so only the service role writes. Set the role with the Supabase admin API (`app_metadata`, not `user_metadata`, which users can edit themselves).

## Rules as built

**Routing.** Checked first; each returns `manual_review` with no options.

| Code | Rule |
|---|---|
| `waiver_expired` | R-01: the call date is after `waiver.in_force_through`. Checked only when a call date is passed. |
| `waiver_eligible_missing` | R-05: `waiver_eligible` is blank. Never inferred. |

**Flight exclusions.** Checks run in this order; the first that fails is the reason recorded.

| Code | Rule |
|---|---|
| `malformed_row` | Field count differs from the header, a datetime/number/boolean does not parse, seats or status blank, or adjacent seats exceed total. Quarantined with the raw line, never repaired. |
| `cancelled` | R-11: `flight_status` is `cancelled` after trimming and lower-casing. |
| `no_capacity` | `open_seats_total` is 0. A full flight is still operating, so an onward connection pointing at it is not marked cancelled. |
| `unusable_status` | R-11: status not in the policy's `usable_flight_status`. |
| `outside_travel_window` | R-13: departure date outside the policy's `travel_window`. |
| `before_earliest_acceptable` | R-12: departs before `earliest_acceptable_departure`. Both are origin-local wall-clock times with no offset, compared as written. Equal is allowed. |
| `insufficient_party_capacity` | A candidate with fewer open seats than the party needs, and not used in the split shown. |

Only flights on the booking's own origin–destination pair (R-10) are listed in `excluded_flights`.

**Seating** (spec 5.4)

- Seats needed = `party_size`. `travels_with_infant` adds `infant_seat_unconfirmed` and changes nothing else until the agent confirms a lap infant; then seats needed = `party_size − 1` (`lap_infant_confirmed`, R-28).
- R-20, together and adjacent: `open_seats_total` and `open_seats_adjacent_max` both at least the seats needed.
- R-21, together on one flight but not adjacent: shown only when it departs before the R-20 flight, or when no flight has an adjacent block (`no_adjacent_block_for_party`).
- Together options sort by earliest departure, then largest adjacent block.
- `weather_risk_flag`, `needs_wheelchair_assist` and `agent_note` are shown, never used to filter or rank (R-16, section 2.1, R-27).

**Splits** (R-22, R-24)

- Two or more candidate flights; each gets a passenger count of at least 1, within its open seats, summing to the seats needed.
- Fewest flights, then earliest final arrival. Counts fill the earliest flight first.
- Shown only when the first group leaves before the best together option: the R-20 flight, or the earliest R-21 flight when there is no R-20.
- Always `agent_review` with `split_consent_required` (R-31).
- Not-covered bookings are never split (R-26): `split_not_covered`, and `manual_review` if there is no together option either.

**Display** (spec step 4, R-23): at most 3 options, in this order: the earliest together option, the split, the next together option. `rank` is display order; neither together nor split is pre-selected, because `together_delay_threshold_hours` is null (OQ-01).

**Fare treatment** (spec 5.3), one `fare` object per option:

| `treatment` | When |
|---|---|
| `eligible_no_difference` | Eligible (R-19). `class_differs` shows a class difference, which is allowed (R-19a). |
| `collect` | Not covered, classes match, `base_fare_usd × seats needed − fare_paid_usd` is positive (R-17). |
| `lower_fare_confirm_with_lead` | Same formula, negative (R-18). |
| `no_difference` | Same formula, zero. |
| `class_mismatch_no_amount` | Not covered, classes differ: no amount computed (R-17a). |
| `fare_paid_missing` | Not covered, `fare_paid_usd` blank: no amount computed, nothing filled in. |

Loyalty tier is never read (R-19b).

**Status**

- `offered`: no split, no unconfirmed infant, and no fare action.
- `agent_review`: a split, an unconfirmed infant seat, or any fare treatment other than `eligible_no_difference` or `no_difference`.
- `manual_review`: R-01, R-05, no together option and no valid split (R-23a), or a malformed booking row. `options` is empty.
- An onward connection adds `onward_connection_unverified` (or `_cancelled`) and does not change status (R-14).

### Output object

```json
{
  "booking_id": "BKG-10005",
  "status": "agent_review",
  "party_size": 3,
  "seats_needed": 3,
  "options": [
    {
      "rank": 2,
      "type": "split",
      "rule": "R-22",
      "adjacent": null,
      "flights": [
        { "flight_no": "WN1071", "departure_datetime": "2026-11-19T17:10", "arrival_datetime": "2026-11-19T19:05",
          "seats_assigned": 2, "flight_status": "scheduled", "weather_risk": false,
          "open_seats_total": 3, "open_seats_adjacent_max": 2, "fare_class_open": "Anytime", "base_fare_usd": 277.0 }
      ],
      "group_sizes": [2, 1],
      "base_fare_usd": null,
      "weather_risk": false,
      "fare": { "treatment": "eligible_no_difference", "difference_usd": 0.0, "fare_class": "Wanna Get Away",
                "fare_class_open": ["Anytime", "Wanna Get Away Plus"], "class_differs": true,
                "message": "No fare difference. No change fee. Original fare carries over." }
    }
  ],
  "needs_agent_confirmation": true,
  "reason_codes": ["onward_connection_unverified", "split_consent_required"],
  "excluded_flights": [{ "flight_no": "WN1029", "reason": "before_earliest_acceptable" }]
}
```

Abbreviated: the split's second flight and the two together options are omitted. `base_fare_usd` at option level is set only for together options. No passenger name, agent note or drafted text is in this object.

## Conflicts and gaps

1. **R-01 needs the call date.** The extract has no request date, so R-01 runs only when a call date is passed. It is not defaulted to today: the waiver ended 23 Nov 2026, so any call made now routes all 140 bookings to RM.
2. **Hand-offs are a status, not a record.** `manual_review` stands in for the spec's RM and lead routing (R-05, R-23a, R-26, R-44). The drafted hand-off content (R-40 to R-44) and the `rm_handoff` record are not built.
3. **Split counts.** The spec fixes which flights a split uses but not how many go on each. The service fills the earliest flight first (three tonight, one next morning, as in INT-ROSALIND-01). T-06 expects 2 + 2, which only follows when the earlier flight has 2 open seats.
4. **"Next together option."** Read as the next R-20 flight after the first one, since R-21 is shown only before R-20. With no R-20 at all, it is the next R-21 flight.
5. **Not built:** split consent records (R-31), booking notes and documentation lines (R-34 to R-37), the atomic commit, revalidation and seat holds (R-50 to R-54), re-search with a later departure (step 5), refusal hand-off (R-33), and per-storm policy matching (R-04; the service loads the one file in `POLICY_PATH`).
6. **Agent note.** The spec shows it beside the options. It is not copied into the result object; the agent panel reads it from `cancelled_bookings`.
7. **Minors.** The spec prompt's fixed decision 8 says no child flies without an adult. Neither the build prompt nor the service enforces it: the extract has no ages (R-24), so the agent decides from `agent_note` (R-27) until OQ-06 is answered. The build prompt's only related rule was the wheelchair and infant companion rule below.

### Build rules the spec overrides

These rules from the build prompt were built first and then removed when the spec was revised. The revision was two prompts, run against the revised `REBOOKING_SPEC.md` and this README:

```
@REBOOKING_SPEC.md based on the changes here @service/README.md anything we need to change?
```

```
alright edit it
```

Rerunning the build prompt alone reproduces the first version, not this one; the table is the difference.

| Build rule | Spec rule now followed |
|---|---|
| Must sit together when `agent_note` says so or `travels_with_infant` is true; then require adjacent seats | 2.1, R-27: the note is never parsed. R-28: the infant flag only changes seat count after confirmation. R-20 and R-21 apply to every party. |
| Never auto-rebook a party whose together-constraint can't be met | No together-constraint exists; R-21 options are offered. |
| Weather-risk flights get a ranking penalty, deprioritised for wheelchair or infant bookings | R-16: a label only; never reranks. |
| Split = seat groups on one flight, fewest groups, largest adjacent block first, only when no flight has an adjacent block | R-22: a split spans flights, fewest flights then earliest final arrival, shown when someone leaves earlier than the together option. |
| Prefer the earliest flight where the whole party has seats, even if that means a split | R-22 and R-23: the earliest together option is always shown; a split is ranked by fewest flights then earliest final arrival, never preferred over it. |
| Never separate a wheelchair passenger or infant from their companion | 2.1: wheelchair is display-only. R-27: the agent decides; the extract has no per-passenger rows. |
| Show the split beside the next flight that seats the party together | Kept, as R-23's side-by-side display. |

Rules from the prompt the spec does not cover are kept: quarantine and the audit table, the three statuses and the output shape, the LLM rules, and the `no_capacity` exclusion.

## Build prompt

The prompt that produced the first version of this service, verbatim. It came after the spec prompt in the repo-root README.

```
Build the flight rebooking service described in REBOOKING_SPEC.md, using Supabase for the database (Postgres tables, auth, and row-level security). Follow the spec for anything not covered below; where they conflict, flag it rather than guessing.

## Candidate flight eligibility (deterministic code, upstream of all matching)
- Exclude flight_status = cancelled (normalize case/whitespace), reason `cancelled`.
- Exclude open_seats_total = 0, reason `no_capacity`. A full flight is still operating, so an existing onward_connection_flight_no pointing at it stays valid.
- Quarantine malformed rows (field count != header, unparseable datetimes, null seats/status), reason `malformed_row`. Never repair or default values. Fail closed and log the raw row.
- earliest_acceptable_departure is a hard floor: offer only flights with departure_datetime >= that value, compared in origin-airport local time. Exclude earlier flights with `before_earliest_acceptable`. Rank qualifying flights by earliest departure after the floor.
- Write every exclusion to an audit table with its reason code.

## Seating rules
- Party-aware capacity: open_seats_total >= party_size.
- If the party must sit together (agent_note says so, or travels_with_infant), also require open_seats_adjacent_max >= party_size.
- Never auto-rebook a party whose together-constraint can't be met. Send it to the agent queue with ranked options instead.
- If travels_with_infant is true, don't assume whether the infant needs a seat. Ask the agent to confirm (lap infant => seats needed = party_size - 1).
- A booking with no valid flight at all goes to manual review. Never relax a filter to find one.
- Weather_risk_flag flights are allowed with a ranking penalty, and deprioritized for wheelchair-assist or infant bookings.

## Splitting a party when no flight seats them together (proposed, confirm)
- Only propose a split when no eligible flight has enough adjacent seats. Never auto-approve it; an agent must confirm.
- Keep the whole party on one flight, and use the fewest groups (3+1 beats 2+2).
- Fill the largest adjacent block first, and prefer the earliest flight where the whole party has seats, even if that means a split.
- Never separate a passenger who needs wheelchair assist, or an infant, from their companion.
- Show the agent the split option alongside the next flight that seats the party together, and let them choose.

## LLM use via OpenRouter (proposed, confirm)
- Models whose id ends in :free may be used only for non-decisional text, such as drafting passenger messages or summarizing agent notes.
- Never use any LLM for eligibility, seat matching, ranking, or split decisions. That stays deterministic code.
- Free models are rate-limited and unreliable: use timeouts and retries, then fall back to a template message. A model failure must never block a rebooking.
- Strip PII (names, booking IDs) from prompts sent to free-tier models, since their data handling is weaker. Use placeholders and fill them in afterward.

## What to hand back

### Per-booking output
For each booking_id, the service returns one JSON object. One object per booking, no omissions, even when nothing could be offered.

{
  "booking_id": "BKG-10023",
  "status": "offered | agent_review | manual_review",
  "party_size": 4,
  "seats_needed": 4,
  "options": [
    {
      "rank": 1,
      "type": "together | split",
      "flights": [
        { "flight_no": "WN1140", "departure_datetime": "2026-11-21T14:50", "seats_assigned": 3 }
      ],
      "group_sizes": [3, 1],
      "base_fare_usd": 151.0,
      "weather_risk": false
    }
  ],
  "needs_agent_confirmation": true,
  "reason_codes": ["no_adjacent_block_for_party"],
  "excluded_flights": [
    { "flight_no": "WN1006", "reason": "before_earliest_acceptable" }
  ]
}

- status: `offered` only when a flight meets every constraint with no agent decision needed. `agent_review` covers splits, infant-seat ambiguity, and any option needing a human. `manual_review` means no valid flight exists.
- options: ranked, best first, at most 3. Empty array when status is `manual_review`.
- reason_codes use the same codes as the audit table (cancelled, no_capacity, malformed_row, before_earliest_acceptable, and so on) plus the seating codes.
- excluded_flights is the per-booking exclusion trail, kept so an agent can see why a flight was never offered.
- Do not return passenger names or LLM-drafted text in this object. Drafted messages are stored separately, keyed by booking_id.

### Aggregate output
Also return a summary: counts per status, counts per reason code, and the list of booking_ids sent to manual_review. Include the list of quarantined seat-file rows (for example WN1154) with the raw line.

### Where the code goes
Put all code in `rebooking_service/` at the repo root (placeholder, change if needed):
- rebooking_service/ with src/ (loading, eligibility, matching, splitting, output), tests/, migrations/ (Supabase SQL), and a README.md.
- Write unit tests for each rule: cancelled, full, malformed row, the earliest-departure floor, adjacent seating, and the split policy. Include one test using BKG-10023 (party of 4 going DEN to HOU, no flight with 4 adjacent seats).
- Don't hardcode file paths or credentials. Read them from environment variables, and list them in the README.
- When finished, report what you built, what you tested, and anything in REBOOKING_SPEC.md you couldn't follow.

Change rebooking_service/ to service/ before you run it, because the project's fixed repo layout puts the FastAPI code in a service folder
```

### Choices the prompt left open

Decisions made while building that neither the prompt nor the spec settles:

- The service is Python and FastAPI because of the `service/` layout note; it reads the CSVs directly or the Supabase tables (`DATA_SOURCE`).
- Malformed rows also include an unparseable boolean or money value and adjacent seats above total.
- Drafting runs only with `DRAFT_MESSAGES=true`, so a run does not make one model call per booking by default.
- Agents are identified by `app_metadata.role = 'agent'` in Supabase Auth.

## Storm data result

140 bookings: 68 `offered`, 72 `agent_review`, 0 `manual_review`. 59 bookings get a split beside their together options; 27 have an unconfirmed infant seat (20 of them also have a split); 6 are not covered, all needing a fare action. 27 carry an onward connection flag. One seat row is quarantined: `WN1154,LAS,DEN,2026`. With `--call-date` set to any date after 23 Nov 2026, all 140 go to `manual_review` with `waiver_expired`.
