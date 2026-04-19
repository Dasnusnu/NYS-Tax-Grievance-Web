#!/usr/bin/env python3
"""
Tax Assessment Inequality Report Generator (v2)
Produces an HTML report with NYS-compliant comparable filtering.
Uses SODA API + RentCast enrichment for building details.

Town of Ridgeway / Village of Medina — Orleans County, NY
"""

import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.parse
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Configuration (shared with tax_comps.py)
# ---------------------------------------------------------------------------
SODA_BASE_URL = "https://data.ny.gov/resource/7vem-aaz7.json"
RENTCAST_BASE_URL = "https://api.rentcast.io/v1/properties"
_SUBJECT_FILE = Path(__file__).parent / "subject.json"
SUBJECT: dict = json.loads(_SUBJECT_FILE.read_text()) if _SUBJECT_FILE.exists() else {}
MUNICIPALITY_CODE: str = SUBJECT.get("municipality_code", "343400")

COMP_TOLERANCES = {
    "sqft_pct": 0.40,
    "year_built_range": 30,
    "acreage_town": 3.0,
    "acreage_village": 1.0,
}

# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

def load_rentcast_key() -> str:
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith("RENTCAST_API_KEY="):
                return line.split("=", 1)[1].strip()
    key = os.environ.get("RENTCAST_API_KEY", "")
    if not key:
        print("[ERROR] No RentCast API key. Set in .env or RENTCAST_API_KEY env var.", file=sys.stderr)
        sys.exit(1)
    return key


def fetch_soda(params: dict) -> list[dict]:
    query = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    url = f"{SODA_BASE_URL}?{query}"
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        print(f"[ERROR] SODA API failed: {e}", file=sys.stderr)
        return []


def fetch_rentcast(address: str, city: str, state: str, zipcode: str, api_key: str) -> Optional[dict]:
    full_addr = f"{address}, {city}, {state} {zipcode}"
    params = urllib.parse.urlencode({"address": full_addr})
    url = f"{RENTCAST_BASE_URL}?{params}"
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/json")
    req.add_header("X-Api-Key", api_key)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            if isinstance(data, list) and data:
                return data[0]
            elif isinstance(data, dict) and data.get("id"):
                return data
    except urllib.error.HTTPError as e:
        if e.code != 404:
            print(f"  [WARN] RentCast error for {full_addr}: {e}", file=sys.stderr)
    except Exception as e:
        print(f"  [WARN] RentCast error for {full_addr}: {e}", file=sys.stderr)
    return None


def find_soda_comps(property_class: str, subject_assessed: float, roll_year: str, limit: int) -> list[dict]:
    low = int(subject_assessed * 0.3)
    high = int(subject_assessed * 2.0)
    params = {
        "$where": (
            f"(property_class='{property_class}' OR property_class='240') "
            f"AND municipality_code='{MUNICIPALITY_CODE}' "
            f"AND roll_year='{roll_year}' "
            f"AND assessment_total > '{low}' "
            f"AND assessment_total < '{high}'"
        ),
        "$order": "assessment_total ASC",
        "$limit": str(limit),
    }
    return fetch_soda(params)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def calc_ratio(assessed: float, market: float) -> float:
    return assessed / market if market else 0.0

def format_soda_address(rec: dict) -> str:
    parts = [rec.get("parcel_address_number", ""), rec.get("parcel_address_street", ""), rec.get("parcel_address_suff", "")]
    return " ".join(p for p in parts if p).strip()

def money(val: float) -> str:
    return f"${val:,.0f}"

def pct(val: float) -> str:
    return f"{val:.2%}"

def is_nys_comparable(comp_sqft, comp_year, comp_acres, subject):
    reasons = []
    s_sqft = subject["living_area_sqft"]
    s_year = subject["year_built"]
    s_acres = subject["acreage"]
    sqft_tol = COMP_TOLERANCES["sqft_pct"]
    yr_tol = COMP_TOLERANCES["year_built_range"]
    acre_tol = COMP_TOLERANCES["acreage_town"]

    if comp_sqft is not None and s_sqft is not None:
        if not (s_sqft * (1 - sqft_tol) <= comp_sqft <= s_sqft * (1 + sqft_tol)):
            reasons.append(f"sqft {comp_sqft:.0f} outside &plusmn;{sqft_tol:.0%} of {s_sqft}")
    if comp_year is not None and s_year is not None:
        if not (s_year - yr_tol <= comp_year <= s_year + yr_tol):
            reasons.append(f"year {comp_year} outside &plusmn;{yr_tol}yr of {s_year}")
    if comp_acres is not None and s_acres is not None:
        if abs(comp_acres - s_acres) > acre_tol:
            reasons.append(f"acres {comp_acres:.2f} outside &plusmn;{acre_tol} of {s_acres:.2f}")
    return (len(reasons) == 0, reasons)


# ---------------------------------------------------------------------------
# Data pipeline
# ---------------------------------------------------------------------------

CACHE_FILE = Path(__file__).parent / "rentcast_cache.json"


def load_cache() -> dict:
    if CACHE_FILE.exists():
        return json.loads(CACHE_FILE.read_text())
    return {}


def save_cache(cache: dict):
    CACHE_FILE.write_text(json.dumps(cache, indent=2))


def _apply_enrichment(comp: dict, rc: dict):
    """Apply a cache entry (RentCast or Beacon format) to a comp dict."""
    comp["enriched"] = True
    comp["sqft"] = rc.get("squareFootage")
    comp["year_built"] = rc.get("yearBuilt")
    comp["acres"] = rc.get("lotSize", 0) / 43560 if rc.get("lotSize") else None
    comp["bedrooms"] = rc.get("bedrooms")
    comp["bathrooms"] = rc.get("bathrooms")
    # Store Beacon 2026 proposed for display only; ratio uses SODA assessed/market
    if rc.get("assessedTotal"):
        comp["proposed_assessed"] = float(rc["assessedTotal"])
    comp["last_sale_date"] = rc.get("lastSaleDate")
    comp["last_sale_price"] = rc.get("lastSalePrice")
    passes, reasons = is_nys_comparable(comp["sqft"], comp["year_built"], comp["acres"], SUBJECT)
    comp["nys_qualified"] = passes
    comp["filter_reasons"] = reasons


def build_comp_data(soda_comps: list[dict], api_key: Optional[str], enrich_limit: int,
                    datasource: str = "beacon") -> list[dict]:
    """Enrich SODA comps with building data and apply NYS filtering. Uses local cache."""
    cache = load_cache()
    results = []
    api_calls = 0
    cache_hits = 0

    # Build comp skeletons and split into cached vs. needs-fetch
    needs_fetch = []
    for rec in soda_comps:
        sbl = rec.get("print_key_code", "")
        if sbl == SUBJECT["sbl"]:
            continue

        assessed = float(rec.get("assessment_total", 0))
        market = float(rec.get("full_market_value", 0))
        addr = format_soda_address(rec)

        comp = {
            "sbl": sbl,
            "address": addr,
            "prop_class": rec.get("property_class", ""),
            "prop_class_desc": rec.get("property_class_description", ""),
            "assessed": assessed,
            "market": float(market),
            "ratio": calc_ratio(assessed, market),
            "sqft": None, "year_built": None, "acres": None,
            "bedrooms": None, "bathrooms": None,
            "enriched": False, "nys_qualified": False, "filter_reasons": [],
        }

        if not addr:
            results.append(comp)
            continue

        cache_key = addr.lower().strip()
        if cache_key in cache:
            rc = cache[cache_key]
            cache_hits += 1
            if rc and isinstance(rc, dict) and "squareFootage" in rc:
                _apply_enrichment(comp, rc)
            results.append(comp)
        else:
            needs_fetch.append((comp, rec))

    # Fetch missing entries from the chosen datasource
    if needs_fetch and enrich_limit > 0:
        to_fetch = needs_fetch[:enrich_limit]
        remaining = needs_fetch[enrich_limit:]

        if datasource == "beacon":
            import beacon_lookup
            fetch_recs = [rec for _, rec in to_fetch]
            cache, api_calls = beacon_lookup.enrich_comps(fetch_recs, cache, len(to_fetch))
            save_cache(cache)
            # Apply freshly fetched cache entries
            for comp, rec in to_fetch:
                cache_key = format_soda_address(rec).lower().strip()
                rc = cache.get(cache_key)
                if rc and isinstance(rc, dict) and "squareFootage" in rc:
                    _apply_enrichment(comp, rc)
                results.append(comp)

        elif datasource == "rentcast" and api_key:
            for comp, rec in to_fetch:
                addr = comp["address"]
                cache_key = addr.lower().strip()
                print(f"  [{api_calls + 1}/{enrich_limit}] {addr}...", end="")
                rc = fetch_rentcast(addr, "Medina", "NY", "14103", api_key)
                api_calls += 1
                time.sleep(0.3)
                cache[cache_key] = rc
                if rc:
                    _apply_enrichment(comp, rc)
                    print(f" {'QUALIFIED' if comp['nys_qualified'] else 'filtered'}")
                else:
                    print(" no data")
                results.append(comp)
            save_cache(cache)

        # Comps beyond enrich_limit get no enrichment
        for comp, _ in remaining:
            results.append(comp)
    else:
        for comp, _ in needs_fetch:
            results.append(comp)

    source_label = datasource.capitalize()
    print(f"\n{source_label} API calls: {api_calls} | Cache hits: {cache_hits}")
    return results


# ---------------------------------------------------------------------------
# HTML generation
# ---------------------------------------------------------------------------

def generate_html(comps: list[dict], roll_year: str) -> str:
    s = SUBJECT
    s_ratio = calc_ratio(s["assessment_total"], s["full_market_value"])
    eq_rate = s["equalization_rate"]

    qualified = [c for c in comps if c["nys_qualified"]]
    all_enriched = [c for c in comps if c["enriched"]]
    not_enriched = [c for c in comps if not c["enriched"]]

    lower_count = sum(1 for c in qualified if c["ratio"] < s_ratio)
    avg_ratio = sum(c["ratio"] for c in qualified) / len(qualified) if qualified else 0
    lower_pct = (lower_count / len(qualified) * 100) if qualified else 0

    # Requested assessment = market value × median comp ratio (inequality basis)
    requested = s["full_market_value"] * avg_ratio

    # Recent arm's-length sales (2020+, price >= $5,000)
    def _sale_sort_key(c):
        d = c.get("last_sale_date") or ""
        if not d: return ""
        parts = d.split("/")
        return parts[2] + parts[0].zfill(2) + parts[1].zfill(2)

    recent_sales = sorted(
        [c for c in comps
         if c.get("last_sale_date") and c.get("last_sale_price", 0) >= 5000
         and int(c["last_sale_date"].split("/")[2]) >= 2020],
        key=_sale_sort_key, reverse=True
    )

    sales_rows = ""
    for i, c in enumerate(recent_sales, 1):
        prop = c.get("proposed_assessed")
        vs_sale = (prop / c["last_sale_price"] * 100) if prop and c["last_sale_price"] else None
        vs_cell = f"{vs_sale:.0f}%" if vs_sale else "—"
        vs_color = "color:#c00;font-weight:700" if vs_sale and vs_sale > 100 else "color:#276749;font-weight:700"
        sales_rows += f"""
        <tr>
            <td class="num">{i}</td>
            <td class="sbl">{c['sbl']}</td>
            <td>{c['address']}</td>
            <td class="center">{c['last_sale_date']}</td>
            <td class="money">{money(c['last_sale_price'])}</td>
            <td class="money">{money(prop) if prop else '—'}</td>
            <td class="center" style="{vs_color}">{vs_cell}</td>
        </tr>"""

    # Build qualified comps table
    qual_rows = ""
    for i, c in enumerate(qualified, 1):
        row_class = ' class="lower"' if c["ratio"] < s_ratio else ""
        flag = '<span class="flag">LOWER</span>' if c["ratio"] < s_ratio else ""
        sqft_s = f"{c['sqft']:,.0f}" if c["sqft"] else "N/A"
        yr_s = str(c["year_built"]) if c["year_built"] else "N/A"
        ac_s = f"{c['acres']:.2f}" if c["acres"] else "N/A"
        bed_s = str(c["bedrooms"]) if c["bedrooms"] else "N/A"
        bath_s = str(c["bathrooms"]) if c["bathrooms"] else "N/A"
        qual_rows += f"""
        <tr{row_class}>
            <td class="num">{i}</td>
            <td class="sbl">{c['sbl']}</td>
            <td>{c['address']}</td>
            <td class="center">{sqft_s}</td>
            <td class="center">{yr_s}</td>
            <td class="center">{ac_s}</td>
            <td class="center">{bed_s}/{bath_s}</td>
            <td class="money">{money(c['assessed'])}</td>
            <td class="money">{money(c.get('proposed_assessed')) if c.get('proposed_assessed') else '—'}</td>
            <td class="ratio" style="{'color:#c00;font-weight:700' if c.get('proposed_assessed') and c['assessed'] and (c['proposed_assessed']-c['assessed'])/c['assessed']*100 > 20 else ''}">{f"+{(c['proposed_assessed']-c['assessed'])/c['assessed']*100:.1f}%" if c.get('proposed_assessed') and c['assessed'] else '—'}</td>
            <td class="money">{money(c['market'])}</td>
            <td class="ratio">{pct(c['ratio'])}</td>
            <td class="center">{flag}</td>
        </tr>"""

    # Build filtered-out table
    filtered = [c for c in all_enriched if not c["nys_qualified"]]
    filtered_rows = ""
    for i, c in enumerate(filtered, 1):
        sqft_s = f"{c['sqft']:,.0f}" if c["sqft"] else "N/A"
        yr_s = str(c["year_built"]) if c["year_built"] else "N/A"
        ac_s = f"{c['acres']:.2f}" if c["acres"] else "N/A"
        reasons_s = "; ".join(c["filter_reasons"]) if c["filter_reasons"] else "N/A"
        filtered_rows += f"""
        <tr>
            <td class="num">{i}</td>
            <td class="sbl">{c['sbl']}</td>
            <td>{c['address']}</td>
            <td class="center">{sqft_s}</td>
            <td class="center">{yr_s}</td>
            <td class="center">{ac_s}</td>
            <td class="money">{money(c['assessed'])}</td>
            <td class="ratio">{pct(c['ratio'])}</td>
            <td class="reasons">{reasons_s}</td>
        </tr>"""

    now = datetime.now().strftime("%B %d, %Y at %I:%M %p")
    sqft_tol = COMP_TOLERANCES["sqft_pct"]
    yr_tol = COMP_TOLERANCES["year_built_range"]
    acre_tol = COMP_TOLERANCES["acreage_town"]

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Tax Assessment Inequality Report — {s['sbl']}</title>
<style>
    :root {{
        --blue: #1a365d;
        --blue-light: #2c5282;
        --blue-bg: #ebf4ff;
        --red: #c53030;
        --red-bg: #fff5f5;
        --green: #276749;
        --green-bg: #f0fff4;
        --orange: #c05621;
        --orange-bg: #fffaf0;
        --gray-50: #f7fafc;
        --gray-100: #edf2f7;
        --gray-200: #e2e8f0;
        --gray-400: #000000;
        --gray-600: #000000;
        --gray-800: #000000;
    }}
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        color: var(--gray-800);
        background: var(--gray-50);
        line-height: 1.5;
    }}
    .container {{ max-width: 1200px; margin: 0 auto; padding: 20px; }}

    /* Header */
    .header {{
        background: linear-gradient(135deg, var(--blue) 0%, var(--blue-light) 100%);
        color: white;
        padding: 30px 40px;
        border-radius: 12px;
        margin-bottom: 24px;
    }}
    .header h1 {{ font-size: 24px; font-weight: 700; margin-bottom: 4px; }}
    .header .subtitle {{ font-size: 14px; opacity: 0.85; }}
    .header .meta {{ margin-top: 12px; font-size: 12px; opacity: 0.7; }}

    /* Cards grid */
    .cards {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 24px; }}
    .card {{
        background: white;
        border-radius: 10px;
        padding: 24px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.08);
        border: 1px solid var(--gray-200);
    }}
    .card h2 {{
        font-size: 13px;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--gray-600);
        margin-bottom: 14px;
        padding-bottom: 8px;
        border-bottom: 2px solid var(--gray-100);
    }}
    .card .row {{ display: flex; justify-content: space-between; padding: 5px 0; font-size: 13px; }}
    .card .row .label {{ color: var(--gray-600); }}
    .card .row .value {{ font-weight: 600; }}
    .card .row.highlight {{
        background: var(--blue-bg);
        margin: 3px -10px;
        padding: 6px 10px;
        border-radius: 6px;
    }}

    /* Stats */
    .stats {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; margin-bottom: 24px; }}
    .stat {{
        background: white;
        border-radius: 10px;
        padding: 18px;
        text-align: center;
        box-shadow: 0 1px 3px rgba(0,0,0,0.08);
        border: 1px solid var(--gray-200);
    }}
    .stat .number {{ font-size: 26px; font-weight: 700; margin-bottom: 2px; }}
    .stat .desc {{ font-size: 11px; color: var(--gray-600); text-transform: uppercase; letter-spacing: 0.03em; }}
    .stat.alert .number {{ color: var(--red); }}
    .stat.good .number {{ color: var(--green); }}
    .stat.info .number {{ color: var(--blue); }}
    .stat.warn .number {{ color: var(--orange); }}

    /* Filter criteria box */
    .criteria {{
        background: var(--orange-bg);
        border: 1px solid var(--orange);
        border-radius: 10px;
        padding: 18px 24px;
        margin-bottom: 24px;
        font-size: 13px;
    }}
    .criteria h3 {{ color: var(--orange); font-size: 13px; margin-bottom: 8px; text-transform: uppercase; letter-spacing: 0.04em; }}
    .criteria .pills {{ display: flex; gap: 12px; flex-wrap: wrap; }}
    .criteria .pill {{
        background: white;
        border: 1px solid var(--orange);
        border-radius: 20px;
        padding: 4px 14px;
        font-size: 12px;
        font-weight: 600;
    }}

    /* Tables */
    .table-card {{
        background: white;
        border-radius: 10px;
        padding: 24px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.08);
        border: 1px solid var(--gray-200);
        margin-bottom: 24px;
        overflow-x: auto;
    }}
    .table-card h2 {{
        font-size: 13px;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--gray-600);
        margin-bottom: 14px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
    thead th {{
        background: var(--gray-100);
        padding: 8px 10px;
        text-align: left;
        font-weight: 600;
        font-size: 10px;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--gray-600);
        border-bottom: 2px solid var(--gray-200);
    }}
    thead th.money, thead th.ratio {{ text-align: right; }}
    thead th.center {{ text-align: center; }}
    tbody td {{ padding: 8px 10px; border-bottom: 1px solid var(--gray-100); }}
    tbody tr:hover {{ background: var(--gray-50); }}
    tbody tr.lower {{ background: var(--red-bg); }}
    tbody tr.lower:hover {{ background: #fee; }}
    td.num {{ color: var(--gray-600); width: 32px; }}
    td.sbl {{ font-family: 'SF Mono', Monaco, 'Cascadia Code', monospace; font-size: 11px; white-space: nowrap; }}
    td.money {{ text-align: right; font-family: 'SF Mono', Monaco, monospace; font-size: 11px; }}
    td.ratio {{ text-align: right; font-weight: 600; }}
    td.center {{ text-align: center; }}
    td.reasons {{ font-size: 11px; color: var(--gray-600); max-width: 300px; }}
    .flag {{
        background: var(--red);
        color: white;
        font-size: 9px;
        font-weight: 700;
        padding: 2px 8px;
        border-radius: 10px;
        letter-spacing: 0.05em;
    }}
    .flag-qual {{
        background: var(--green);
        color: white;
        font-size: 9px;
        font-weight: 700;
        padding: 2px 8px;
        border-radius: 10px;
    }}

    /* Legal note */
    .legal {{
        background: var(--blue-bg);
        border: 1px solid var(--blue-light);
        border-radius: 8px;
        padding: 16px 20px;
        font-size: 12px;
        color: var(--blue);
        margin-bottom: 24px;
    }}

    /* Footer */
    .footer {{
        text-align: center;
        font-size: 11px;
        color: var(--gray-600);
        padding: 20px;
        border-top: 1px solid var(--gray-200);
        margin-top: 20px;
    }}

    /* Print */
    @media print {{
        body {{ background: white; color: #000 !important; }}
        .container {{ padding: 10px; max-width: 100%; }}
        .header {{ border-radius: 0; padding: 20px; background: #1a365d !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
        .card, .stat, .table-card {{ box-shadow: none; break-inside: avoid; border: 1px solid #999 !important; }}
        .card .row .label, td.num, td.reasons, .stat .desc, .footer {{
            color: #000 !important;
        }}
        tbody td, thead th {{ color: #000 !important; }}
        tbody tr.lower {{ background: #ffe0e0 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
        thead th {{ background: #ccc !important; color: #000 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
        .pill {{ background: #ddd !important; color: #000 !important; border: 1px solid #999 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
        .flag {{ background: #c00 !important; color: white !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
        .criteria {{ break-inside: avoid; }}
        a {{ color: #000 !important; text-decoration: none; }}
    }}
</style>
</head>
<body>
<div class="container">

    <!-- Header -->
    <div class="header">
        <h1>Inequality of Assessment Report</h1>
        <div class="subtitle">Town of Ridgeway &mdash; Orleans County, New York &bull; Form RP-524 Supporting Documentation</div>
        <div class="meta">
            Generated {now} &bull; Roll Year {roll_year} &bull;
            Data: NYS Open Data (SODA) + RentCast Property API
        </div>
    </div>

    <!-- Subject Property + Grievance Calc -->
    <div class="cards">
        <div class="card">
            <h2>Subject Property</h2>
            <div class="row">
                <span class="label">Print Key (SBL)</span>
                <span class="value">{s['sbl']}</span>
            </div>
            <div class="row">
                <span class="label">Address</span>
                <span class="value">{s['address']}, {s['city']}, {s['state']} {s['zip']}</span>
            </div>
            <div class="row">
                <span class="label">SWIS Code</span>
                <span class="value">{s['swis']}</span>
            </div>
            <div class="row">
                <span class="label">Property Class</span>
                <span class="value">{s['property_class']} &mdash; {s['property_class_desc']}</span>
            </div>
            <div class="row">
                <span class="label">Neighborhood</span>
                <span class="value">{s['neighborhood']}</span>
            </div>
            <div class="row">
                <span class="label">Living Area</span>
                <span class="value">{f"{s['living_area_sqft']:,} sq ft" if s['living_area_sqft'] is not None else "—"}</span>
            </div>
            <div class="row">
                <span class="label">Year Built</span>
                <span class="value">{s['year_built']}</span>
            </div>
            <div class="row">
                <span class="label">Acreage</span>
                <span class="value">{f"{s['acreage']} acres" if s['acreage'] is not None else "—"}</span>
            </div>
            <div class="row">
                <span class="label">Bed / Bath / Stories</span>
                <span class="value">{s['bedrooms']} bed / {s['full_baths']} bath / {s['stories']} story</span>
            </div>
            <div class="row">
                <span class="label">Condition / Style</span>
                <span class="value">{s['condition']} / {s['style']}</span>
            </div>
            <div class="row">
                <span class="label">Land Assessment</span>
                <span class="value">{money(s['assessment_land'])}</span>
            </div>
            <div class="row highlight">
                <span class="label">Total Assessment</span>
                <span class="value">{money(s['assessment_total'])}</span>
            </div>
            <div class="row">
                <span class="label">Full Market Value (Town)</span>
                <span class="value">{money(s['full_market_value'])}</span>
            </div>
            <div class="row highlight">
                <span class="label">Assessment Ratio</span>
                <span class="value">{pct(s_ratio)}</span>
            </div>
        </div>

        <div class="card">
            <h2>Grievance Calculation (RP-524)</h2>
            <div class="row">
                <span class="label">Full Market Value (Town)</span>
                <span class="value">{money(s['full_market_value'])}</span>
            </div>
            <div class="row">
                <span class="label">NYS Equalization Rate</span>
                <span class="value">{pct(eq_rate)}</span>
            </div>
            <div class="row">
                <span class="label">Subject Assessment Ratio</span>
                <span class="value">{pct(s_ratio)}</span>
            </div>
            <div class="row">
                <span class="label">Avg Qualified Comp Ratio</span>
                <span class="value">{pct(avg_ratio) if qualified else 'N/A'}</span>
            </div>
            <div class="row highlight">
                <span class="label">Current Assessment</span>
                <span class="value">{money(s['assessment_total'])}</span>
            </div>
            <div class="row highlight">
                <span class="label">Requested Assessment</span>
                <span class="value" style="color: var(--green); font-size: 16px;">{money(requested)}</span>
            </div>
            <div class="row">
                <span class="label">Difference</span>
                <span class="value" style="color: {'var(--green)' if s['assessment_total'] > requested else 'var(--red)'};">
                    {money(abs(s['assessment_total'] - requested))}
                    {'reduction' if s['assessment_total'] > requested else 'increase (no benefit)'}
                </span>
            </div>

            <div style="margin-top: 16px; padding: 12px; background: var(--blue-bg); border-radius: 6px; font-size: 11px; color: var(--blue);">
                <strong>Legal Basis:</strong> RPTL &sect;706 &mdash; The assessment is unequal because comparable
                properties of the same class are assessed at a lower percentage of market value.
            </div>

            <div style="margin-top: 12px; padding: 12px; background: var(--orange-bg); border-radius: 6px; font-size: 11px; color: var(--orange);">
                <strong>Note:</strong> This report uses the {roll_year} assessment roll. The 2026 Tentative Roll
                (published May 1, 2026) may show different values. Re-run this tool after May 1 for the most
                current data to support your grievance filing.
            </div>
        </div>
    </div>

    <!-- Stats -->
    <div class="stats">
        <div class="stat info">
            <div class="number">{len(comps)}</div>
            <div class="desc">Total Scanned</div>
        </div>
        <div class="stat warn">
            <div class="number">{len(all_enriched)}</div>
            <div class="desc">RentCast Enriched</div>
        </div>
        <div class="stat good">
            <div class="number">{len(qualified)}</div>
            <div class="desc">NYS Qualified</div>
        </div>
        <div class="stat alert">
            <div class="number">{lower_count}</div>
            <div class="desc">Lower Ratio</div>
        </div>
        <div class="stat info">
            <div class="number">{pct(avg_ratio) if qualified else 'N/A'}</div>
            <div class="desc">Avg Comp Ratio</div>
        </div>
    </div>

    <!-- Filter Criteria -->
    <div class="criteria">
        <h3>Comparable Selection Criteria (Loosened for Rural Market)</h3>
        <div class="pills">
            <span class="pill">Class: {s['property_class']} + 240</span>
            {f'<span class="pill">Sq Ft: &plusmn;{sqft_tol:.0%} ({int(s["living_area_sqft"]*(1-sqft_tol)):,} &ndash; {int(s["living_area_sqft"]*(1+sqft_tol)):,})</span>' if s['living_area_sqft'] is not None else '<span class="pill">Sq Ft: any (unknown)</span>'}
            {f'<span class="pill">Year: &plusmn;{yr_tol}yr ({s["year_built"]-yr_tol} &ndash; {s["year_built"]+yr_tol})</span>' if s['year_built'] is not None else '<span class="pill">Year: any (unknown)</span>'}
            {f'<span class="pill">Acres: &plusmn;{acre_tol} ({max(0,s["acreage"]-acre_tol):.2f} &ndash; {s["acreage"]+acre_tol:.2f})</span>' if s['acreage'] is not None else '<span class="pill">Acres: any (unknown)</span>'}
            <span class="pill">Value Range: {money(s['assessment_total']*0.3)} &ndash; {money(s['assessment_total']*2.0)}</span>
        </div>
    </div>

    <!-- Qualified Comps Table -->
    <div class="table-card">
        <h2>NYS-Qualified Comparable Properties <span class="flag-qual">{len(qualified)} found</span></h2>
        <table>
            <thead>
                <tr>
                    <th>#</th>
                    <th>SBL</th>
                    <th>Address</th>
                    <th class="center">Sq Ft</th>
                    <th class="center">Year</th>
                    <th class="center">Acres</th>
                    <th class="center">Bed/Bath</th>
                    <th class="money">2025 Assessed</th>
                    <th class="money">2026 Proposed</th>
                    <th class="ratio">% Change</th>
                    <th class="money">Market</th>
                    <th class="ratio">Ratio</th>
                    <th class="center">vs Subject</th>
                </tr>
            </thead>
            <tbody>
                {qual_rows if qual_rows else '<tr><td colspan="11" style="text-align:center; color: var(--gray-400); padding: 20px;">No qualified comparables found with available data</td></tr>'}
            </tbody>
        </table>
    </div>

    <!-- Filtered Out Table -->
    <div class="table-card" style="opacity: 0.85;">
        <h2>Enriched But Filtered Out ({len(filtered)} properties)</h2>
        <table>
            <thead>
                <tr>
                    <th>#</th>
                    <th>SBL</th>
                    <th>Address</th>
                    <th class="center">Sq Ft</th>
                    <th class="center">Year</th>
                    <th class="center">Acres</th>
                    <th class="money">Assessed</th>
                    <th class="ratio">Ratio</th>
                    <th>Reason Excluded</th>
                </tr>
            </thead>
            <tbody>
                {filtered_rows if filtered_rows else '<tr><td colspan="9" style="text-align:center; color: var(--gray-400); padding: 20px;">None</td></tr>'}
            </tbody>
        </table>
    </div>

    <!-- Recent Sales -->
    <div class="table-card" style="margin-top:24px;">
        <h2 style="font-size:16px;font-weight:700;margin-bottom:4px;">Recent Arm's-Length Sales (2020–Present)</h2>
        <p style="font-size:12px;color:#000;margin-bottom:12px;">{len(recent_sales)} comparable properties with verified market sales &ge;$5,000 &mdash; excludes estate transfers and $0/$1 conveyances. <strong>Proposed % of Sale</strong> over 100% indicates the 2026 proposed assessment exceeds the actual sale price.</p>
        <table>
            <thead>
                <tr>
                    <th>#</th>
                    <th>SBL</th>
                    <th>Address</th>
                    <th class="center">Sale Date</th>
                    <th class="money">Sale Price</th>
                    <th class="money">2026 Proposed</th>
                    <th class="center">Proposed % of Sale</th>
                </tr>
            </thead>
            <tbody>
                {sales_rows if sales_rows else '<tr><td colspan="7" style="text-align:center;padding:20px;">No recent sales found</td></tr>'}
            </tbody>
        </table>
    </div>

    <!-- Legal note -->
    <div class="legal">
        <strong>Disclaimer:</strong> This report is generated from publicly available data and is intended as
        supporting documentation for a Form RP-524 grievance filing. Building characteristics are sourced from
        RentCast and may not match the official assessor's property record card. Verify all data against
        Orleans County Image Mate Online (orleans.sdgnys.com) before submitting. Assessment ratios are
        calculated as Total Assessed Value / Full Market Value from the NYS assessment roll.
    </div>

    <!-- Footer -->
    <div class="footer">
        NYS Open Data: Property Assessment Data from Local Assessment Rolls (7vem-aaz7) &bull;
        Building data: RentCast Property API &bull;
        Subject details: Orleans County Image Mate Online<br>
        Report generated for Form RP-524 (Complaint on Real Property Assessment) &bull;
        Town of Ridgeway, Orleans County, NY
    </div>

</div>
</body>
</html>"""

    return html


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Generate HTML inequality-of-assessment report")
    parser.add_argument("--year", default="2025", help="Roll year (default: 2025)")
    parser.add_argument("--limit", type=int, default=150, help="Max SODA records (default: 150)")
    parser.add_argument("--enrich-limit", type=int, default=40, help="Max enrichment lookups (default: 40)")
    parser.add_argument("--output", "-o", default=None, help="Output filename")
    parser.add_argument("--open", action="store_true", help="Open in browser")
    parser.add_argument("--datasource", choices=["beacon", "rentcast", "cache"],
                        default="beacon",
                        help="Enrichment source: beacon (default), rentcast, or cache-only")
    args = parser.parse_args()

    print(f"Fetching class {SUBJECT['property_class']}+240 comps from NYS roll ({args.year})...")
    soda_comps = find_soda_comps(SUBJECT["property_class"], SUBJECT["assessment_total"], args.year, args.limit)
    print(f"Found {len(soda_comps)} in SODA.\n")

    api_key = None
    enrich_limit = args.enrich_limit
    if args.datasource == "rentcast":
        api_key = load_rentcast_key()
    elif args.datasource == "cache":
        enrich_limit = 0

    comps = build_comp_data(soda_comps, api_key, enrich_limit, datasource=args.datasource)

    html = generate_html(comps, args.year)

    outfile = args.output or f"report_{SUBJECT['sbl'].replace('.','_').replace('-','_')}.html"
    with open(outfile, "w") as f:
        f.write(html)
    print(f"\nReport saved to: {outfile}")

    qualified = [c for c in comps if c["nys_qualified"]]
    s_ratio = calc_ratio(SUBJECT["assessment_total"], SUBJECT["full_market_value"])
    lower = sum(1 for c in qualified if c["ratio"] < s_ratio)
    print(f"Qualified comps: {len(qualified)} | Lower ratio: {lower}")

    if args.open:
        webbrowser.open(f"file://{os.path.abspath(outfile)}")


if __name__ == "__main__":
    main()
