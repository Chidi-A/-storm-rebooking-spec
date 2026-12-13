"""CLI: `python -m rebooking run` prints the run as JSON; `python -m rebooking ingest` loads the CSVs into Supabase."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date

from . import service
from .config import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rebooking")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="suggest options for every booking and print JSON")
    run.add_argument("--lap-infant", action="append", default=[], metavar="BOOKING_ID", help="agent-confirmed lap infant")
    run.add_argument("--call-date", type=date.fromisoformat, default=None, help="date of the call, for R-01 (YYYY-MM-DD)")
    sub.add_parser("ingest", help="load the two CSVs into Supabase, quarantining malformed rows")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(message)s")
    settings = Settings.from_env()

    if args.command == "ingest":
        bookings, flights = service.load_csv_tables(settings)
        counts = service.store_from_settings(settings).ingest(bookings, flights)
        print(json.dumps(counts, indent=2))
        return 0

    outcome = service.run(settings, frozenset(args.lap_infant), args.call_date)
    print(json.dumps(outcome, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
