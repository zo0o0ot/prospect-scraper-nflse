"""CLI entry point for the NFLSE Big Board scraper."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .parser import DEFAULT_URL, fetch_html, parse_board_html
from .writer import build_rankings, load_historical_peaks, write_outputs


def current_central_date() -> str:
    """Return today's date in US Central time (matching legacy MDDB CST convention)."""
    try:
        tz = ZoneInfo("America/Chicago")
        return datetime.now(tz).strftime("%Y-%m-%d")
    except ZoneInfoNotFoundError:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python3 -m scraper",
        description="Scrape NFL Stock Exchange (NFLSE) Big Board into Leagify CSVs.",
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="NFLSE Big Board URL to fetch.")
    parser.add_argument(
        "--input-html",
        type=Path,
        default=None,
        help="Read HTML from a local file instead of fetching over HTTP.",
    )
    parser.add_argument(
        "--year",
        default=None,
        help="Draft class year (default: auto-detected from page title).",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Snapshot date in yyyy-MM-dd format (default: today in America/Chicago).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("ranks"),
        help="Root output directory for generated CSVs (default: ranks).",
    )
    parser.add_argument(
        "--info-dir",
        type=Path,
        default=Path("info"),
        help="Directory containing lookup CSVs (default: info).",
    )
    parser.add_argument(
        "--fail-on-unmapped",
        action="store_true",
        help="Exit with code 2 (without writing files) if any school lacks a state mapping.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and print summary without writing CSV files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    date_string = args.date or current_central_date()

    if args.input_html is not None:
        html_text = args.input_html.read_text(encoding="utf-8", errors="replace")
        source_desc = str(args.input_html)
    else:
        html_text = fetch_html(args.url)
        source_desc = args.url

    board = parse_board_html(html_text)
    draft_year = args.year or board.draft_year
    if not draft_year:
        print(
            "ERROR: Could not auto-detect draft year from page title; pass --year YYYY.",
            file=sys.stderr,
        )
        return 1

    collected_ranks_path = args.output_dir / draft_year / f"{draft_year}ranks.csv"
    prior_peaks = load_historical_peaks(collected_ranks_path, exclude_date=date_string)

    result = build_rankings(
        raw_prospects=board.prospects,
        date_string=date_string,
        info_dir=args.info_dir,
        historical_peaks=prior_peaks,
    )

    print(f"Source: {source_desc}")
    print(f"Draft Year: {draft_year} | Snapshot Date: {date_string}")
    print(
        f"Prospects: {len(result.prospects)} total "
        f"({board.ranked_count} explicitly ranked, {board.unranked_count} unranked pool)"
    )
    print(f"Schools: {len(result.top_schools)} | States: {len(result.top_states)}")

    print("\nTop 10 Prospects:")
    for p in result.prospects[:10]:
        print(
            f"  #{p.rank:<3} (peak {p.peak:<3}) {p.player_name:<24} "
            f"{p.position:<4} {p.school:<18} ({p.conference}, {p.state}) -> {p.projected_points} pts"
        )

    print("\nTop 10 Schools:")
    for s in result.top_schools[:10]:
        logo_flag = "logo" if s.school_url else "no-logo"
        print(
            f"  {s.school:<18} {s.conference:<18} "
            f"{s.projected_points:>4} pts  ({s.number_of_prospects:>2} prospects, {logo_flag})"
        )

    schools_missing_logos = [s.school for s in result.top_schools if not s.school_url]
    print(
        f"\nSchool logos populated: "
        f"{len(result.top_schools) - len(schools_missing_logos)}/{len(result.top_schools)}"
    )
    if schools_missing_logos:
        print(f"Schools without logo URL: {', '.join(schools_missing_logos)}")

    if result.unmapped_schools:
        print("\nWARNING: Unmapped schools missing from SchoolStatesAndConferences.csv:", file=sys.stderr)
        for school, count in result.unmapped_schools.items():
            print(f"  - {school} ({count} prospect(s))", file=sys.stderr)
        if args.fail_on_unmapped:
            print("Aborting due to --fail-on-unmapped.", file=sys.stderr)
            return 2
    else:
        print("State mapping check: PASS (0 unmapped schools)")

    if args.dry_run:
        print("\nDry run enabled; no files written.")
        return 0

    written = write_outputs(
        result=result,
        draft_year=draft_year,
        date_string=date_string,
        output_dir=args.output_dir,
    )
    print("\nWrote CSV files:")
    for label, path in written.items():
        print(f"  {label}: {path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
