-- Storm rebooking service schema.
-- Departure and floor times are `timestamp` (no time zone): the source data is
-- origin-airport local time, and converting to UTC would break the floor check.

-- Source tables -------------------------------------------------------------

create table public.cancelled_bookings (
  booking_id                    text primary key,
  party_size                    integer not null check (party_size >= 1),
  lead_passenger_name           text,
  cancelled_flight_no           text,
  origin_airport                text not null,
  destination_airport           text not null,
  scheduled_departure           timestamp,
  cancellation_time             timestamp,
  fare_class                    text,
  fare_paid_usd                 numeric(10, 2),
  waiver_eligible               boolean,
  onward_connection_flight_no   text,
  has_checked_bags              boolean,
  needs_wheelchair_assist       boolean not null,
  travels_with_infant           boolean not null,
  loyalty_tier                  text,
  hotel_voucher_issued          boolean,
  earliest_acceptable_departure timestamp not null,
  agent_note                    text
);

create table public.flight_availability (
  flight_no               text primary key,
  origin_airport          text not null,
  destination_airport     text not null,
  departure_datetime      timestamp not null,
  arrival_datetime        timestamp not null,
  aircraft_type           text,
  open_seats_total        integer not null check (open_seats_total >= 0),
  open_seats_adjacent_max integer not null check (open_seats_adjacent_max between 0 and open_seats_total),
  fare_class_open         text,
  base_fare_usd           numeric(10, 2) not null,
  flight_status           text not null,
  weather_risk_flag       boolean not null
);

create index flight_availability_route_idx
  on public.flight_availability (origin_airport, destination_airport, departure_datetime);

-- Service output ------------------------------------------------------------

create table public.rebooking_runs (
  id         uuid primary key default gen_random_uuid(),
  policy_id  text not null,
  summary    jsonb not null,
  created_at timestamptz not null default now()
);

-- Rows rejected at ingest (run_id null) or during a run. Kept raw, never repaired.
create table public.quarantined_rows (
  id          bigint generated always as identity primary key,
  run_id      uuid references public.rebooking_runs (id) on delete cascade,
  source      text not null check (source in ('cancelled_bookings', 'flight_availability')),
  key         text,
  line_number integer,
  raw_line    text not null,
  reason      text not null default 'malformed_row',
  created_at  timestamptz not null default now()
);

create table public.exclusion_audit (
  id         bigint generated always as identity primary key,
  run_id     uuid not null references public.rebooking_runs (id) on delete cascade,
  booking_id text,
  flight_no  text,
  reason     text not null,
  raw_row    text,
  created_at timestamptz not null default now()
);

create index exclusion_audit_run_booking_idx on public.exclusion_audit (run_id, booking_id);

create table public.rebooking_results (
  run_id     uuid not null references public.rebooking_runs (id) on delete cascade,
  booking_id text not null,
  status     text not null check (status in ('offered', 'agent_review', 'manual_review')),
  result     jsonb not null,
  created_at timestamptz not null default now(),
  primary key (run_id, booking_id)
);

-- Kept apart from rebooking_results so passenger names and model text never
-- appear in the per-booking result object.
create table public.drafted_messages (
  run_id     uuid not null references public.rebooking_runs (id) on delete cascade,
  booking_id text not null,
  body       text not null,
  source     text not null check (source in ('template', 'openrouter')),
  model      text,
  error      text,
  created_at timestamptz not null default now(),
  primary key (run_id, booking_id)
);

-- Row-level security --------------------------------------------------------
-- The service writes with the service-role key, which bypasses RLS.
-- Signed-in users can read only if their app_metadata role is 'agent'.
-- No insert/update/delete policies exist, so the browser key cannot write.

create or replace function public.is_rebooking_agent()
returns boolean
language sql
stable
security invoker
set search_path = ''
as $$
  select coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'agent'
$$;

alter table public.cancelled_bookings  enable row level security;
alter table public.flight_availability enable row level security;
alter table public.rebooking_runs      enable row level security;
alter table public.quarantined_rows    enable row level security;
alter table public.exclusion_audit     enable row level security;
alter table public.rebooking_results   enable row level security;
alter table public.drafted_messages    enable row level security;

create policy agents_read on public.cancelled_bookings  for select to authenticated using ((select public.is_rebooking_agent()));
create policy agents_read on public.flight_availability for select to authenticated using ((select public.is_rebooking_agent()));
create policy agents_read on public.rebooking_runs      for select to authenticated using ((select public.is_rebooking_agent()));
create policy agents_read on public.quarantined_rows    for select to authenticated using ((select public.is_rebooking_agent()));
create policy agents_read on public.exclusion_audit     for select to authenticated using ((select public.is_rebooking_agent()));
create policy agents_read on public.rebooking_results   for select to authenticated using ((select public.is_rebooking_agent()));
create policy agents_read on public.drafted_messages    for select to authenticated using ((select public.is_rebooking_agent()));
