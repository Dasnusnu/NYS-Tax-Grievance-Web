# Beacon Scraper Extension

This extension provides an experimental scraper for the **Orleans County Beacon (Schneider Geospatial)** portal. It extracts authoritative building characteristics directly from the county's official records, bypassing the limitations of state-wide assessment rolls.

## Purpose
The primary project uses the NYS Open Data API and RentCast. However, RentCast data can sometimes be missing or inaccurate for rural properties. This tool:
1. Scrapes the official Orleans County Beacon site.
2. Extracts **Living Area**, **Year Built**, **Acreage**, **Bedrooms**, and **Bathrooms**.
3. Maps this data to the RentCast JSON format.
4. **Updates `rentcast_cache.json`** in the root directory so the main `tax_report.py` and `tax_comps.py` tools can use the official data without needing a RentCast API call.

## Requirements
To keep the root project dependency-free, this scraper uses its own requirements:
- **Python 3.10+**
- **Google Chrome** (or Chromium)
- **SeleniumBase**: Handles Cloudflare bypass and browser automation.

## Setup
1. Navigate to the extension directory:
   ```bash
   cd beacon_scraper
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Usage
Run the scraper with a search term and specify the type (`--type sbl` or `--type address`):

```bash
# Search by SBL (Default)
python3 beacon_scraper/beacon_scraper.py "57.-1-80" --type sbl

# Search by Address
python3 beacon_scraper/beacon_scraper.py "3271 Fruit Ave" --type address
```

### What happens when you run it:
1. **Automation:** A browser window opens (Undetected Mode) to handle Cloudflare and the Beacon "I Agree" disclaimer.
2. **Search:** It automatically navigates to the search field and enters your term.
3. **Extraction:** It parses the Property Report for building details.
4. **Caching:** It prints the mapped data to the console and saves it into `rentcast_cache.json` under the property's address.

## Integration with Main Project
Once you have scraped a property, simply run the main reporting tools. They will find the data in the cache:
```bash
# The report will now use the data scraped from Beacon
python3 tax_report.py --year 2025
```

## Troubleshooting
- **X11 display failed:** If running on a server without a GUI, you may need `xvfb`:
  ```bash
  sudo apt install -y xvfb
  ```
- **Element Not Interactable:** The scraper includes JS-fallback methods to handle the complex Beacon UI. If it fails, it saves a `debug_result_page.png` for inspection.
- **Dynamic Selectors:** Beacon site IDs can change. The scraper uses partial matching (`[id*="..."]`) to remain resilient.
