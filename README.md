# prospect-scraper-nflse

Automated daily scraper for the [NFL Stock Exchange Big Board](https://nflseshow.com/big-board), outputting Leagify-compatible CSV rankings and school/state rollups.

Built with Python 3 standard library only (zero third-party dependencies, no browser automation).

## Output Structure

Running the scraper auto-detects the draft year from the page title (e.g. `2027`) and writes six CSVs under `ranks/{year}/`:

| File | Description |
|---|---|
| `players/{yyyy-MM-dd}-ranks.csv` | Daily prospect snapshot (11 columns matching the Leagify/MDDB contract) |
| `{year}ranks.csv` | Longitudinal history across all scrape dates (idempotent per date; tracks historical `Peak`) |
| `schools/{yyyy-MM-dd}-top-schools.csv` | Daily school totals (`School,Conference,ProjectedPoints,NumberOfProspects,SchoolURL`) |
| `states/{yyyy-MM-dd}-top-states.csv` | Daily state totals (`State,ProjectedPoints,NumberOfSchools,NumberOfProspects`) |
| `{year}BoardInfo.csv` | Daily board metadata log (`ScrapeDate,BigBoardsUsed,MockDraftsUsed,TeamBasedMockDraftsUsed,ProspectCount,LastUpdated`) |
| `{year}SchoolInfo.csv` | Daily top-school summary log (`ScrapeDate,NumberOfSchools,TopSchool,TopProjectedPoints,ProspectCountForTopSchool`) |

### Historical Archive

* **`ranks/2022/` – `ranks/2026/`**: Archived snapshots migrated from `zo0o0ot/prospect-scraper-mddb-2022` (Mock Draft Database consensus big boards).
* **`ranks/2027/` onward**: Fresh time series sourced exclusively from NFL Stock Exchange (`nflseshow.com/big-board`).

## Normalization Rules

* **All prospects included:** Explicit `predictiveRank` values come first (`1..N`), followed by unranked pool entries (`predictiveRank: null`) assigned sequential array ranks (`1` projected point each beyond rank 300).
* **Positions:** `OG`, `C`, and `OC` are normalized to `IOL` to match the 2022–2027 Leagify CSV schema.
* **Schools:** Aliased via `scraper/normalize.py` (including `Miami` → `Miami (FL)` / `Miami (OH)` disambiguated by ESPN logo ID, `Cal` → `California`, `FAU` → `Florida Atlantic`, `N.C. State` → `NC State`, `USF` → `South Florida`, `Pittsburgh` → `Pitt`) and joined against `info/SchoolStatesAndConferences.csv`.
* **School logos (`SchoolURL`):** Extracted from NFLSE `collegeLogo` (ESPN CDN) with fallbacks from `info/SchoolLogoFallbacks.csv`.

## Usage

```bash
# Run unit tests
python3 -m unittest discover -s tests -v

# Dry run against the live site
python3 -m scraper --dry-run --fail-on-unmapped

# Live scrape and write CSVs under ranks/
python3 -m scraper --fail-on-unmapped

# Offline test against a saved HTML snapshot
python3 -m scraper --input-html /tmp/nflse_big_board.html --dry-run
```

## Daily Automation

`.github/workflows/daily-scrape.yml` runs once per day at `13:00 UTC` (7:00 AM CST / 8:00 AM CDT) and can also be triggered manually via **Actions → Daily NFLSE Big Board Scrape → Run workflow**.

If NFLSE adds a prospect from a school not yet in `info/SchoolStatesAndConferences.csv` (or `SCHOOL_ALIASES`), `--fail-on-unmapped` fails the workflow before writing so you get notified rather than committing empty-state rows.
