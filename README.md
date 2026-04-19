# NYS Tax Grievance Report Generator

Web application that generates three PDF reports to support a **Form RP-524** assessment grievance in New York State. Enter a parcel ID (SBL) and municipality code — the tool fetches all assessment data automatically and serves download links for the PDFs.

Built for Orleans County, NY. The SODA pipeline works for any NYS municipality.

---

## What It Generates

| Report | What It Shows |
|--------|--------------|
| **Assessment Increase Summary** | Your 2025 → 2026 increase in dollar and percent |
| **Comparable Properties Comparison** | Your increase vs. every comparable property in the municipality |
| **Market Value Analysis** | Evidence that proposed assessments exceed actual sale prices — legal argument for RP-524 Part 3 |

---

## Deployment Options

- **[Docker / Unraid](#docker--unraid-deployment)** — recommended, everything self-contained
- **[Local Python](#local-python-cli)** — command-line, no web UI

---

## Docker / Unraid Deployment

### Prerequisites

- Unraid 6.9+ with the **Community Applications** plugin
- Docker and **Compose Manager** plugin installed
- ~2 GB free space (Chrome is large)

### Step 1 — Create the appdata folder

In Unraid's terminal (or via SSH):

```bash
mkdir -p /mnt/user/appdata/taxweb
```

This folder stores the Beacon cache so repeat lookups are fast. It persists across container restarts.

### Step 2 — Add the stack via Compose Manager

1. In Unraid, go to **Docker → Compose Manager → Add New Stack**
2. Name it `taxweb`
3. Paste the contents of `docker-compose.yml`:

```yaml
services:
  taxweb:
    build: .
    image: taxweb:latest
    container_name: taxweb
    restart: unless-stopped
    ports:
      - "8765:8765"
    volumes:
      - /mnt/user/appdata/taxweb:/data
    environment:
      - PUID=1000
      - PGID=1000
      - PORT=8765
      - CACHE_FILE=/data/rentcast_cache.json
      - OUTPUT_DIR=/tmp/reports
```

> **Port:** Change `8765` on the left if that port is already in use.
> **PUID/PGID:** Match your Unraid user (usually `99`/`100` for `nobody`/`users`, or check with `id nobody`).

### Step 3 — Build and start

If building from source (cloned from Forgejo):

```bash
cd /path/to/taxweb
docker build -t taxweb:latest .
docker-compose up -d
```

Or from the Compose Manager UI, click **Build** then **Start**.

> ⚠️ First build downloads Google Chrome (~500 MB) and all Python dependencies. Expect 5–10 minutes. Subsequent starts are instant.

### Step 4 — Access the app

Open a browser and go to:

```
http://<your-unraid-ip>:8765
```

### Step 5 — Generate reports

1. Enter your **SBL / Print Key** from your assessment notice (e.g. `57.-1-80`)
2. Enter your **Municipality Code** (6-digit SWIS code from your tax bill, e.g. `343400` for Town of Ridgeway)
3. Click **Generate Reports**
4. A progress bar updates every few seconds while the tool fetches data from NYS Open Data and the Beacon county portal (2–5 minutes on first run, much faster if the property is cached)
5. Three PDF download buttons appear when done

---

### Unraid Tips

**Check container logs** if something goes wrong:
```bash
docker logs taxweb
```

**Pre-load the cache** by copying an existing `rentcast_cache.json` into `/mnt/user/appdata/taxweb/` before starting — this makes the first run fast for cached properties.

**Update the image** after pulling new code:
```bash
docker build -t taxweb:latest .
docker-compose up -d --force-recreate
```

**Autostart:** The container has `restart: unless-stopped` so it starts automatically when Unraid boots.

---

## Local Python (CLI)

For local use without Docker.

### Requirements

- Python 3.10+
- Google Chrome

**Install Chrome (Ubuntu/Debian/WSL):**
```bash
wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
sudo apt install -y /tmp/chrome.deb
```

**Install Chrome (macOS):**
```bash
brew install --cask google-chrome
```

**Install Python dependencies:**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### Run

```bash
python3 generate_reports.py
```

On first run a wizard prompts for your SBL. It auto-fills everything else from NYS Open Data and Beacon. Subsequent runs regenerate all three reports using cached data and open them in your browser.

**CLI flags:**

| Flag | Description |
|------|-------------|
| *(none)* | Generate reports from cache — fast, no network |
| `--refresh` | Re-scrape Beacon for updated proposed assessments and building data |
| `--setup` | Re-run the wizard to update your property info |
| `--year 2026` | Switch to a different NYS roll year |
| `--no-open` | Generate files without auto-opening browser |

---

## How It Works

1. **NYS Open Data (SODA)** — pulls all residential properties from the official assessment roll for your municipality via `data.ny.gov`
2. **Beacon (Schneider Geospatial)** — scrapes the Orleans County portal using headless Chrome for 2026 proposed assessments, building details (sq ft, year built, beds/baths, acreage), and recent sale history — no API key required
3. **Comparable filtering** — applies NYS-standard tolerances to qualify comps (±40% sq ft, ±30 years, ±3 acres)
4. **Report generation** — produces three HTML reports, then Chrome prints each to PDF (web app) or opens them in your browser (CLI)

---

## Comparable Filtering Criteria

| Criteria | Tolerance |
|----------|-----------|
| Property class | 210 (1-family) + 240 (rural residential) |
| Square footage | ±40% of subject |
| Year built | ±30 years |
| Acreage | ±3 acres |
| Value range | 30%–200% of subject assessed value |

Adjust tolerances in `COMP_TOLERANCES` in `tax_report.py`.

---

## Project Structure

```
app.py                ← Flask web server
worker.py             ← Background job: SODA → Beacon → HTML → PDF
pdf_utils.py          ← Headless Chrome PDF conversion
templates/index.html  ← Web UI
generate_reports.py   ← Report generator (web library API + CLI entry point)
tax_report.py         ← Comparable analysis and inequality report
beacon_lookup.py      ← Beacon scraper
setup_subject.py      ← SODA property lookup
Dockerfile            ← Python 3.11 + Chrome
docker-compose.yml    ← Unraid-ready stack definition
requirements.txt      ← Python dependencies
```

---

## NYS Grievance Timeline

| Date | Action |
|------|--------|
| **May 1** | Tentative Assessment Roll published — run `--refresh` or `--setup --year 2026` |
| **4th Tuesday in May** | Grievance Day — file Form RP-524 with Board of Assessment Review |
| **30 days after BAR decision** | Deadline to file SCAR (Small Claims Assessment Review) if denied |

---

## Data Sources

| Source | What It Provides | Cost |
|--------|-----------------|------|
| [NYS Open Data (SODA)](https://data.ny.gov/resource/7vem-aaz7.json) | Assessment values, SBL, address, property class, market value | Free, no key |
| [Orleans County Beacon](https://beacon.schneidercorp.com/) | 2026 proposed assessments, building details, sale history | Free, no key |

---

## License

MIT
