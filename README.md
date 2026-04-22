# NYS Tax Grievance Report Generator

A free, self-hosted web tool that automatically generates three PDF reports to support a **Form RP-524 property tax grievance** in New York State.

You enter your parcel ID and municipality — the tool does the rest. It pulls your assessment data from NYS Open Data, looks up building details and your neighbors' proposed assessments from the county portal, and produces ready-to-print PDFs.

> Built for Orleans County, NY. Works for any NYS municipality that uses the Beacon (Schneider Geospatial) portal.

---

## What It Generates

| Report | What It Shows |
|--------|--------------|
| **Assessment Increase Summary** | Your 2025 → 2026 increase in dollars and percent |
| **Comparable Properties Comparison** | Your increase vs. every comparable property in the municipality |
| **Market Value Analysis** | Evidence that proposed assessments exceed actual sale prices — legal argument for RP-524 Part 3 |

Each report is designed to be printed and submitted alongside your Form RP-524.

---

## Before You Start — What You'll Need

1. **Your SBL / Print Key** — the parcel ID on your assessment notice or tax bill. Looks like `57.-1-80` or `69.18-1-32`.
2. **Your Municipality (SWIS) Code** — a 6-digit number, also on your tax bill. For the Town of Ridgeway it's `343400`. If you're unsure, search "[your town name] NY SWIS code".

That's it. The tool finds everything else automatically.

---

## Setup Options

Choose the method that fits your situation:

| Method | Best For |
|--------|----------|
| [Docker Desktop (Windows/Mac)](#option-a--docker-desktop-windowsmac) | Most people — easiest setup, no programming required |
| [Docker on Linux](#option-b--docker-on-linux) | Linux users comfortable with a terminal |
| [Unraid](#option-c--unraid) | Unraid home server users |
| [Plain Python](#option-d--plain-python-no-docker) | If you can't install Docker |

---

## Option A — Docker Desktop (Windows/Mac)

This is the recommended path for most people. Docker bundles everything the app needs (including Chrome) into a single package.

### Step 1 — Install Docker Desktop

- **Windows:** Download from [docker.com/products/docker-desktop](https://www.docker.com/products/docker-desktop/). Run the installer and restart your computer when prompted.
- **Mac:** Same link — choose the Mac download. Drag Docker to your Applications folder and open it.

After installing, open Docker Desktop and wait for it to show **"Docker Desktop is running"** in the bottom left corner.

### Step 2 — Create a folder to store your data

This folder keeps your cached data so repeat lookups are fast.

- **Windows:** Open File Explorer and create a folder at `C:\taxweb-data`
- **Mac:** Open Terminal (search for it in Spotlight) and run:
  ```
  mkdir ~/taxweb-data
  ```

### Step 3 — Open a terminal

- **Windows:** Press `Windows + R`, type `cmd`, press Enter
- **Mac:** Open the **Terminal** app (search Spotlight for "Terminal")

### Step 4 — Run the container

Paste this command and press Enter. Replace the path if you used a different folder in Step 2.

**Windows:**
```
docker run -d --name taxweb -p 8765:8765 -v C:\taxweb-data:/data -e CACHE_FILE=/data/rentcast_cache.json kagzaz/taxweb:latest
```

**Mac:**
```
docker run -d --name taxweb -p 8765:8765 -v ~/taxweb-data:/data -e CACHE_FILE=/data/rentcast_cache.json kagzaz/taxweb:latest
```

Docker will download the image the first time (~1.5 GB — this can take a few minutes depending on your internet speed). You'll see a long string of letters and numbers when it's done — that means it worked.

### Step 5 — Open the app

Open your web browser and go to:

```
http://localhost:8765
```

You should see the Tax Grievance Report Generator. Enter your SBL and municipality code and click **Generate Reports**. The first run takes 2–5 minutes while it looks up your property and comparables. Subsequent runs are much faster thanks to caching.

### Stopping and restarting

**Stop the container:**
```
docker stop taxweb
```

**Start it again later:**
```
docker start taxweb
```

**Update to a new version:**
```
docker stop taxweb
docker rm taxweb
docker pull kagzaz/taxweb:latest
```
Then re-run the Step 4 command.

---

## Option B — Docker on Linux

### Step 1 — Install Docker

If Docker isn't already installed, follow the [official instructions for your distro](https://docs.docker.com/engine/install/). For Ubuntu/Debian:

```bash
sudo apt-get update
sudo apt-get install -y docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker $USER   # lets you run docker without sudo (log out and back in after this)
```

### Step 2 — Create a data folder

```bash
mkdir -p ~/taxweb-data
```

### Step 3 — Run the container

```bash
docker run -d \
  --name taxweb \
  -p 8765:8765 \
  -v ~/taxweb-data:/data \
  -e CACHE_FILE=/data/rentcast_cache.json \
  -e OUTPUT_DIR=/tmp/reports \
  kagzaz/taxweb:latest
```

### Step 4 — Open the app

```
http://localhost:8765
```

### Useful commands

```bash
docker logs taxweb        # see what the app is doing / check for errors
docker stop taxweb        # stop the container
docker start taxweb       # start it again
docker restart taxweb     # restart if it seems stuck
```

---

## Option C — Unraid

### Prerequisites

- Unraid 6.9+ with the **Community Applications** and **Compose Manager** plugins installed
- ~2 GB free space on your cache drive

### Step 1 — Create the appdata folder

In Unraid's terminal (Main → Terminal button, or SSH in):

```bash
mkdir -p /mnt/user/appdata/taxweb
```

### Step 2 — Add the stack via Compose Manager

1. Go to **Docker → Compose Manager → Add New Stack**
2. Name it `taxweb`
3. Paste this into the Compose file editor:

```yaml
services:
  taxweb:
    image: kagzaz/taxweb:latest
    container_name: taxweb
    restart: unless-stopped
    ports:
      - "8765:8765"
    volumes:
      - /mnt/user/appdata/taxweb:/data
    environment:
      - PORT=8765
      - CACHE_FILE=/data/rentcast_cache.json
      - OUTPUT_DIR=/tmp/reports
      - ROLL_YEAR=2025
```

> **Port conflict?** Change the first `8765` (e.g. `8766:8765`) if something else is already using that port.

4. Click **Save** then **Start**. Docker will pull the image from Docker Hub automatically (~1.5 GB on first pull).

### Step 3 — Access the app

```
http://<your-unraid-ip>:8765
```

Replace `<your-unraid-ip>` with your Unraid server's local IP address (visible on the Unraid dashboard).

### Updating

```bash
docker-compose pull
docker-compose up -d --force-recreate
```

Or use the **Update** button in Compose Manager.

---

## Option D — Plain Python (No Docker)

Use this if you can't install Docker. You'll need Python 3.10+ and Google Chrome installed on your computer.

### Step 1 — Install Python

- **Windows:** Download from [python.org/downloads](https://www.python.org/downloads/). During installation, **check the box that says "Add Python to PATH"**.
- **Mac:** Python 3 usually comes pre-installed. Open Terminal and type `python3 --version` to check. If not found, download from python.org.
- **Linux:** `sudo apt install python3 python3-pip python3-venv`

### Step 2 — Install Google Chrome

- **Windows/Mac:** Download from [google.com/chrome](https://www.google.com/chrome/) and install normally.
- **Ubuntu/Debian/WSL:**
  ```bash
  wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
  sudo apt install -y /tmp/chrome.deb
  ```

### Step 3 — Download this project

Click the green **Code** button at the top of this page, then **Download ZIP**. Extract it somewhere on your computer (e.g. your Desktop).

Or if you have Git:
```bash
git clone https://github.com/Dasnusnu/NYS-Tax-Grievance-Web.git
cd NYS-Tax-Grievance-Web
```

### Step 4 — Install Python dependencies

Open a terminal (or Command Prompt on Windows) and navigate to the folder you extracted. Then run:

```bash
python3 -m venv .venv
```

**Mac/Linux — activate the virtual environment:**
```bash
source .venv/bin/activate
```

**Windows — activate the virtual environment:**
```
.venv\Scripts\activate
```

Then install the dependencies:
```bash
pip install -r requirements.txt
```

> This may take a few minutes — it's downloading the libraries the app needs.

### Step 5 — Start the web app

```bash
python3 app.py
```

You should see:
```
* Running on http://127.0.0.1:8765
```

Open your browser and go to `http://localhost:8765`.

> **Keep this terminal window open** while you're using the app. Closing it stops the server.

### Step 6 — Generate reports

Enter your SBL and municipality code and click **Generate Reports**. The first run takes 2–5 minutes. A browser window may flash briefly — that's Chrome fetching data in the background, it's normal.

---

## Troubleshooting

**The app won't start / port already in use**
> Another app is using port 8765. Change the port number in the run command (e.g. `-p 8766:8765`) then visit `http://localhost:8766`.

**"SBL not found" error**
> Double-check your SBL format — it should match exactly what's on your assessment notice, including dots and dashes (e.g. `57.-1-80`). Try removing any leading zeros.

**The progress bar gets stuck**
> Chrome may have had trouble loading the county Beacon site. Click **Generate Reports** again — it may work on retry. If it consistently fails, the Beacon site may be temporarily down.

**Two people use it at the same time and it freezes**
> The app handles one job at a time best. Restart the container (`docker restart taxweb`) and have one person go at a time.

**Reports downloaded but PDFs are blank or look wrong**
> This is rare. Try using the `--refresh` flag if running via CLI, or wait a few minutes and regenerate. The Beacon site occasionally returns incomplete data.

---

## How It Works

1. **NYS Open Data (SODA)** — pulls all residential properties from the official NYS assessment roll for your municipality, free via [data.ny.gov](https://data.ny.gov)
2. **Beacon (Schneider Geospatial)** — uses headless Chrome to look up your 2026 proposed assessment, building details (sq ft, year built, beds/baths, acreage), and recent sale history from the county portal — no account or API key required
3. **Comparable filtering** — finds properties similar to yours using NYS-standard tolerances and computes assessment ratios
4. **Report generation** — builds three HTML reports, converts them to PDFs for download

---

## NYS Grievance Timeline

| Date | Action |
|------|--------|
| **May 1** | Tentative Assessment Roll published — regenerate reports with fresh data |
| **4th Tuesday in May** | Grievance Day — file Form RP-524 with your Board of Assessment Review |
| **30 days after BAR decision** | Deadline to file SCAR (Small Claims Assessment Review) if denied |

---

## Comparable Filtering Criteria

The tool qualifies comparables using these NYS-standard tolerances:

| Criteria | Tolerance |
|----------|-----------|
| Property class | 210 (1-family) + 240 (rural residential) |
| Square footage | ±40% of subject |
| Year built | ±30 years |
| Acreage | ±3 acres |
| Value range | 30%–200% of subject assessed value |

These can be adjusted in `COMP_TOLERANCES` in `tax_report.py` if needed for your market.

---

## Data Sources

| Source | What It Provides | Cost |
|--------|-----------------|------|
| [NYS Open Data (SODA)](https://data.ny.gov/resource/7vem-aaz7.json) | Assessment values, SBL, address, property class, market value | Free, no key needed |
| [Orleans County Beacon](https://beacon.schneidercorp.com/) | 2026 proposed assessments, building details, sale history | Free, no key needed |

---

## License

MIT — free to use, modify, and share.
