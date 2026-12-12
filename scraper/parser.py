"""Fetch and parse the NFLSE Big Board HTML payload (vinext RSC flight chunks)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import time
from typing import List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_URL = "https://nflseshow.com/big-board"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

RSC_PUSH_RE = re.compile(r'\.rsc\.push\(("(?:[^"\\]|\\.)*")\)')
TITLE_YEAR_RE = re.compile(r"<title>\s*(20\d{2})\s+NFL Big Board", re.IGNORECASE)


@dataclass(frozen=True)
class RawProspect:
    id: str
    name: str
    school: str
    position: str
    advanced_position: Optional[str]
    predictive_rank: Optional[int]
    headshot: Optional[str]
    college_logo: Optional[str]
    array_index: int  # 1-based position in NFLSE payload


@dataclass(frozen=True)
class ParsedBoard:
    draft_year: Optional[str]
    prospects: List[RawProspect]
    ranked_count: int
    unranked_count: int


def fetch_html(
    url: str = DEFAULT_URL,
    retries: int = 3,
    timeout: int = 30,
    user_agent: str = DEFAULT_USER_AGENT,
) -> str:
    """Fetch raw HTML from NFLSE with simple exponential backoff."""
    last_error: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            req = Request(
                url,
                headers={
                    "User-Agent": user_agent,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            with urlopen(req, timeout=timeout) as resp:
                charset = resp.headers.get_content_charset() or "utf-8"
                return resp.read().decode(charset, errors="replace")
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(attempt * 2)
    raise RuntimeError(f"Failed to fetch {url} after {retries} attempts: {last_error}")


def extract_draft_year(html_text: str) -> Optional[str]:
    """Detect the draft class year from the page title, e.g. '2027 NFL Big Board...'."""
    match = TITLE_YEAR_RE.search(html_text)
    return match.group(1) if match else None


def _extract_players_list(html_text: str) -> List[dict]:
    """Decode vinext `.rsc.push(...)` payloads and return the `players` list."""
    raw_chunks = RSC_PUSH_RE.findall(html_text)
    if not raw_chunks:
        raise ValueError(
            "No `.rsc.push(...)` chunks found in HTML. NFLSE page structure may have changed."
        )

    decoded_stream = "".join(json.loads(chunk) for chunk in raw_chunks)
    for line in decoded_stream.splitlines():
        if '"players"' not in line:
            continue
        colon_idx = line.find(":")
        if colon_idx < 0:
            continue
        try:
            payload = json.loads(line[colon_idx + 1 :])
        except json.JSONDecodeError:
            continue
        if (
            isinstance(payload, list)
            and len(payload) >= 4
            and isinstance(payload[3], dict)
            and isinstance(payload[3].get("players"), list)
        ):
            return payload[3]["players"]

    raise ValueError(
        "Could not locate `players` array in decoded RSC chunks. "
        "NFLSE payload schema may have changed."
    )


def _clean_optional_str(value: object) -> Optional[str]:
    if value is None or value == "$undefined":
        return None
    text = str(value).strip()
    return text if text else None


def parse_board_html(html_text: str) -> ParsedBoard:
    """Parse NFLSE big-board HTML into structured RawProspect objects."""
    draft_year = extract_draft_year(html_text)
    raw_players = _extract_players_list(html_text)

    if not raw_players:
        raise ValueError("Parsed `players` array is empty.")

    prospects: List[RawProspect] = []
    ranked_count = 0
    unranked_count = 0

    for idx, entry in enumerate(raw_players, start=1):
        pred_rank_raw = entry.get("predictiveRank")
        pred_rank: Optional[int]
        if pred_rank_raw is None or pred_rank_raw == "$undefined":
            pred_rank = None
            unranked_count += 1
        else:
            pred_rank = int(pred_rank_raw)
            ranked_count += 1

        prospects.append(
            RawProspect(
                id=str(entry.get("id", "")).strip(),
                name=str(entry.get("name", "")).strip(),
                school=str(entry.get("school", "")).strip(),
                position=str(entry.get("position", "")).strip(),
                advanced_position=_clean_optional_str(entry.get("advancedPosition")),
                predictive_rank=pred_rank,
                headshot=_clean_optional_str(entry.get("headshot")),
                college_logo=_clean_optional_str(entry.get("collegeLogo")),
                array_index=idx,
            )
        )

    # Sort so explicit predictiveRank values always appear first in rank order,
    # followed by unranked players in their original array order.
    ordered = sorted(
        prospects,
        key=lambda p: (p.predictive_rank is None, p.predictive_rank or p.array_index, p.array_index),
    )

    return ParsedBoard(
        draft_year=draft_year,
        prospects=ordered,
        ranked_count=ranked_count,
        unranked_count=unranked_count,
    )
