# NYS Tax Assessment Inequality Finder

CLI tools to identify **Inequality of Assessment** for properties in the Town of Ridgeway and Village of Medina (Orleans County, NY). Compares a subject property against the NYS assessment roll to find lower-assessed comparable properties, supporting a Form RP-524 grievance filing.

## How It Works

1. **Pulls assessment data** from the [NYS Open Data SODA API](https://data.ny.gov/Government-Finance/Property-Assessment-Data-from-Local-Assessment-Rol/7vem-aaz7) (dataset `7vem-aaz7`)
2. **Enriches comparables** with building details (sq ft, year built, lot size, beds/baths) from the [RentCast API](https://www.rentcast.io/api)
3. **Filters by NYS comparable rules** — property class, square footage, year built, and acreage tolerances
4. **Calculates assessment ratios** and flags neighbors assessed at a lower effective rate
5. **Generates an HTML report** with qualified comps, filtered-out properties, and grievance calculations

## Setup

```bash
# Clone the repo
git clone https://github.com/YOUR_USERNAME/nys-tax-fight.git
cd nys-tax-fight

# Add your RentCast API key (50 free calls/month at rentcast.io/api)
echo "RENTCAST_API_KEY=your_key_here" > .env
```

No dependencies beyond Python 3.10+ standard library.

## Usage

### CLI Comparables Finder

```bash
# Run with RentCast enrichment (uses API calls)
python3 tax_comps.py --year 2025 --enrich-limit 30 --limit 150

# Skip RentCast (SODA assessment data only)
python3 tax_comps.py --year 2025 --skip-rentcast --limit 200

# JSON output
python3 tax_comps.py --year 2025 --enrich-limit 0 --json
```

### HTML Report Generator

```bash
# Generate report (uses cached RentCast data when available)
python3 tax_report.py --year 2025 --enrich-limit 0 --limit 150

# Generate and open in browser
python3 tax_report.py --year 2025 --enrich-limit 0 --open

# Custom output filename
python3 tax_report.py --year 2025 -o my_report.html
```

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `--year` | `2025` | Assessment roll year (use `2026` after May 1 tentative roll) |
| `--limit` | `150` | Max records to pull from SODA API |
| `--enrich-limit` | `40` | Max RentCast API calls (cached lookups are free) |
| `--skip-rentcast` | off | Skip RentCast entirely |
| `--json` | off | JSON output (tax_comps.py only) |
| `--open` | off | Open HTML report in browser (tax_report.py only) |
| `-o` | auto | Output filename (tax_report.py only) |

## Data Sources

| Source | What It Provides | Cost |
|--------|-----------------|------|
| [NYS Open Data (SODA)](https://data.ny.gov/resource/7vem-aaz7.json) | Assessment values, SBL, address, property class, market value | Free, no key |
| [RentCast API](https://www.rentcast.io/api) | Sq footage, year built, lot size, bedrooms, bathrooms | 50 calls/month free |
| [Orleans County Image Mate](https://orleans.sdgnys.com/) | Authoritative local assessment data (manual lookup) | Free |

## Comparable Filtering

Tolerances are set for a rural market with limited housing stock:

| Criteria | Tolerance |
|----------|-----------|
| Property Class | 210 (1-Family) + 240 (Rural Res w/ Acreage) |
| Square Footage | ±40% of subject |
| Year Built | ±30 years |
| Acreage | ±3 acres (town) / ±1 acre (village) |
| Value Range | 30%–200% of subject assessed value |

These can be tightened in the `COMP_TOLERANCES` dict in either script.

## RentCast Cache

RentCast lookups are cached in `rentcast_cache.json` to avoid burning API calls on repeat runs. The cache persists across runs — set `--enrich-limit 0` to use only cached data.

## Project Files

```
├── tax_comps.py          # CLI tool — find comps, print table
├── tax_report.py         # HTML report generator
├── rentcast_cache.json   # Cached RentCast API responses
├── taxes.md              # Technical project plan
├── TaxFight.md           # Grievance strategy & deadlines
├── .env                  # RentCast API key (not committed)
└── .gitignore
```

## NYS Grievance Timeline

| Date | Action |
|------|--------|
| **May 1** | Tentative Assessment Roll published — re-run tools with `--year 2026` |
| **4th Tuesday in May** | Grievance Day — file Form RP-524 with Board of Assessment Review |
| **30 days after BAR decision** | Deadline to file SCAR (Small Claims Assessment Review) if denied |

## License

MIT
