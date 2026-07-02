"""Thin command-line entry point over the pipeline (headless re-runs)."""
import argparse
import sys
from datetime import datetime
from pathlib import Path

from .config import load_saved_config
from . import pipeline


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sermon processor (headless CLI)")
    parser.add_argument("input", help="Path to raw recording")
    parser.add_argument("--start", required=True, help="Sermon start (HH:MM:SS)")
    parser.add_argument("--end", required=True, help="Sermon end (HH:MM:SS)")
    parser.add_argument("--title", required=True, help="Sermon title")
    parser.add_argument("--offset", type=float, default=0.0,
                        help="Audio offset ms (positive delays, negative advances)")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD (default: today)")
    parser.add_argument("--skip-network", action="store_true", help="Skip network copy")
    args = parser.parse_args(argv)

    load_saved_config()
    if not pipeline.ffmpeg_available():
        print("ERROR: ffmpeg not found. Install with: brew install ffmpeg")
        sys.exit(1)
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"ERROR: input file not found: {input_path}")
        sys.exit(1)

    try:
        start_sec = pipeline.timestamp_to_seconds(args.start)
        end_sec = pipeline.timestamp_to_seconds(args.end)
    except ValueError:
        print(f"ERROR: invalid --start/--end time (got start={args.start!r}, "
              f"end={args.end!r}). Use HH:MM:SS, MM:SS, or seconds.")
        sys.exit(1)

    date_iso = args.date or datetime.now().strftime("%Y-%m-%d")
    try:
        datetime.strptime(date_iso, "%Y-%m-%d")
    except ValueError:
        print(f"ERROR: invalid --date {date_iso!r}. Expected format: YYYY-MM-DD.")
        sys.exit(1)

    job = pipeline.SermonJob(
        input_path=input_path,
        start_sec=start_sec,
        end_sec=end_sec,
        offset_ms=args.offset,
        title=args.title,
        date_iso=date_iso,
    )
    try:
        preview = pipeline.process(job, lambda m: print(f"  → {m}"))
        result = pipeline.finalize(preview, job, copy_network=not args.skip_network,
                                   progress_cb=lambda m: print(f"  → {m}"))
    except pipeline.PipelineError as e:
        print(f"\nERROR: {e}")
        sys.exit(1)

    print(f"\n✓ Done: {result['local_path']}")
    print(f"  Network: {'copied' if result['network_copied'] else 'not copied'}")


if __name__ == "__main__":
    main()
