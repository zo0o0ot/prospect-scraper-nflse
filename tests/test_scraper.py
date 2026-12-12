"""Unit tests for the NFLSE Big Board scraper."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import tempfile
import unittest

from scraper.normalize import normalize_player_name, normalize_position, normalize_school
from scraper.parser import parse_board_html
from scraper.writer import build_rankings, load_historical_peaks, write_outputs

REPO_ROOT = Path(__file__).resolve().parent.parent
INFO_DIR = REPO_ROOT / "info"


def _make_sample_html(players: list[dict], title: str = "2027 NFL Big Board Builder | NFL Stock Exchange") -> str:
    rsc_line = f'1:["$","$Lf",null,{json.dumps({"players": players})}]\n'
    pushed = json.dumps(rsc_line)
    return (
        f"<!doctype html><html><head><title>{title}</title></head><body>"
        f'<script>((self[Symbol.for("vinext.navigationRuntime")]??={{}}).bootstrap.rsc??={{rsc:[]}}).rsc.push({pushed})</script>'
        f"</body></html>"
    )


class NormalizationTests(unittest.TestCase):
    def test_position_normalization(self) -> None:
        self.assertEqual(normalize_position("OG"), "IOL")
        self.assertEqual(normalize_position("C"), "IOL")
        self.assertEqual(normalize_position("OC"), "IOL")
        self.assertEqual(normalize_position("WR"), "WR")
        self.assertEqual(normalize_position("EDGE"), "EDGE")

    def test_school_normalization(self) -> None:
        self.assertEqual(normalize_school("Miami", "https://a.espncdn.com/i/teamlogos/ncaa/500/2390.png"), "Miami (FL)")
        self.assertEqual(normalize_school("Miami", None), "Miami (FL)")
        self.assertEqual(normalize_school("Miami", "https://a.espncdn.com/i/teamlogos/ncaa/500/193.png"), "Miami (OH)")
        self.assertEqual(normalize_school("Cal"), "California")
        self.assertEqual(normalize_school("FAU"), "Florida Atlantic")
        self.assertEqual(normalize_school("N.C. State"), "NC State")
        self.assertEqual(normalize_school("USF"), "South Florida")
        self.assertEqual(normalize_school("Pittsburgh"), "Pitt")
        self.assertEqual(normalize_school("Ohio State"), "Ohio State")

    def test_player_name_normalization(self) -> None:
        self.assertEqual(normalize_player_name("Ja\u2019Bril Rawls"), "Ja'Bril Rawls")
        self.assertEqual(normalize_player_name("  Charlie Becker  "), "Charlie Becker")


class ParserAndWriterTests(unittest.TestCase):
    def test_parse_and_write_end_to_end_and_idempotency(self) -> None:
        sample_players = [
            {
                "id": "p1",
                "name": "Jeremiah Smith",
                "school": "Ohio State",
                "position": "WR",
                "advancedPosition": "X-WR",
                "predictiveRank": 1,
                "headshot": "https://example.com/1.png",
                "collegeLogo": "https://a.espncdn.com/i/teamlogos/ncaa/500/194.png",
            },
            {
                "id": "p2",
                "name": "Ja\u2019Bril Rawls",
                "school": "Miami",
                "position": "OG",
                "advancedPosition": "ZONE OG",
                "predictiveRank": 2,
                "headshot": "https://example.com/2.png",
                "collegeLogo": None,
            },
            {
                "id": "p3",
                "name": "Unranked Center",
                "school": "Cal",
                "position": "C",
                "advancedPosition": "$undefined",
                "predictiveRank": None,
                "headshot": "https://example.com/3.png",
                "collegeLogo": "https://a.espncdn.com/i/teamlogos/ncaa/500/25.png",
            },
        ]

        html_doc = _make_sample_html(sample_players)
        board = parse_board_html(html_doc)
        self.assertEqual(board.draft_year, "2027")
        self.assertEqual(board.ranked_count, 2)
        self.assertEqual(board.unranked_count, 1)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            day1 = build_rankings(board.prospects, "2026-05-01", INFO_DIR)
            self.assertEqual(day1.unmapped_schools, {})
            self.assertEqual([p.position for p in day1.prospects], ["WR", "IOL", "IOL"])
            self.assertEqual([p.school for p in day1.prospects], ["Ohio State", "Miami (FL)", "California"])
            self.assertEqual(day1.prospects[1].player_name, "Ja'Bril Rawls")

            # Miami (FL) had null collegeLogo on player, so fallback logo should populate
            miami_rollup = next(s for s in day1.top_schools if s.school == "Miami (FL)")
            self.assertEqual(
                miami_rollup.school_url,
                "https://a.espncdn.com/i/teamlogos/ncaa/500/2390.png",
            )

            written = write_outputs(day1, "2027", "2026-05-01", out_dir)
            # Re-writing same day must be idempotent (no duplicate rows)
            write_outputs(day1, "2027", "2026-05-01", out_dir)

            with written["collected_ranks"].open(newline="", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            self.assertEqual(len(rows), 4)  # 1 header + 3 prospects

            with written["board_info"].open(newline="", encoding="utf-8") as f:
                board_rows = list(csv.reader(f))
            self.assertEqual(len(board_rows), 1)
            self.assertEqual(board_rows[0], ["2026-05-01", "1", "0", "0", "3", "NFLSE"])

            # Day 2: Jeremiah Smith drops to #2 -> Peak must remain 1
            swapped = [
                {**sample_players[1], "predictiveRank": 1},
                {**sample_players[0], "predictiveRank": 2},
                sample_players[2],
            ]
            board2 = parse_board_html(_make_sample_html(swapped))
            peaks = load_historical_peaks(written["collected_ranks"], exclude_date="2026-05-02")
            day2 = build_rankings(board2.prospects, "2026-05-02", INFO_DIR, historical_peaks=peaks)

            jeremiah = next(p for p in day2.prospects if p.player_name == "Jeremiah Smith")
            self.assertEqual(jeremiah.rank, 2)
            self.assertEqual(jeremiah.peak, 1)

            write_outputs(day2, "2027", "2026-05-02", out_dir)
            with written["collected_ranks"].open(newline="", encoding="utf-8") as f:
                rows2 = list(csv.reader(f))
            self.assertEqual(len(rows2), 7)  # 1 header + 3 (day1) + 3 (day2)


if __name__ == "__main__":
    unittest.main()
