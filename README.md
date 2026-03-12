# NYS Property Tax Grievance Tool

CLI tool for identifying **Inequality of Assessment** under New York State law. Given your property's SBL, it automatically pulls assessment data, scrapes building details from the county portal, finds comparable properties assessed at a lower ratio, and generates a print-ready HTML report for filing **Form RP-524**.

Built for Orleans County, NY — but the SODA pipeline works for any NYS municipality.

---

## How It Works

1. **SODA API** — pulls all residential properties from the official NYS assessment roll for your municipality
2. **Beacon (Schneider Geospatial)** — scrapes the county portal for building characteristics (sq ft, year built, lot size, beds/baths) — no API key required
3. **NYS comparable filtering** — applies ±40% sq ft, ±30 year, ±3 acre tolerances to qualify comps
4. **Ratio analysis** — flags properties assessed at a lower ratio (assessed ÷ market value) than yours
5. **HTML report** — generates a formatted, print-ready report with grievance calculations for RP-524

---

## Requirements

- **Python 3.10+**
- **Google Chrome** — required by the Beacon scraper to bypass Cloudflare. ChromeDriver is downloaded automatically by `seleniumbase` on first run.

### Install Chrome (if not already installed)

**Ubuntu / Debian / WSL:**
```bash
wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
sudo apt install -y /tmp/chrome.deb
```

**macOS:**
```bash
brew install --cask google-chrome
```

**Windows (WSL):** Install Chrome inside WSL (use the Ubuntu/Debian instructions above), not on the Windows side. The tool runs Chrome headlessly inside the WSL environment.

Verify Chrome is installed:
```bash
google-chrome --version   # Linux / WSL
# or
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --version  # macOS
```

---

## Setup

```bash
# 1. Clone the repo
git clone https://github.com/YOUR_USERNAME/nys-tax-fight.git
cd nys-tax-fight

# 2. Create virtualenv and install Python dependencies
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. Look up your equalization rate
#    https://www.tax.ny.gov/research/property/assess/ratios/
#    Find your municipality and note the rate for your roll year (e.g. 0.97 for 97%)

# 4. Run — provide your SBL and equalization rate
python3 grievance.py --sbl "57.-1-80" --eq-rate 0.97 --open
```

That's it. The tool auto-fetches your assessment data and building details, finds comparables, and opens the report.

> **Finding your SBL:** Look it up on your tax bill, assessment notice, or at your county's property search portal.

---

## Usage

### Primary Tool

```bash
python3 grievance.py --sbl "57.-1-80" --eq-rate 0.97
```

| Flag | Default | Description |
|------|---------|-------------|
| `--sbl` | required | Your property SBL (e.g. `57.-1-80`) |
| `--eq-rate` | `1.0` | Equalization rate as decimal (e.g. `0.97` for 97%) |
| `--year` | `2025` | Assessment roll year |
| `--limit` | `150` | Max comp candidates to pull from SODA |
| `--enrich-limit` | `50` | Max Beacon lookups for building data |
| `--output` / `-o` | auto | Output HTML filename |
| `--open` | off | Open report in browser when done |

### Advanced Tools

```bash
# CLI comparables table (no HTML)
python3 tax_comps.py --datasource beacon --year 2025

# HTML report only (assumes subject.json already configured)
python3 tax_report.py --datasource beacon --open

# Configure subject property separately
python3 setup_subject.py --sbl "57.-1-80" --eq-rate 0.97 --year 2025

# Datasource options for tax_comps / tax_report
--datasource beacon     # default — scrapes county Beacon portal
--datasource cache      # use cached data only (no network calls)
--datasource rentcast   # RentCast API (requires RENTCAST_API_KEY in .env)
```

---

## Data Sources

| Source | What It Provides | Cost |
|--------|-----------------|------|
| [NYS Open Data (SODA)](https://data.ny.gov/resource/7vem-aaz7.json) | Assessment values, SBL, address, property class, market value | Free, no key |
| [Orleans County Beacon](https://beacon.schneidercorp.com/) | Sq footage, year built, lot size, beds/baths (authoritative county records) | Free, no key |
| RentCast API (optional) | Same building fields via third-party API | 50 calls/month free |

---

## Comparable Filtering

Tolerances are set for a rural market with limited housing stock:

| Criteria | Tolerance |
|----------|-----------|
| Property class | 210 (1-family) + 240 (rural res w/ acreage) |
| Square footage | ±40% of subject |
| Year built | ±30 years |
| Acreage | ±3 acres (town) / ±1 acre (village) |
| Value range | 30%–200% of subject assessed value |

Adjust in the `COMP_TOLERANCES` dict in `tax_comps.py` or `tax_report.py`.

---

## Project Files

```
├── grievance.py          # All-in-one entry point
├── tax_comps.py          # CLI comparables finder (table output)
├── tax_report.py         # HTML report generator
├── beacon_lookup.py      # Beacon scraper module (batch enrichment)
├── setup_subject.py      # Configure subject.json from SBL
├── subject.json          # Your property config (auto-generated)
├── rentcast_cache.json   # Cached building data (shared by all tools)
├── requirements.txt      # Python dependencies
├── beacon_scraper/       # Standalone Beacon scraper (single-property lookup)
└── .env                  # Optional: RENTCAST_API_KEY
```

---

## NYS Grievance Timeline

| Date | Action |
|------|--------|
| **May 1** | Tentative Assessment Roll published — re-run with `--year 2026` |
| **4th Tuesday in May** | Grievance Day — file Form RP-524 with Board of Assessment Review |
| **30 days after BAR decision** | Deadline to file SCAR (Small Claims Assessment Review) if denied |

---

## License

MIT
