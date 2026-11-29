# Storm Rebooking Assistant — Spec

Spec for an agent-assist service that helps contact-center agents rebook passengers stranded by the Denver November 2026 snowstorm. The next stage builds the service from it.

- [`REBOOKING_SPEC.md`](REBOOKING_SPEC.md): the spec, with rule IDs (R-xx), acceptance tests (T-xx) and open questions (OQ-xx).
- [`policy/den-nov-2026.yaml`](policy/den-nov-2026.yaml): waiver rules for this storm as config. Each value cites its bulletin clause.

## What I checked or changed against the bulletin

I checked every rule against its bulletin clause and recomputed the readout baseline from the call logs (n=51, 14.31 min). I corrected the split rule so a split counts when anyone leaves earlier, not only the last traveller, and stopped agents from judging eligibility by purchase date (1.4). I also flagged where the bulletin conflicts with itself, 4.3 vs 2.5 (OQ-05), and noted that the waiver expired on 23 Nov (1.5).

## Key prompt

```
Attached: Storm Travel Waiver Fare Rules Bulletin (Denver, Nov 2026), Denver Storm
Rebooking Handle-Time Readout, call logs CL-001–CL-060 (CSV), agent interview
transcript (INT-ROSALIND-01).

Write REBOOKING_SPEC.md for an agent-assist rebooking service. The next stage
builds the service directly from this document, so an engineer must be able to
implement it without asking questions. Goal: cut mean handle time from 14.3 min
to ~7 min.

RULES FOR WRITING
- Every behaviour cites the bulletin clause it comes from (e.g. "per 2.4").
- Where the bulletin is silent, do not invent a rule. Add it to Open Questions
  with the default behaviour (route to agent or lead) until Ops decides.
- Don't invent figures. Numbers come from the readout or call logs, with call IDs.
- Plain language, no filler. Tables for field lists and rule logic.

FIXED DECISIONS — do not revisit
1. The assistant suggests; it never books. Only the agent commits a booking.
2. Waiver rules load from a per-storm policy file (dates, stations, fare-class
   table, documentation code). Nothing Denver-specific in code.
3. Eligibility is read from waiver_eligible and never re-assessed (1.4).
   No override.
4. Flight search covers every departure in the window, filtered by 2.1–2.4,
   ranked by adjacent seats for the party size.
5. Fare treatment is computed, not asked: eligible = no difference, no fees
   (3.1–3.4); not covered = difference from the 4.1 table, shown to the agent.
6. Out-of-scope requests (2.5, 4.3) are detected and staged as a Revenue
   Management hand-off, never rebooked.
7. Party seating order: (a) earliest flight with the whole party together,
   (b) a split, offered side by side with (a), never auto-selected,
   (c) RM hand-off if neither exists in the window.
8. A split is valid only if: both flights meet Section 2; all flights are
   booked in one all-or-nothing commit; no child flies without an adult.
9. A split is final only when: Ops policy allows it for this case, the lead
   booker's consent is recorded in a required field, and the agent commits.
   No lead sign-off inside policy; outside policy, route to a lead.
10. Documentation line (3.6) is drafted on every flight of an eligible
    rebooking, including each flight of a split, and never on not-covered ones (4.4).

INCLUDE
1. Purpose and scope: what the service does and doesn't do.
2. Data inputs: field tables for the two bulletin files plus fields the
   bulletin doesn't have but the spec needs (passenger type/age, seat adjacency,
   consent record). Mark which are new.
3. Policy file: schema and the Denver Nov 2026 values as the first example.
4. Agent flow: step by step, marking each step "assistant suggests" or
   "agent confirms".
5. Rules engine: flight filtering, fare treatment, party seating, split
   validity, RM routing, as decision tables with clause references.
6. Booking commit: the atomic multi-flight commit and its failure states
   (seat lost mid-commit, partial ticketing).
7. Edge cases: waiver expired at time of call, no flight in window, party
   member is a minor, not-covered party needing a split, notes tool failure.
8. Acceptance criteria: per step, a target time against the readout baseline
   (Find Open Flights 5.4, Check Waiver Rules 3.0, Reseat Party 2.3 / 7.1
   for 3+), plus scenario tests built from named calls (CL-024, CL-035,
   CL-052, CL-033, CL-050).
9. Open questions for Ops, each with an owner and a default: delay
   threshold before a split is offered, splitting not-covered bookings,
   refund handling under "standard fare rules", minor travel rules.
10. Out of scope: alternate airports, eligibility changes, the notes-tool
    fix (IT issue).

HAND BACK
Files (repo root):
- REBOOKING_SPEC.md: GitHub-flavoured Markdown, one file. Sections numbered
  1–10 to match INCLUDE. Every rule gets a stable ID (R-01, R-02…) with its
  bulletin clause, so tests and code can reference it. Decision logic as
  tables, flows as numbered steps, no diagrams-as-images.
- policy/den-nov-2026.yaml: the policy file from section 3, valid YAML, with
  the Denver values filled in. REBOOKING_SPEC.md links to it rather than
  repeating the values.

Length:
- REBOOKING_SPEC.md about 3,000–4,500 words. Section 5 (rules engine) may run
  long. Every other section under ~500 words.
- If you're over, cut prose before cutting rules, edge cases or tests.

In the chat reply, not the files:
- Open questions you added beyond the four listed
- Any fixed decision the sources contradict, with the clause or call ID
- Assumptions you made about fields the bulletin doesn't define
No summary of the spec itself.
```
