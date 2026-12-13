# Storm Rebooking Assistant: Specification

Version 0.1 · 24 November 2026 · Owner: Chidi

**Sources.**
- Storm Travel Waiver Fare Rules Bulletin, Denver, November 2026 (cited as clause numbers, e.g. *2.4*).
- Denver Storm Rebooking Handle-Time Readout, 18 Nov 2026 (cited as *readout*).
- Call logs CL-001 to CL-060 (cited by call ID).
- Agent interview INT-ROSALIND-01 (cited by timestamp).

**Policy values** live in [`den-nov-2026.yaml`](den-nov-2026.yaml). This document describes behaviour; the policy file holds the numbers and dates.

---

## 1. Purpose and scope

Contact-center agents rebook passengers whose flights were cancelled by a storm. In the Denver November 2026 storm, a clean call took 14.3 min on average (median 13.0, n=51, readout). Three steps took 75% of that time: Find Open Flights (5.4), Check Waiver Rules (3.0) and Reseat Party (2.3, rising to 7.1 for parties of 3+).

The assistant removes those three steps from the agent's hands:
- It searches every qualifying flight at once.
- It works out the fare treatment from the record and the policy file.
- It proposes seating for the whole party, including a split where one is needed.
- It drafts the documentation.

**The assistant suggests; it never books.** Every booking, fare collection, split and hand-off is committed by the agent.

**Target.** Mean clean handle time of about 7 min, half the baseline. This is a stretch target, not a promise. Confirm And Notify and Document Booking (3.6 min together) remain, and this spec adds a consent read-back to splits. See section 8 for per-step targets.

**In scope:** waiver-eligible and not-covered rebookings on the original origin–destination pair; party seating and splits; fare treatment; documentation; routing to Revenue Management (RM) or a lead.

**Out of scope:** see section 10.

---

## 2. Data inputs

The bulletin names two files. This spec uses the extracts in `files/`: `cancelled_bookings_denver_storm_….csv` and `flight_seat_availability_….csv`. Column names below are those headers. One row is one booking or one flight. There is no passenger list, no leg list, and no seat map.

Datetimes are origin-local wall-clock times with no offset. Compare them as written. A blank cell stays blank; the assistant never fills one in.

Columns the bulletin never mentions are shown on the booking summary and do not change fare treatment or routing.

### 2.1 `cancelled_bookings`

| Field | Type | Clause | Use |
|---|---|---|---|
| `booking_id` | string | 3.6 | Original confirmation. The documentation line uses this value |
| `party_size` | int | — | Seats needed. The whole party; the extract has no per-passenger rows |
| `lead_passenger_name` | string | — | The only name on the record. Notifications are drafted to this person |
| `cancelled_flight_no` | string | — | The flight being replaced. Named in the booking note (R-37) |
| `origin_airport`, `destination_airport` | IATA code | 2.2 | Origin–destination pair kept by R-10 |
| `scheduled_departure` | datetime | — | Displayed. The original departure |
| `cancellation_time` | datetime | — | Displayed. Not a request date, so it cannot drive R-01 |
| `fare_class` | enum | 4.1 | Wanna Get Away, Wanna Get Away Plus, Anytime, Business Select |
| `fare_paid_usd` | decimal | 3.2 | Fare paid for the booking, not per seat. It scales with `party_size` |
| `waiver_eligible` | bool | 1.3 | The eligibility decision. Never recomputed (1.4). Blank stays unknown (R-05) |
| `onward_connection_flight_no` | string | — | A flight number, or blank. Not an itinerary (R-14) |
| `has_checked_bags` | bool | — | Displayed only |
| `needs_wheelchair_assist` | bool | — | Displayed only |
| `travels_with_infant` | bool | — | Displayed. Does not reduce seats until the agent confirms a lap infant (R-28) |
| `loyalty_tier` | string | 4.2 | Displayed only (`None`, `A-List`). Never changes fare treatment |
| `hotel_voucher_issued` | bool | — | Displayed only. The assistant does not issue vouchers (section 10) |
| `earliest_acceptable_departure` | datetime | 2.4 | Lower bound on offered departures |
| `agent_note` | string | — | Shown beside the options. Never parsed into a rule |

### 2.2 `flight_availability`

| Field | Type | Clause | Use |
|---|---|---|---|
| `flight_no` | string | — | Identity |
| `origin_airport`, `destination_airport` | IATA code | 2.2 | Match against the booking |
| `departure_datetime` | datetime | 2.1, 2.4 | Window and lower-bound checks |
| `arrival_datetime` | datetime | — | Ordering a split by final arrival (R-22) |
| `aircraft_type` | string | — | Displayed only |
| `open_seats_total` | int | — | Party fits when this is at least the seats needed |
| `open_seats_adjacent_max` | int | — | Largest open adjacent block. The only adjacency fact in the extract |
| `fare_class_open` | enum | 3.3 | The class that `base_fare_usd` prices |
| `base_fare_usd` | decimal | 4.1 | Price of one seat in `fare_class_open` |
| `flight_status` | enum | 2.3 | scheduled / delayed / cancelled |
| `weather_risk_flag` | bool | — | Shown as a label. It does not hide or rerank a flight |

The extract has no `delay_minutes`, no seat map, and no `inventory_as_of`. A delayed flight can be labelled delayed. Seats cannot be named. A staleness age cannot be computed.

### 2.3 Records this service writes

| Record | Fields |
|---|---|
| `split_consent` | booking, lead booker name, option read back (flight, departure, passenger count on that flight), agent ID, timestamp, `consent: true` |
| `rm_handoff` | booking, reason code (R-40 to R-44), request details, agent ID, timestamp |
| `booking_note` | drafted note text, agent edits, final text (section 5.6) |

**Single source of truth.** The assistant reads fare class and eligibility from `cancelled_bookings` only. CL-051 shows the fare class displaying differently on two screens; the assistant must show one value, from one source.

---

## 3. Policy file

Each storm gets one YAML file in `policy/`. The service loads the policy that matches the booking's storm. No storm-specific dates, stations, codes or fare tables appear in code.

| Key | Meaning | Clause |
|---|---|---|
| `policy_id` | Unique storm-waiver ID | — |
| `waiver.in_force_through` | Last date a request can be handled by agents | 1.5, 2.5 |
| `waiver.affected_stations` | Station list (display only; the flag decides) | 1.2 |
| `waiver.eligibility_source` | Field that holds the decision | 1.3, 1.4 |
| `travel_window.from` / `to` | Inclusive rebooked-departure dates | 2.1 |
| `flight_rules.*` | Same O&D, usable statuses, earliest-departure bound | 2.2–2.4 |
| `eligible_fare_treatment.*` | Fare difference, fees, split permission, documentation line template | 3.1–3.6 |
| `not_covered_fare_treatment.*` | Per-fare-class rules, rules applied, documentation | 4.1–4.4 |
| `ops_settings.*` | Ops decisions the bulletin doesn't cover; `null` = no automatic rule | Section 9 |
| `routing.*` | Queue names for RM and leads | 2.5, 4.3 |

The Denver values are in [`den-nov-2026.yaml`](den-nov-2026.yaml). This extract has no leg times, so the assistant never builds a connecting itinerary (R-14). `ops_settings.minimum_connection_minutes` is unused until a source actually carries legs (OQ-04).

---

## 4. Agent flow

**S** = the assistant suggests or computes without agent input. **C** = the agent confirms or acts.

| # | Step | Who | What happens |
|---|---|---|---|
| 1 | Open booking | C | Agent opens the cancelled booking. |
| 2 | Pre-checks | S | Assistant loads the policy, checks the request date and scope (R-01 to R-05). If routed, skip to step 9. |
| 3 | Booking summary | S | One panel: party size, lead passenger, bags, wheelchair, infant, hotel-voucher and loyalty flags, O&D, cancelled flight, onward connection flight number if any, fare class, eligibility, fare treatment summary, agent note. Replaces the booking → fare screen switches (INT-ROSALIND-01 00:02:35). |
| 4 | Options | S | Assistant shows up to 3 ranked options (R-20 to R-23): earliest together option, best split (if any), and the next together option. Each shows departure, status, weather-risk label, open seats, adjacent-block size, fare effect. |
| 5 | Customer choice | C | Agent presents options; customer picks. Agent may ask the assistant to re-search with a later `earliest_acceptable_departure` the customer gives. |
| 6 | Split consent | C | Only for a split. Agent reads back the drafted script (how many of the party on which flight, when). Lead booker agrees; agent ticks consent (R-31). |
| 7 | Fare confirmation | C | Not-covered, and only when R-17 computed a difference: agent states it, customer agrees. R-17a shows the class mismatch and does not ask the agent to collect a computed amount. |
| 8 | Commit | C | Agent commits. All flights in one atomic transaction (section 6). |
| 9 | Hand-off | C | If routed: agent reviews the drafted RM or lead hand-off and sends it. |
| 10 | Notify and document | S → C | Assistant drafts notifications and booking notes (section 5.6); agent reviews and saves. |

---

## 5. Rules engine

Each rule has a stable ID. Tests reference these IDs. Rules are evaluated in ID order within each group; the first routing rule that fires stops the flow.

### 5.1 Pre-checks and routing

| ID | Condition | Result | Clause |
|---|---|---|---|
| R-01 | Request date is after `waiver.in_force_through` | Route to RM. No options shown. | 1.5, 2.5 |
| R-02 | Customer asks for a different origin or destination airport | Route to RM. | 2.2, 2.5 |
| R-03 | Customer asks for travel outside `travel_window` | Route to RM. | 2.1, 2.5 |
| R-04 | No policy file matches the booking | Block; agent handles manually and flags to lead. | — |
| R-05 | `waiver_eligible` is missing or null | Block; route to lead. Never infer eligibility. | 1.3, 1.4 |
| R-06 | Eligibility is shown exactly as the flag. No control to override it. Purchase date, route or station list are never used to recompute it. | — | 1.4 |

R-06 matters because agents currently judge eligibility from dates (CL-003, CL-019, CL-046 note a "ticket bought after the waiver cutoff"; the bulletin has no purchase-date rule). The flag is the decision.

R-01 uses the date of the call. The booking extract has no request date. `cancellation_time` is when the flight was cancelled, and it is not that date.

### 5.2 Flight filtering

A flight is a **candidate** only if every rule below passes.

| ID | Rule | Clause |
|---|---|---|
| R-10 | Same origin and destination as the original booking. | 2.2 |
| R-11 | `flight_status` in `usable_flight_status` (scheduled, delayed). Cancelled flights never appear. | 2.3 |
| R-12 | `departure_datetime` ≥ `earliest_acceptable_departure`. Earlier flights are hidden even with open seats. | 2.4 |
| R-13 | Departure date within `travel_window`. For not-covered bookings, see OQ-05. | 2.1, 4.3 |
| R-14 | `onward_connection_flight_no` is a flight number, not a leg. The assistant does not build a connecting itinerary. It shows the number and tells the agent the connection cannot be checked. Same-O&D replacement flights are still offered. | 2.2; INT-ROSALIND-01 00:00:20 |
| R-15 | Search covers **every** candidate departure in the window at once, not the next flight only. | Readout fix 1 |
| R-16 | Delayed flights are shown with a "delayed" label, never hidden. The extract has no delay duration. `weather_risk_flag` is shown as a label and does not hide or rerank the flight. The customer decides (INT-ROSALIND-01 00:12:52). | 2.3 |

### 5.3 Fare treatment

| ID | Booking | Result | Clause |
|---|---|---|---|
| R-17 | Not covered, and `fare_class_open` equals `fare_class` | Party fare difference = `base_fare_usd` × seats needed − `fare_paid_usd`, per flight. `base_fare_usd` is one seat; `fare_paid_usd` is the booking total. If positive, shown as "collect $X". Agent must state it and get the customer's agreement before commit. | 4.1 |
| R-17a | Not covered, and `fare_class_open` differs from `fare_class` | No difference is computed. The panel shows both classes and "open fare is for {fare_class_open}; original-class price is not in the extract." The agent does not collect a computed amount. | 4.1 |
| R-18 | Not covered, classes match, and `base_fare_usd` × seats needed is below `fare_paid_usd` | No automatic treatment. Shown as "lower fare: refund handling per standard fare rules — confirm with lead". | 4.1; OQ-03 |
| R-19 | Eligible | Shown as a settled result: "No fare difference. No change fee. Original fare carries over." No re-check prompt. | 3.1–3.4 |
| R-19a | Eligible, `fare_class_open` differs from `fare_class` | Allowed. Customer keeps original fare class benefits; panel shows both. | 3.3 |
| R-19b | Any | Loyalty tier never changes the fare result. | 4.2 |

R-19 targets the eligible-fare hesitation in CL-015, CL-027, CL-048 and CL-051 and the "re-read the waiver every time" habit (INT-ROSALIND-01 00:06:42).

### 5.4 Party seating

Applies to every booking with `party_size` of 2 or more. A solo passenger gets R-20 with seats needed = 1. Seats needed starts as `party_size` (R-28). The extract can assign counts, not named people.

| ID | Rule |
|---|---|
| R-20 | **Together, adjacent.** Earliest candidate with `open_seats_total` and `open_seats_adjacent_max` both at least the seats needed. |
| R-21 | **Together, same flight, not adjacent.** Earliest candidate with `open_seats_total` at least the seats needed and `open_seats_adjacent_max` below it. Shown only if earlier than R-20's flight. The panel shows the two counts. Seats are not named. |
| R-22 | **Split.** Fewest flights, then earliest final arrival, satisfying R-24. Each flight gets a passenger count. Shown when at least one of those passengers departs earlier than on the best together option. The last group may leave no earlier than the together option: in INT-ROSALIND-01 00:12:52 the family took three tonight and one next morning over four together next morning. |
| R-23 | **Display.** Show the together option and the split side by side, with the time difference between them. Neither is pre-selected unless `together_delay_threshold_hours` is set (OQ-01), in which case together is pre-selected when its delay is within the threshold. |
| R-23a | If no together option and no valid split exist in the window, route to RM (R-44). |
| R-28 | **Infant.** `travels_with_infant` is shown and does not change seats needed. If the agent confirms the infant is a lap infant, seats needed becomes `party_size − 1` and the search is run again. The flag is not a minor marker. The bulletin does not define infants; this is how the boolean is read. |

Sort order for together options: earliest departure, then largest `open_seats_adjacent_max`.

### 5.5 Split validity and approval

| ID | Rule | Clause |
|---|---|---|
| R-24 | A split is **valid** only if: every flight is a candidate (5.2); the passenger counts are at least 1 and sum to the seats needed; each count is within that flight's `open_seats_total`. The extract has no ages, so the assistant cannot keep a minor with an adult. | 3.5; OQ-06 |
| R-25 | Eligible bookings: each passenger on each flight keeps the full Section 3 treatment. No fee or difference because of the split. | 3.5 |
| R-26 | Not-covered bookings: split is not offered by default. Routed to a lead (`split_not_covered_bookings`). | OQ-02 |
| R-27 | `agent_note` is shown with the split, including notes that mention children. The assistant does not parse the note and does not block the split because a passenger type is missing. The agent decides whether the split separates a minor from an adult. | OQ-06 |
| R-30 | **Policy gate.** A split is shown only if R-24 to R-26 allow it. Outside policy, the assistant says why and offers a lead hand-off. R-27 does not block. | Readout fix 2 |
| R-31 | **Consent.** The assistant drafts a read-back: passenger count, flight, departure time, for each flight in the split. The agent reads it and ticks `split_consent`. The commit button stays disabled until it is ticked. The assistant cannot tick it. | — |
| R-32 | **No lead sign-off inside policy.** A valid, consented split needs no lead approval. | Readout fix 2 |
| R-33 | If the family refuses both the together and split options, agent routes to a lead (as in CL-052). | — |

### 5.6 Documentation and notifications

| ID | Rule | Clause |
|---|---|---|
| R-34 | Eligible: draft the policy template with `booking_id` in place of `{booking_id}`. One line, on every flight of the rebooking. There is no separate connecting code. The onward connection number is not given a waiver line of its own, because that flight is not rebooked here. | 3.6 |
| R-35 | Split: the same documentation line on **each** rebooked flight/booking. Each note also names the other booking numbers in the party, so gate staff can find the rest of the family. | 3.6; INT-ROSALIND-01 00:14:34 |
| R-36 | Not covered: no waiver line. Note records fare difference collected. | 4.4 |
| R-37 | Every note includes: `cancelled_flight_no`, new flight(s), rebook time, waiver used Y/N, split consent reference (if any), anything promised to the customer (free text from agent). | INT-ROSALIND-01 00:03:45 |
| R-38 | One notification is drafted, to `lead_passenger_name`. For a split it lists each flight and how many of the party are on it. | — |

R-34 answers CL-006, CL-015, CL-027 and CL-030: agents looked for "which waiver code" to use. The bulletin has one line.

### 5.7 Hand-offs

| ID | Trigger | Queue | Drafted content |
|---|---|---|---|
| R-40 | R-01 (waiver expired) | RM | Booking, request date, requested flights |
| R-41 | R-02 (alternate airport) | RM | Requested airport, original O&D |
| R-42 | R-03 (outside window) | RM | Requested dates |
| R-43 | Not-covered customer disputes fare or asks for refund (CL-013, CL-042) | Lead | Fare difference shown, customer request |
| R-44 | No together or split option in window (R-23a) | RM | Party, searched range, nearest options outside window |

---

## 6. Booking commit

| ID | Rule |
|---|---|
| R-50 | All flights and passengers in one option are committed in one atomic transaction. Either every passenger is ticketed or none is. |
| R-51 | At commit, the service re-reads `open_seats_total` and `open_seats_adjacent_max` and re-checks every candidate rule. This extract has no snapshot time, so the re-read always happens before the commit button enables. `ops_settings.revalidate_after_seconds` applies only when a later source carries an inventory timestamp. |
| R-52 | If any chosen flight now has fewer open seats than the option assigned, or a together-adjacent option now has `open_seats_adjacent_max` below the seats needed, nothing is ticketed. The agent sees "Seats changed", and the assistant re-runs section 5.4 and shows fresh options. The split consent (R-31) must be taken again if the count per flight changes. |
| R-53 | Partial ticketing from a downstream failure is treated as an incident: the service voids completed segments, shows the agent the state, and logs it. It never leaves part of a party ticketed silently. |
| R-54 | Seat holds: the extract has no seat names, so the assistant cannot hold a specific seat. If the reservation system supports a short hold on a seat count, the service may use it. If not, R-51/R-52 cover it. (Agents cannot hold seats today, INT-ROSALIND-01 00:13:43.) |

---

## 7. Edge cases

| Case | Behaviour |
|---|---|
| Waiver expired at time of call | R-01: RM hand-off. Assistant states the reason. |
| No flight in window | R-44: RM hand-off with nearest out-of-window options listed for RM. |
| Party includes a minor | The extract has no ages. R-27 shows `agent_note` (for example "Two children in party") and the agent confirms the split. The assistant does not block it. |
| Not-covered party needing a split | R-26: route to lead until OQ-02 is decided. |
| Only delayed flights available | Shown as delayed, with the weather-risk label (R-16); customer decides. |
| Customer wants a nearby airport (CL-012 HOU vs DAL) | R-02: RM hand-off. Not rebooked by the agent. |
| Booking has an onward connection | R-14: the flight number is shown, no connecting itinerary is built, same-O&D options are still offered. |
| `travels_with_infant` is true | R-28: seats needed stays `party_size` until the agent confirms a lap infant. |
| Seats disappear mid-call (CL-024, CL-034, CL-028) | R-51/R-52: seat counts are re-read. A lost seat is a count falling short, not a named seat disappearing. |
| Notes tool fails (CL-008, CL-020, CL-037) | Drafted note is kept in the service and retried; agent never retypes. Root cause is an IT issue (section 10). |
| Session drop / re-login (CL-038) | Option state and draft note survive a reconnect for the same booking. |
| Customer refuses all options (CL-052) | R-33: lead hand-off. |

---

## 8. Acceptance criteria

### 8.1 Time targets

Measured with the same step timers and the same exclusion rules as the readout (glitch, abandoned and blank-step calls excluded). Baseline n=51.

| Step | Baseline mean (min) | Target (min) | How |
|---|---|---|---|
| Find Open Flights | 5.41 | ≤ 1.5 | R-15 single search |
| Check Waiver Rules | 3.04 (2.57 eligible / 4.58 not) | ≤ 0.5 eligible / ≤ 1.5 not covered | R-19, R-17 |
| Reseat Party | 2.29 (7.05 for 3+) | ≤ 0.5 (≤ 2.5 for 3+) | R-20 to R-23 |
| Confirm And Notify | 1.97 | ≤ 2.0 | Split read-back adds time; drafted notifications save it |
| Document Booking | 1.60 | ≤ 0.5 | R-34 to R-37 drafted notes |
| **Total** | **14.31** | **≤ 7.2 (stretch)** | |
| Screens switched | 11.3 (19.8 for 3+) | ≤ 4 | One booking panel |

Targets are design goals, not measurements. If total lands at 8–9 min with no rule breaches, that is a pass for v0.1 and a finding to report.

### 8.2 Scenario tests

Each test names the call it is built from. Inputs are reconstructed from the note; the build stage writes fixture data.

| Test | Based on | Setup | Expected |
|---|---|---|---|
| T-01 | CL-004, INT-ROSALIND-01 12:15 | `party_size` 4, eligible, next flight `open_seats_total` 4 and `open_seats_adjacent_max` 3, next-morning flight both counts at least 4 | Options: that earlier flight as R-21; together-adjacent next morning; split 3 + 1. Neither pre-selected. Commit disabled until consent ticked. Two notes cross-reference each other with the waiver line on both. |
| T-02 | BKG-10005 | As a split case, `agent_note` says "Two children in party" | The split is still offered (R-27). The note is on the panel. The assistant does not reject the split. |
| T-03 | CL-024 | Party of 3, `open_seats_total` on the chosen flight drops below 3 between search and commit | Commit blocked, "Seats changed", fresh options (R-52). |
| T-04 | CL-035 | Party of 3, flight has `open_seats_total` 3 and `open_seats_adjacent_max` 2 | R-21 option shown with those two counts, plus any later R-20 flight. |
| T-05 | CL-052 | Party of 5 refuses split | R-33 lead hand-off with both options attached. |
| T-06 | CL-018 | `party_size` 4, no flight with `open_seats_total` ≥ 4 in the window | Best split (2 + 2) shown; if no valid split, R-44. |
| T-07 | CL-033 | Single, not covered, Wanna Get Away Plus, `fare_class_open` the same, `base_fare_usd` higher than `fare_paid_usd` | Party difference computed and shown; commit needs agent fare confirmation. |
| T-08 | CL-050 | Single, not covered, Anytime, classes match | As T-07. No prompt to read waiver wording. |
| T-09 | CL-015 | Eligible, `onward_connection_flight_no` filled | Same-O&D options still shown. No connecting itinerary (R-14). Waiver line uses `booking_id` on the rebooked flight only (R-34). |
| T-10 | CL-012 | Customer asks for HOU instead of DAL | R-02 RM hand-off; no rebook. |
| T-11 | CL-003 | Agent believes ticket bought "after cutoff", flag = true | Eligible treatment shown; no override control (R-06). |
| T-12 | CL-042 | Not covered, customer wants refund instead of paying difference | R-43 lead hand-off. |
| T-13 | — | Call date 24 Nov 2026 under DEN-NOV-2026. The date is the call's, not a booking column | R-01: RM hand-off, no options shown. |
| T-14 | CL-016 | Solo, first two flights have `open_seats_total` 0 | Those flights never shown; first option has a seat. |
| T-15 | — | Not-covered party of 3 needs a split | R-26 lead hand-off. |
| T-16 | CL-051 | Fare class differs between two source screens | Assistant shows only `cancelled_bookings.fare_class`. |
| T-17 | — | Not covered, `fare_class` Wanna Get Away, `fare_class_open` Anytime | No amount computed (R-17a). Panel shows both classes. |

### 8.3 Rule coverage

Every R-ID in section 5 and 6 has at least one automated test. A build is not acceptable until coverage is 100% of R-IDs.

---

## 9. Open questions for Ops

Each has an owner and a default the service uses until it is answered.

| ID | Question | Owner | Default until decided |
|---|---|---|---|
| OQ-01 | How much extra delay is acceptable to keep a party together before a split is recommended? | Ops manager | No threshold: both options shown, neither pre-selected |
| OQ-02 | May not-covered bookings be split, and what fare treatment applies to each member? (3.5 covers eligible bookings only.) | Revenue Management | Route to lead |
| OQ-03 | When a not-covered booking moves to a lower fare, what happens to the difference? (4.1 refers to "standard fare rules", which are not in the bulletin.) | Revenue Management | Shown as "confirm with lead"; no automatic refund |
| OQ-04 | What minimum connection time applies to rebooked connecting itineraries? | Ops / Network | This extract has no leg times, so no connecting itinerary is built (R-14). The setting is unused until a source has legs |
| OQ-05 | Does 2.1's travel window apply to not-covered bookings? 4.3 applies only 2.2–2.4 to them, but 2.5 routes any request outside 2.1 to RM. | Revenue Management | Stricter reading: window applies; outside it → RM |
| OQ-06 | What age counts as a minor, and may a minor travel with an adult from outside the party? | Ops / Customer policy | The extract has no ages. The assistant shows `agent_note` and does not block a split (R-27). The agent decides |
| OQ-07 | May agents or leads move other passengers' seats to keep a party together? (INT-ROSALIND-01 00:13:43.) | Ops / Airport | Not supported by the assistant |
| OQ-08 | Does the reservation system support short seat holds? | IT | No holds; rely on revalidation (R-51) |

---

## 10. Out of scope

- **Alternate airports.** Always RM (2.2, 2.5).
- **Changing eligibility.** The flag is the decision (1.4).
- **Moving other passengers' seats** (OQ-07).
- **Hotel vouchers and other compensation.** Recorded in the note as free text only (R-37).
- **The notes-tool failures.** The 5–6 min Document Booking spikes in CL-008, CL-020 and CL-037 are an IT issue (readout). The service retries saving drafted notes but does not fix the tool.
- **Bookings from other storms** until a policy file exists for them (R-04).
