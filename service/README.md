# Storm rebooking service

Suggests a new flight for every cancelled booking. It never tickets anything: every option is for an agent to commit. Behaviour comes from [`../REBOOKING_SPEC.md`](../REBOOKING_SPEC.md) plus the build rules for this stage; where the two conflict, it is listed under [Conflicts with the spec](#conflicts-with-the-spec).

Eligibility, seat matching, ranking and splits are deterministic Python. A `:free` OpenRouter model is used only to draft passenger messages, and only when `DRAFT_MESSAGES=true`.

## Layout

| Path | What it does |
|---|---|
| `src/rebooking/loading.py` | CSV parsing, typed rows, policy file |
| `src/rebooking/eligibility.py` | Quarantine, `cancelled`, `no_capacity`, status, window, earliest-departure floor, party capacity |
| `src/rebooking/splitting.py` | Sit-together detection, companion pairs, same-flight seat groups |
| `src/rebooking/matching.py` | Ranking, together vs split, status per booking |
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

.venv/bin/python -m rebooking run > run.json          # all bookings, JSON to stdout
.venv/bin/python -m rebooking run --lap-infant BKG-10023
.venv/bin/uvicorn rebooking.api:app --port 8000       # API
.venv/bin/python -m pytest                            # tests; the storm-file test runs when the CSV vars are set
```

Quarantined rows are logged to stderr as well as returned in the summary.

### API

All routes except `/health` need `Authorization: Bearer <Supabase access token>` for a user whose `app_metadata.role` is `agent`.

| Route | Returns |
|---|---|
| `GET /health` | `{"status": "ok"}` |
| `POST /runs` | `{run_id, bookings: [...], summary}` for every booking. `run_id` is null unless `PERSIST=true`. |
| `GET /bookings/{booking_id}/options?lap_infant_confirmed=true` | One booking's object. The agent re-asks with `lap_infant_confirmed=true` after checking with the customer. |

## Environment variables

Nothing reads the repo-root `.env` automatically; export what you need.

| Variable | Required | Purpose |
|---|---|---|
| `POLICY_PATH` | yes | Storm policy YAML (`policy_id`, `travel_window`, `flight_rules.usable_flight_status`) |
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

**Flight eligibility.** Checks run in this order; the first that fails is the reason recorded.

| Code | Rule |
|---|---|
| `malformed_row` | Field count differs from the header, a datetime/number/boolean does not parse, seats or status blank, or adjacent seats exceed total. Quarantined with the raw line, never repaired. |
| `cancelled` | `flight_status` is `cancelled` after trimming and lower-casing. |
| `no_capacity` | `open_seats_total` is 0. A full flight is still operating, so an onward connection pointing at it is not marked cancelled. |
| `unusable_status` | Status not in the policy's `usable_flight_status`. |
| `outside_travel_window` | Departure date outside the policy's `travel_window`. |
| `before_earliest_acceptable` | Departs before `earliest_acceptable_departure`. Both are origin-local wall-clock times with no offset, compared as is. Equal is allowed. |
| `insufficient_party_capacity` | `open_seats_total` < seats needed. |
| `no_legal_split` | The adjacent block cannot hold every companion pair (infant in a seat, wheelchair passenger). |

Only flights on the booking's own origin–destination pair are listed in `excluded_flights`.

**Seating**

- Seats needed = `party_size`. With `travels_with_infant`, the search holds a seat for the infant and adds `infant_seat_unconfirmed`. An agent confirms a lap infant, then seats needed = `party_size − 1` (`lap_infant_confirmed`).
- Must sit together when `agent_note` says "sit together" or `travels_with_infant` is true. Then `open_seats_adjacent_max ≥ seats needed` too.
- Ranking: earliest departure after the floor. A weather-risk flight drops behind every no-risk flight the same day. For wheelchair or infant bookings it drops behind every no-risk flight in the window.
- At most 3 options.

**Splits** (same flight, seat groups)

- Only when no eligible flight has an adjacent block for the whole party (`no_adjacent_block_for_party`). Always `agent_review`.
- The seat file gives only the largest open block, so that is the one group known to be adjacent; the rest of the party is shown as single seats. A party of 4 gets `[3, 1]` with a block of 3 and `[2, 1, 1]` with a block of 2. It never claims `[2, 2]`, because a second pair is not in the data.
- Every companion pair must fit inside the adjacent block.
- Ranked by fewest groups, then earliest flight.
- Not-covered bookings (`waiver_eligible = false`) are never split (spec R-26): `manual_review` with `split_not_covered`.

**Status**

- `offered`: a flight meets every constraint and nothing needs a human.
- `agent_review`: a split, an unconfirmed infant seat, an onward connection, or an agent note the code does not act on.
- `manual_review`: no valid flight, a blank `waiver_eligible` (spec R-05), or a malformed booking row. `options` is empty.

## Conflicts with the spec

1. **Waiver expired.** The policy says the waiver ran through 23 Nov 2026. Spec R-01 routes every request after that date to RM with no options. The files carry no request date, so the service does not apply R-01; any call made today would be out of policy.
2. **What a split is.** The spec's split (R-22, R-23) puts part of the party on an earlier flight and the rest later, shown beside a together option. These build rules define a split as seat groups on one flight, proposed only when no flight seats the party together. The build rules are implemented; the spec's cross-flight split is not.
3. **Split beside the next together flight.** The build rules also say to show a split next to "the next flight that seats the party together". A split only exists when no flight in the window does, so there is nothing to show beside it, and the window is never widened to find one.
4. **Minors.** Spec R-24 and R-27 need a passenger list with adult/minor types and say no split without one. The files have only `party_size`, so splits are proposed (as the build rules ask) without the minor check. The agent confirming the split is the only safeguard.
5. **Adjacency for every party.** Spec R-20 looks for adjacent seats for every party. The build rules require them only for sit-together parties, which is what is built.
6. **Not built from the spec:** fare treatment (R-17 to R-19), connecting itineraries (R-14; bookings with an onward connection go to `agent_review`), split consent records and booking notes (R-31 to R-38), the atomic commit and revalidation (R-50 to R-54), and the fields the files lack (`delay_minutes`, `seat_map`, `inventory_as_of`, `passengers[]`).
7. **Names.** The spec's `confirmation_number`, `flight_number` and `open_fare_usd` are `booking_id`, `flight_no` and `base_fare_usd` in the data. The spec links `policy/den-nov-2026.yaml`; the file is at the repo root.

## Storm data result

140 bookings: 46 `offered`, 94 `agent_review`, 0 `manual_review`. The reasons overlap: 46 bookings have an agent note the code does not act on, 33 need a split, 27 have an unconfirmed infant seat and 27 have an onward connection. One seat row is quarantined: `WN1154,LAS,DEN,2026`.
