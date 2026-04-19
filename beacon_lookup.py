#!/usr/bin/env python3
"""
Beacon property lookup module for Orleans County, NY.
Uses SeleniumBase (UC mode) to scrape building characteristics from
Schneider Geospatial Beacon — the authoritative county assessment portal.

Designed to be used as a drop-in replacement for RentCast enrichment.
Uses a single browser session for batch lookups to minimize overhead.

Output format matches the RentCast cache schema:
    {squareFootage, yearBuilt, lotSize, bedrooms, bathrooms}
"""

import time
import json
import re
from pathlib import Path
from typing import Optional

BASE_URL = "https://beacon.schneidercorp.com/Application.aspx?AppID=1322&LayerID=45137&PageTypeID=2&PageID=17527"
SBL_INPUT_ID  = "ctlBodyPane_ctl02_ctl01_srch1_txtInput"
SBL_BUTTON_ID = "ctlBodyPane_ctl02_ctl01_srch1_btnSearch"
ADDR_INPUT_ID  = "ctlBodyPane_ctl01_ctl01_txtAddress"
ADDR_BUTTON_ID = "ctlBodyPane_ctl01_ctl01_btnSearch"


def _clean_int(val):
    if not val: return None
    try:
        return int(str(val).replace(',', '').split('.')[0])
    except:
        return None


def _clean_float(val):
    if not val: return None
    try:
        return float(str(val).replace(',', ''))
    except:
        return None


def _get_first(d, *keys):
    for k in keys:
        if d.get(k): return d[k]
    return None


def _extract_latest_sale(raw: dict) -> dict:
    """Find the most recent sale from the Beacon history table (keys are MM/DD/YYYY dates)."""
    date_pattern = re.compile(r'^\d{1,2}/\d{1,2}/\d{4}$')
    sales = []
    for key, val in raw.items():
        if date_pattern.match(key) and val.startswith("$"):
            try:
                m, d, y = key.split("/")
                sales.append((int(y), int(m), int(d), key, val))
            except:
                pass
    if not sales:
        return {"lastSaleDate": None, "lastSalePrice": None}
    sales.sort(reverse=True)
    _, _, _, date_str, price_str = sales[0]
    price = _clean_int(price_str.replace("$", "").replace(",", ""))
    return {"lastSaleDate": date_str, "lastSalePrice": price}


def _extract_data(sb) -> Optional[dict]:
    """Extract building characteristics from the current detail page."""
    raw = sb.execute_script("""
        var data = {};
        document.querySelectorAll('tr').forEach(function(row) {
            var cells = row.querySelectorAll('td, th');
            if (cells.length >= 2) {
                var label = cells[0].innerText.trim().replace(/:$/, '');
                var value = cells[1].innerText.trim();
                if (label && value && label.length < 60) data[label] = value;
            }
        });
        return data;
    """)
    if not raw:
        return None

    result = {
        "squareFootage": _clean_int(_get_first(raw,
            "Living Area", "Total Living Area", "Finished Sq Ft")),
        "yearBuilt": _clean_int(_get_first(raw,
            "Year Built", "Yr Built")),
        "lotSize": None,
        "bedrooms": _clean_int(_get_first(raw,
            "Number of Bedrooms", "Bedrooms")),
        "bathrooms": _clean_int(_get_first(raw,
            "Number of Full Baths", "Full Baths")),
        "acreage": _clean_float((_get_first(raw,
            "Total Acreage/Size", "Acreage", "Lot Size") or "").split()[0] or None),
        "condition": _get_first(raw, "Overall Condition"),
        "style": _get_first(raw, "Building Style"),
        "stories": _clean_float(_get_first(raw, "Number of Stories")),
        # Taxable values table — prefer County, fall back to Municipality
        "assessedTotal": _clean_int((_get_first(raw,
            "County Taxable", "Municipality Taxable") or "").replace("$", "").replace(",", "") or None),
        "assessedLand": _clean_int((_get_first(raw,
            "County Land", "Municipality Land") or "").replace("$", "").replace(",", "") or None),
        # Most recent sale from history table (keys are dates like "1/29/2015")
        **_extract_latest_sale(raw),
    }

    acreage_raw = _get_first(raw, "Total Acreage/Size", "Acreage", "Lot Size")
    if acreage_raw:
        try:
            if " x " in acreage_raw.lower():
                parts = acreage_raw.lower().split(" x ")
                w = _clean_float(parts[0])
                d = _clean_float(parts[1].split()[0])
                if w and d:
                    result["lotSize"] = int(w * d)
            else:
                acres = _clean_float(acreage_raw.split()[0])
                if acres:
                    result["lotSize"] = int(acres * 43560)
        except:
            pass

    return result


def _search_and_navigate(sb, search_term: str, search_type: str = "sbl") -> bool:
    """
    Fill the search form and navigate to the property detail page.
    Assumes the browser is already on the search page.
    Returns True if successfully on a detail page (PageTypeID=4).
    """
    if search_type == "sbl":
        input_id, button_id = SBL_INPUT_ID, SBL_BUTTON_ID
    else:
        input_id, button_id = ADDR_INPUT_ID, ADDR_BUTTON_ID

    try:
        sb.wait_for_element_visible(f"#{input_id}", timeout=10)
    except:
        return False

    sb.execute_script(f"""
        var el = document.getElementById('{input_id}');
        el.value = '{search_term}';
        el.dispatchEvent(new Event('input', {{bubbles: true}}));
        el.dispatchEvent(new Event('change', {{bubbles: true}}));
    """)
    time.sleep(0.5)
    sb.execute_script(f"document.getElementById('{button_id}').click();")
    time.sleep(4)

    url = sb.get_current_url()

    # If on results page, click exact match
    if "PageTypeID=3" in url:
        exact_selector = f'a.normal-font-label[title$="{search_term}"]'
        if not sb.is_element_visible(exact_selector):
            return False
        sb.click(exact_selector)
        time.sleep(4)
        url = sb.get_current_url()

    return "PageTypeID=4" in url


def lookup_single(sbl: str) -> Optional[dict]:
    """
    Look up a single property by SBL. Opens and closes its own browser session.
    For batch lookups, use enrich_comps() instead.
    """
    try:
        from seleniumbase import SB
    except ImportError:
        print("[beacon] seleniumbase not installed — run: pip install seleniumbase")
        return None

    with SB(uc=True, headless=True) as sb:
        sb.uc_open_with_reconnect(BASE_URL, reconnect_time=5)
        time.sleep(3)
        sb.click_if_visible('#ctlBodyPane_ctl00_ctl01_btnAccept')
        time.sleep(1)

        if not _search_and_navigate(sb, sbl, "sbl"):
            return None
        return _extract_data(sb)


def enrich_comps(soda_comps: list, cache: dict, enrich_limit: int) -> tuple[dict, int]:
    """
    Batch-enrich a list of SODA comp records using a single Beacon browser session.
    Searches by SBL (more reliable than address for Beacon).
    Skips properties already in cache.

    Returns (updated_cache, call_count).
    """
    try:
        from seleniumbase import SB
    except ImportError:
        print("[beacon] seleniumbase not installed in this environment.")
        return cache, 0

    # Collect SBLs that need enrichment
    to_fetch = []
    for rec in soda_comps:
        sbl = rec.get("print_key_code", "")
        addr = _format_address(rec).lower().strip()
        if addr and addr not in cache:
            to_fetch.append((sbl, addr))
        if len(to_fetch) >= enrich_limit:
            break

    if not to_fetch:
        return cache, 0

    print(f"[beacon] Opening browser session for {len(to_fetch)} lookups...")
    call_count = 0

    with SB(uc=True, headless=True) as sb:
        sb.uc_open_with_reconnect(BASE_URL, reconnect_time=5)
        time.sleep(3)
        sb.click_if_visible('#ctlBodyPane_ctl00_ctl01_btnAccept')
        time.sleep(1)

        for i, (sbl, addr_key) in enumerate(to_fetch, 1):
            print(f"  [{i}/{len(to_fetch)}] {sbl} ({addr_key})...", end="", flush=True)

            # Return to search page between lookups
            if i > 1:
                sb.open(BASE_URL)
                time.sleep(2)

            success = _search_and_navigate(sb, sbl, "sbl")
            call_count += 1

            if success:
                data = _extract_data(sb)
                if data and any(v is not None for v in data.values()):
                    cache[addr_key] = data
                    sqft = data.get("squareFootage", "?")
                    yr = data.get("yearBuilt", "?")
                    print(f" {sqft} sqft, {yr}")
                else:
                    cache[addr_key] = None
                    print(" no building data")
            else:
                cache[addr_key] = None
                print(" not found")

    print(f"[beacon] Done. {call_count} lookups completed.")
    return cache, call_count


def _format_address(rec: dict) -> str:
    """Mirror of format_soda_address from main project."""
    parts = [
        rec.get("parcel_address_number", ""),
        rec.get("parcel_address_street", ""),
        rec.get("parcel_address_suff", ""),
    ]
    return " ".join(p for p in parts if p).strip()
