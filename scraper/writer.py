"""Transform parsed NFLSE prospects into Leagify rankings and write output CSVs."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .normalize import (
    load_ranks_to_points,
    load_school_logo_fallbacks,
    load_school_states_and_conferences,
    normalize_player_name,
    normalize_position,
    normalize_school,
)
from .parser import RawProspect

PROSPECT_COLUMNS = [
    "Rank",
    "Peak",
    "PlayerName",
    "School",
    "Position",
    "RankingDateString",
    "Projection",
    "ProjectedTeam",
    "State",
    "Conference",
    "ProjectedPoints",
]

TOP_SCHOOLS_COLUMNS = [
    "School",
    "Conference",
    "ProjectedPoints",
    "NumberOfProspects",
    "SchoolURL",
]

TOP_STATES_COLUMNS = [
    "State",
    "ProjectedPoints",
    "NumberOfSchools",
    "NumberOfProspects",
]


@dataclass(frozen=True)
class ProspectRanking:
    rank: int
    peak: int
    player_name: str
    school: str
    position: str
    ranking_date_string: str
    projection: str
    projected_team: str
    state: str
    conference: str
    projected_points: int

    def to_csv_row(self) -> List[object]:
        return [
            self.rank,
            self.peak,
            self.player_name,
            self.school,
            self.position,
            self.ranking_date_string,
            self.projection,
            self.projected_team,
            self.state,
            self.conference,
            self.projected_points,
        ]


@dataclass(frozen=True)
class SchoolRollup:
    school: str
    conference: str
    projected_points: int
    number_of_prospects: int
    school_url: str

    def to_csv_row(self) -> List[object]:
        return [
            self.school,
            self.conference,
            self.projected_points,
            self.number_of_prospects,
            self.school_url,
        ]


@dataclass(frozen=True)
class StateRollup:
    state: str
    projected_points: int
    number_of_schools: int
    number_of_prospects: int

    def to_csv_row(self) -> List[object]:
        return [
            self.state,
            self.projected_points,
            self.number_of_schools,
            self.number_of_prospects,
        ]


@dataclass(frozen=True)
class BuildResult:
    prospects: List[ProspectRanking]
    top_schools: List[SchoolRollup]
    top_states: List[StateRollup]
    unmapped_schools: Dict[str, int]


def load_historical_peaks(collected_ranks_path: Path, exclude_date: str) -> Dict[str, int]:
    """Read best (minimum) prior rank per PlayerName from `{year}ranks.csv`."""
    peaks: Dict[str, int] = {}
    if not collected_ranks_path.exists():
        return peaks

    with collected_ranks_path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if len(row) < 6 or row[0] == "Rank":
                continue
            row_date = row[5].strip()
            if row_date == exclude_date:
                continue
            player_name = row[2].strip()
            try:
                rank_val = int(row[0])
                peak_val = int(row[1])
            except ValueError:
                continue
            best = min(rank_val, peak_val)
            prev = peaks.get(player_name)
            if prev is None or best < prev:
                peaks[player_name] = best
    return peaks


def build_rankings(
    raw_prospects: Iterable[RawProspect],
    date_string: str,
    info_dir: Path,
    historical_peaks: Optional[Dict[str, int]] = None,
) -> BuildResult:
    """Enrich raw NFLSE prospects with Leagify points, state, conference, and logos."""
    ranks_to_points = load_ranks_to_points(info_dir)
    school_lookup = load_school_states_and_conferences(info_dir)
    logo_fallbacks = load_school_logo_fallbacks(info_dir)
    prior_peaks = historical_peaks or {}

    prospects: List[ProspectRanking] = []
    school_logos: Dict[str, str] = {}
    unmapped_schools: Dict[str, int] = defaultdict(int)

    for seq_rank, raw in enumerate(raw_prospects, start=1):
        player_name = normalize_player_name(raw.name)
        school = normalize_school(raw.school, raw.college_logo)
        position = normalize_position(raw.position)

        if raw.college_logo and school not in school_logos:
            school_logos[school] = raw.college_logo

        if school in school_lookup:
            conference, state = school_lookup[school]
        else:
            conference, state = "", ""
            unmapped_schools[school] += 1

        projected_points = ranks_to_points.get(seq_rank, 1)
        prev_peak = prior_peaks.get(player_name)
        peak = min(prev_peak, seq_rank) if prev_peak is not None else seq_rank

        prospects.append(
            ProspectRanking(
                rank=seq_rank,
                peak=peak,
                player_name=player_name,
                school=school,
                position=position,
                ranking_date_string=date_string,
                projection="",
                projected_team="",
                state=state,
                conference=conference,
                projected_points=projected_points,
            )
        )

    # Top schools rollup
    by_school: Dict[str, List[ProspectRanking]] = defaultdict(list)
    for p in prospects:
        by_school[p.school].append(p)

    top_schools: List[SchoolRollup] = []
    for school, group in by_school.items():
        logo_url = school_logos.get(school) or logo_fallbacks.get(school, "")
        top_schools.append(
            SchoolRollup(
                school=school,
                conference=group[0].conference,
                projected_points=sum(p.projected_points for p in group),
                number_of_prospects=len(group),
                school_url=logo_url,
            )
        )
    top_schools.sort(
        key=lambda s: (-s.projected_points, -s.number_of_prospects, s.school)
    )

    # Top states rollup
    by_state: Dict[str, List[ProspectRanking]] = defaultdict(list)
    for p in prospects:
        by_state[p.state].append(p)

    top_states: List[StateRollup] = []
    for state, group in by_state.items():
        top_states.append(
            StateRollup(
                state=state,
                projected_points=sum(p.projected_points for p in group),
                number_of_schools=len({p.school for p in group}),
                number_of_prospects=len(group),
            )
        )
    top_states.sort(
        key=lambda st: (-st.projected_points, -st.number_of_prospects, st.state)
    )

    return BuildResult(
        prospects=prospects,
        top_schools=top_schools,
        top_states=top_states,
        unmapped_schools=dict(sorted(unmapped_schools.items())),
    )


def _upsert_by_date_csv(
    csv_path: Path,
    new_rows: List[List[object]],
    date_col_idx: int,
    target_date: str,
    header: Optional[List[str]] = None,
) -> None:
    """Rewrite an append-log CSV replacing any existing rows for `target_date`."""
    kept_rows: List[List[str]] = []
    if csv_path.exists():
        with csv_path.open(mode="r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            for idx, row in enumerate(reader):
                if not row:
                    continue
                if header is not None and idx == 0 and row == header:
                    continue
                if len(row) > date_col_idx and row[date_col_idx].strip() == target_date:
                    continue
                kept_rows.append(row)

    with csv_path.open(mode="w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        if header is not None:
            writer.writerow(header)
        writer.writerows(kept_rows)
        writer.writerows(new_rows)


def write_outputs(
    result: BuildResult,
    draft_year: str,
    date_string: str,
    output_dir: Path,
    source_label: str = "NFLSE",
) -> Dict[str, Path]:
    """Write all 6 Leagify CSV artifacts under `ranks/{year}/`."""
    base_dir = output_dir / draft_year
    players_dir = base_dir / "players"
    schools_dir = base_dir / "schools"
    states_dir = base_dir / "states"

    for directory in (players_dir, schools_dir, states_dir):
        directory.mkdir(parents=True, exist_ok=True)

    # 1. Daily players snapshot (with header)
    daily_players_path = players_dir / f"{date_string}-ranks.csv"
    prospect_rows = [p.to_csv_row() for p in result.prospects]
    with daily_players_path.open(mode="w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(PROSPECT_COLUMNS)
        writer.writerows(prospect_rows)

    # 2. Collected longitudinal ranks file (header + idempotent upsert by date)
    collected_ranks_path = base_dir / f"{draft_year}ranks.csv"
    _upsert_by_date_csv(
        collected_ranks_path,
        new_rows=prospect_rows,
        date_col_idx=5,
        target_date=date_string,
        header=PROSPECT_COLUMNS,
    )

    # 3. Daily top schools CSV (5 columns with SchoolURL)
    daily_schools_path = schools_dir / f"{date_string}-top-schools.csv"
    with daily_schools_path.open(mode="w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(TOP_SCHOOLS_COLUMNS)
        writer.writerows(s.to_csv_row() for s in result.top_schools)

    # 4. Daily top states CSV
    daily_states_path = states_dir / f"{date_string}-top-states.csv"
    with daily_states_path.open(mode="w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(TOP_STATES_COLUMNS)
        writer.writerows(st.to_csv_row() for st in result.top_states)

    # 5. BoardInfo summary log (headerless, matching MDDB contract)
    board_info_path = base_dir / f"{draft_year}BoardInfo.csv"
    board_row = [date_string, 1, 0, 0, len(result.prospects), source_label]
    _upsert_by_date_csv(
        board_info_path,
        new_rows=[board_row],
        date_col_idx=0,
        target_date=date_string,
        header=None,
    )

    # 6. SchoolInfo summary log (headerless, matching MDDB contract)
    school_info_path = base_dir / f"{draft_year}SchoolInfo.csv"
    top_school = result.top_schools[0]
    school_info_row = [
        date_string,
        len(result.top_schools),
        top_school.school,
        top_school.projected_points,
        top_school.number_of_prospects,
    ]
    _upsert_by_date_csv(
        school_info_path,
        new_rows=[school_info_row],
        date_col_idx=0,
        target_date=date_string,
        header=None,
    )

    return {
        "daily_players": daily_players_path,
        "collected_ranks": collected_ranks_path,
        "daily_schools": daily_schools_path,
        "daily_states": daily_states_path,
        "board_info": board_info_path,
        "school_info": school_info_path,
    }
