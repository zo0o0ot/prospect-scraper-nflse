"""Normalization rules and lookup CSV loaders matching the Leagify output contract."""

from __future__ import annotations

import csv
import html
from pathlib import Path
from typing import Dict, Optional, Tuple

POSITION_MAP: Dict[str, str] = {
    "OG": "IOL",
    "C": "IOL",
    "OC": "IOL",
}

SCHOOL_ALIASES: Dict[str, str] = {
    # NFLSE-specific aliases
    "Cal": "California",
    "FAU": "Florida Atlantic",
    "N.C. State": "NC State",
    "USF": "South Florida",
    # Carried over from MDDB SchoolExtensions.cs
    "Mississippi": "Ole Miss",
    "Pittsburgh": "Pitt",
    "Nicholls": "Nicholls State",
    "Lenoir-Rhyne": "Lenoir\u2013Rhyne",
    "CSU Pueblo": "Colorado State\u2013Pueblo",
    "UMass": "Massachusetts",
    "Central Connecticut": "Central Connecticut State",
    "Penn": "Pennsylvania",
    "Saint John's (MN)": "St. John's",
    "Saint John&#39;s (MN)": "St. John's",
}

ESPN_MIAMI_OH_LOGO_SUFFIX = "/193.png"


def normalize_player_name(name: str) -> str:
    """Clean HTML entities, smart apostrophes, and surrounding whitespace."""
    cleaned = html.unescape(name or "").strip()
    cleaned = cleaned.replace("\u2019", "'").replace("\u2018", "'")
    return cleaned


def normalize_position(position: str) -> str:
    """Normalize NFLSE position labels to Leagify/MDDB canonical codes."""
    pos = (position or "").strip().upper()
    return POSITION_MAP.get(pos, pos)


def normalize_school(school: str, college_logo: Optional[str] = None) -> str:
    """Normalize NFLSE school names to match info/SchoolStatesAndConferences.csv."""
    cleaned = html.unescape(school or "").strip()
    cleaned = cleaned.replace("\u2019", "'").replace("\u2018", "'")

    if cleaned == "Miami":
        if college_logo and college_logo.endswith(ESPN_MIAMI_OH_LOGO_SUFFIX):
            return "Miami (OH)"
        return "Miami (FL)"

    return SCHOOL_ALIASES.get(cleaned, cleaned)


def load_ranks_to_points(info_dir: Path) -> Dict[int, int]:
    """Load rank -> projected Leagify points from info/RanksToProjectedPoints.csv."""
    mapping: Dict[int, int] = {}
    csv_path = info_dir / "RanksToProjectedPoints.csv"
    with csv_path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            mapping[int(row["Rank"])] = int(row["Points"])
    return mapping


def load_school_states_and_conferences(info_dir: Path) -> Dict[str, Tuple[str, str]]:
    """Load school -> (conference, state) from info/SchoolStatesAndConferences.csv."""
    mapping: Dict[str, Tuple[str, str]] = {}
    csv_path = info_dir / "SchoolStatesAndConferences.csv"
    with csv_path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            school = row["School"].strip()
            conference = row["Conference"].strip()
            state = row["State"].strip()
            mapping[school] = (conference, state)
    return mapping


def load_school_logo_fallbacks(info_dir: Path) -> Dict[str, str]:
    """Load optional school -> ESPN logo URL fallback map."""
    mapping: Dict[str, str] = {}
    csv_path = info_dir / "SchoolLogoFallbacks.csv"
    if not csv_path.exists():
        return mapping
    with csv_path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            school = (row.get("School") or "").strip()
            url = (row.get("SchoolURL") or "").strip()
            if school and url:
                mapping[school] = url
    return mapping
