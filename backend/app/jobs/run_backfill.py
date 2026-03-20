"""CLI entrypoint for the historical backfill job."""

from __future__ import annotations

import argparse
import logging
import time

from app.jobs.historical_backfill import run_historical_backfill


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run historical ICRE incident backfill.")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Number of alerts processed per fetch batch (default: 1000).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan alerts without running correlation agent or updating checkpoint.",
    )
    parser.add_argument(
        "--from-start",
        action="store_true",
        help="Ignore checkpoint and process from the earliest available alert.",
    )
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    started = time.perf_counter()
    result = run_historical_backfill(
        batch_size=args.batch_size,
        dry_run=args.dry_run,
        from_start=args.from_start,
    )
    duration_seconds = time.perf_counter() - started

    print("Backfill completed")
    print(f"dry_run: {args.dry_run}")
    print(f"mode: {result.get('mode')}")
    print(f"checkpoint_ignored: {bool(result.get('checkpoint_ignored', False))}")
    print(f"alerts processed: {int(result.get('alerts_processed', 0))}")
    print(f"incidents created: {int(result.get('incidents_created', 0))}")
    print(f"alerts merged: {int(result.get('alerts_merged', 0))}")
    print(f"runtime duration: {duration_seconds:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
