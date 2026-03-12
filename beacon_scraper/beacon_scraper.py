#!/usr/bin/env python3
"""
Orleans County Beacon Scraper
Bypasses Cloudflare using SeleniumBase (UC Mode) to extract
official assessment data directly from Schneider Corp Beacon.

Usage:
    python3 beacon_scraper.py --sbl "73.5-3-2"
    python3 beacon_scraper.py --address "366 West Park St"
"""

import sys
import time
import json
import argparse
import re
from seleniumbase import SB
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://beacon.schneidercorp.com/Application.aspx?AppID=1322&LayerID=45137&PageTypeID=2&PageID=17527"
CACHE_FILE = Path(__file__).parent.parent / "rentcast_cache.json"


def load_cache():
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text())
        except:
            return {}
    return {}


def save_cache(cache):
    CACHE_FILE.write_text(json.dumps(cache, indent=2))


def clean_int(val):
    if not val: return None
    try:
        return int(str(val).replace(',', '').split('.')[0])
    except:
        return None


def clean_float(val):
    if not val: return None
    try:
        return float(str(val).replace(',', ''))
    except:
        return None


def get_first(d, *keys):
    for k in keys:
        if d.get(k): return d[k]
    return None


def scrape_property(search_term, search_type="sbl"):
    print(f"[*] Searching Beacon for {search_type}: {search_term}")

    with SB(uc=True, headless=True) as sb:
        # 1. Load the search page
        sb.uc_open_with_reconnect(BASE_URL, reconnect_time=5)
        time.sleep(3)

        # 2. Handle disclaimer if present
        sb.click_if_visible('#ctlBodyPane_ctl00_ctl01_btnAccept')
        time.sleep(1)

        # 3. Fill the search input via JS (typeahead widget requires it)
        if search_type == "sbl":
            input_id = "ctlBodyPane_ctl02_ctl01_srch1_txtInput"
            button_id = "ctlBodyPane_ctl02_ctl01_srch1_btnSearch"
        else:
            input_id = "ctlBodyPane_ctl01_ctl01_txtAddress"
            button_id = "ctlBodyPane_ctl01_ctl01_btnSearch"

        sb.wait_for_element_visible(f"#{input_id}", timeout=15)
        sb.execute_script(f"""
            var el = document.getElementById('{input_id}');
            el.value = '{search_term}';
            el.dispatchEvent(new Event('input', {{bubbles: true}}));
            el.dispatchEvent(new Event('change', {{bubbles: true}}));
        """)
        time.sleep(1)
        sb.execute_script(f"document.getElementById('{button_id}').click();")
        time.sleep(5)

        url = sb.get_current_url()

        # 4. If on results page, click the exact-match row
        if "PageTypeID=3" in url:
            exact_selector = f'a.normal-font-label[title$="{search_term}"]'
            if not sb.is_element_visible(exact_selector):
                print(f"[!] No exact match found for '{search_term}' in results.")
                return None
            print(f"[*] Multiple results — selecting exact match...")
            sb.click(exact_selector)
            time.sleep(5)
            url = sb.get_current_url()

        # 5. Confirm we're on the detail page (PageTypeID=4)
        if "PageTypeID=4" not in url:
            print(f"[!] Could not reach property detail page. URL: {url}")
            return None

        # 6. Extract all label/value pairs from the report tables
        raw_data = sb.execute_script("""
            var data = {};
            document.querySelectorAll('tr').forEach(function(row) {
                var cells = row.querySelectorAll('td, th');
                if (cells.length >= 2) {
                    var label = cells[0].innerText.trim().replace(/:$/, '');
                    var value = cells[1].innerText.trim();
                    if (label && value && label.length < 60) {
                        data[label] = value;
                    }
                }
            });
            return data;
        """)

        # 7. Extract the address cleanly from the property header
        page_text = sb.execute_script("""
            var el = document.querySelector('[id*="lblAddress"], [id*="lblLocation"], [id*="lblPropertyAddress"]');
            if (el) return el.innerText.trim();
            // Fallback: parse from full page text
            var full = document.body.innerText;
            var match = full.match(/Property Address:\\s*([^\\n]+)/i);
            return match ? match[1].trim() : '';
        """) or ""

        address = page_text.strip().lower()

        # 8. Map to RentCast-compatible format
        rc_data = {
            "squareFootage": clean_int(get_first(raw_data,
                "Living Area", "Total Living Area", "Finished Sq Ft", "Total Sq Ft")),
            "yearBuilt": clean_int(get_first(raw_data,
                "Year Built", "Yr Built")),
            "lotSize": None,
            "bedrooms": clean_int(get_first(raw_data,
                "Number of Bedrooms", "Bedrooms", "Beds")),
            "bathrooms": clean_int(get_first(raw_data,
                "Number of Full Baths", "Full Baths", "Bathrooms")),
        }

        acreage_raw = get_first(raw_data, "Total Acreage/Size", "Acreage", "Lot Size")
        if acreage_raw:
            try:
                if " x " in acreage_raw.lower():
                    parts = acreage_raw.lower().split(" x ")
                    w = clean_float(parts[0])
                    d = clean_float(parts[1].split()[0])
                    if w and d:
                        rc_data["lotSize"] = int(w * d)
                else:
                    acres = clean_float(acreage_raw.split()[0])
                    if acres:
                        rc_data["lotSize"] = int(acres * 43560)
            except:
                pass

        print("\n" + "="*40)
        print(f"  SBL/Address:   {search_term}")
        print(f"  Address:       {address or 'unknown'}")
        print(f"  Sq Ft:         {rc_data['squareFootage']}")
        print(f"  Year Built:    {rc_data['yearBuilt']}")
        print(f"  Bedrooms:      {rc_data['bedrooms']}")
        print(f"  Bathrooms:     {rc_data['bathrooms']}")
        print(f"  Lot Size (sf): {rc_data['lotSize']}")
        print("="*40)

        if address:
            cache = load_cache()
            cache[address] = rc_data
            save_cache(cache)
            print(f"[*] Cached under: '{address}'")

        return rc_data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Orleans County Beacon Scraper")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--sbl", metavar="SBL", help='Search by SBL, e.g. "57.-1-80"')
    group.add_argument("--address", metavar="ADDRESS", help='Search by address, e.g. "366 West Park St"')
    args = parser.parse_args()

    if args.sbl:
        term, search_type = args.sbl, "sbl"
    else:
        term, search_type = args.address, "address"

    try:
        scrape_property(term, search_type)
    except Exception as e:
        print(f"[ERROR] {e}")
        sys.exit(1)
