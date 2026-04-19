# NYS Property Tax Grievance Tool

Generates three print-ready HTML reports to support a **Form RP-524** assessment grievance in New York State. Enter your parcel ID once — the tool looks everything else up automatically and opens the reports in your browser.

Built for Orleans County, NY. The SODA pipeline works for any NYS municipality.

---

## What It Generates

| Report | What It Shows |
|--------|--------------|
| `assessment_increase.html` | Your assessment increase (2025 → 2026) in dollar and percent |
| `assessment_increases.html` | Your increase compared to every comparable property |
| `market_value_analysis.html` | Evidence that proposed assessments exceed actual sale prices, with legal argument for RP-524 Part 3 |

---

## Requirements

- **Python 3.10+**
- **Google Chrome** — used by the Beacon scraper to look up building data. ChromeDriver downloads automatically on first run.

### Install Chrome

**Ubuntu / Debian / WSL:**
```bash
wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
sudo apt install -y /tmp/chrome.deb
```

**macOS:**
```bash
brew install --cask google-chrome
```

### Install Python dependencies

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

---

## Running It

```bash
python3 generate_reports.py
```

That's it. On first run you'll be walked through a short setup — you only need your **parcel ID (SBL)** from your assessment notice. Everything else (municipality, 2025 assessment, 2026 proposed, building details) is fetched automatically from NYS Open Data and the county Beacon portal.

After setup, every subsequent run regenerates all three reports and opens them in your browser.

---

## First-Time Setup

When `subject.json` doesn't exist yet, the tool runs a one-time wizard:

```
── Step 1: Parcel ID (SBL / Print Key) ──────────────────────
  This is on your assessment notice or tax bill.
  Looks like:  57.-1-80   or   69.18-1-32

  Your SBL / Print Key: 57.-1-80

  Looking up your property in the NYS assessment roll...
  ✓ Found: 3271 Fruit Ave
    Municipality   : 343400
    Property class : 210 — One Family Year-Round Residence
    2025 assessment: $129,300
    Full mkt value : $189,588

  Is this your property? (yes/no): yes

── Step 2: Location details ──────────────────────────────────
  City / town name [Medina]:
  State [NY]:
  ZIP code [14103]:

── Step 3: NYS Equalization Rate ─────────────────────────────
  For Town of Ridgeway this is 0.97 (97%).
  Equalization rate [0.97]:

── Step 4: Fetching from Beacon ──────────────────────────────
  Looking up your 2026 proposed assessment and building details...
  ✓ 2026 proposed assessment : $183,900
  ✓ Building                 : 2288 sqft, built 1900, 4bd/2ba, 2.84 acres

  ✓ Saved to subject.json
```

Your property info is saved to `subject.json`. To update it (e.g. after the May 1 tentative roll drops), run:

```bash
python3 generate_reports.py --setup
```

---

## Options

| Flag | Description |
|------|-------------|
| *(none)* | Generate reports using cached data — fast, no network needed |
| `--refresh` | Re-scrape Beacon for updated building data and proposed assessments |
| `--setup` | Re-run the setup wizard to update your property info |
| `--year 2026` | Switch to a different NYS roll year |
| `--no-open` | Generate files without auto-opening browser |

---

## How It Works

1. **NYS Open Data (SODA)** — pulls all residential properties from the official assessment roll for your municipality
2. **Beacon (Schneider Geospatial)** — scrapes the county portal for 2026 proposed assessments, building details (sq ft, year built, beds/baths, acreage), and recent sale history — no API key required
3. **Comparable filtering** — applies NYS-standard tolerances to qualify comps (see below)
4. **Three reports** — generates formatted, print-ready HTML with assessment ratios, sale price comparisons, and the legal argument for your grievance filing

---

## Comparable Filtering

Tolerances are loosened for a rural market with limited housing stock:

| Criteria | Tolerance |
|----------|-----------|
| Property class | 210 (1-family) + 240 (rural res w/ acreage) |
| Square footage | ±40% of subject |
| Year built | ±30 years |
| Acreage | ±3 acres |
| Value range | 30%–200% of subject assessed value |

Adjust in the `COMP_TOLERANCES` dict in `tax_report.py`.

---

## Project Files

```
generate_reports.py   ← main entry point — run this
tax_report.py         ← inequality of assessment report (advanced use)
beacon_lookup.py      ← Beacon scraper module
subject.json          ← your property data (auto-created on first run)
rentcast_cache.json   ← cached Beacon data (speeds up repeat runs)
requirements.txt      ← Python dependencies
run.sh                ← shell wrapper (bash run.sh)
```

---

## NYS Grievance Timeline

| Date | Action |
|------|--------|
| **May 1** | Tentative Assessment Roll published — run `--setup` then `--year 2026` |
| **4th Tuesday in May** | Grievance Day — file Form RP-524 with Board of Assessment Review |
| **30 days after BAR decision** | Deadline to file SCAR (Small Claims Assessment Review) if denied |

---

## Data Sources

| Source | What It Provides | Cost |
|--------|-----------------|------|
| [NYS Open Data (SODA)](https://data.ny.gov/resource/7vem-aaz7.json) | Assessment values, SBL, address, property class, market value | Free, no key |
| [Orleans County Beacon](https://beacon.schneidercorp.com/) | 2026 proposed assessments, sq footage, year built, beds/baths, sale history | Free, no key |

---

## License

MIT
