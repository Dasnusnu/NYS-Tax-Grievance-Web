#!/usr/bin/env python3
"""
Tax Assessment Inequality Finder (v2)
Town of Ridgeway / Village of Medina — Orleans County, NY

Queries NYS Open Data (SODA API) for assessment data, then enriches
comparables with building details from RentCast API. Applies NYS
comparable filtering rules (sq ft, year built, acreage).

Output formatted for RP-524 grievance support.
"""

import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.parse
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SODA_BASE_URL = "https://data.ny.gov/resource/7vem-aaz7.json"
RENTCAST_BASE_URL = "https://api.rentcast.io/v1/properties"
_SUBJECT_FILE = Path(__file__).parent / "subject.json"
if not _SUBJECT_FILE.exists():
    print(f"[ERROR] subject.json not found. Run: python3 setup_subject.py --sbl <SBL>", file=sys.stderr)
    sys.exit(1)
SUBJECT = json.loads(_SUBJECT_FILE.read_text())
MUNICIPALITY_CODE = SUBJECT.get("municipality_code", "343400")

# Comparable Filtering Tolerances (loosened for rural town with limited stock)
COMP_TOLERANCES = {
    "sqft_pct": 0.40,          # ±40% of living area
    "year_built_range": 30,     # ±30 years
    "acreage_town": 3.0,       # ±3 acres for town lots
    "acreage_village": 1.0,    # ±1 acre for village lots
}


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

def load_rentcast_key() -> str:
    """Load RentCast API key from .env file."""
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith("RENTCAST_API_KEY="):
                return line.split("=", 1)[1].strip()
    key = os.environ.get("RENTCAST_API_KEY", "")
    if not key:
        print("[ERROR] No RentCast API key found. Set it in .env or RENTCAST_API_KEY env var.", file=sys.stderr)
        sys.exit(1)
    return key


def fetch_soda(params: dict) -> list[dict]:
    """Query the NYS SODA API."""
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
    """Look up a property on RentCast by address."""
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
        if e.code == 404:
            return None
        print(f"  [WARN] RentCast error for {full_addr}: {e}", file=sys.stderr)
    except Exception as e:
        print(f"  [WARN] RentCast error for {full_addr}: {e}", file=sys.stderr)
    return None


def get_soda_property(sbl: str, roll_year: str = "2025") -> Optional[dict]:
    """Look up a single parcel on SODA by SBL."""
    params = {
        "$where": (
            f"print_key_code='{sbl}' "
            f"AND municipality_code='{MUNICIPALITY_CODE}' "
            f"AND roll_year='{roll_year}'"
        ),
        "$limit": "1",
    }
    results = fetch_soda(params)
    return results[0] if results else None


def find_soda_comps(
    property_class: str,
    subject_assessed: float,
    roll_year: str = "2025",
    limit: int = 200,
) -> list[dict]:
    """
    Find properties of the same class in Ridgeway.
    Pulls properties across the full value range, prioritizing those
    within ±50% of the subject's assessed value for better comp matching.
    """
    # Get properties across a wide value range, include class 210 and 240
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
# Comparable filtering (NYS rules)
# ---------------------------------------------------------------------------

def format_soda_address(rec: dict) -> str:
    parts = [
        rec.get("parcel_address_number", ""),
        rec.get("parcel_address_street", ""),
        rec.get("parcel_address_suff", ""),
    ]
    return " ".join(p for p in parts if p).strip()


def is_nys_comparable(
    comp_sqft: Optional[float],
    comp_year: Optional[int],
    comp_acres: Optional[float],
    subject: dict,
    is_village: bool = False,
) -> tuple[bool, list[str]]:
    """
    Check if a comp meets NYS comparable criteria.
    Returns (passes, list_of_reasons_failed).
    """
    reasons = []
    s_sqft = subject["living_area_sqft"]
    s_year = subject["year_built"]
    s_acres = subject["acreage"]

    # Square footage
    sqft_tol = COMP_TOLERANCES["sqft_pct"]
    if comp_sqft is not None:
        low = s_sqft * (1 - sqft_tol)
        high = s_sqft * (1 + sqft_tol)
        if not (low <= comp_sqft <= high):
            reasons.append(f"sqft {comp_sqft:.0f} outside ±{sqft_tol:.0%} of {s_sqft}")

    # Year built
    yr_tol = COMP_TOLERANCES["year_built_range"]
    if comp_year is not None:
        low = s_year - yr_tol
        high = s_year + yr_tol
        if not (low <= comp_year <= high):
            reasons.append(f"year {comp_year} outside ±{yr_tol}yr of {s_year}")

    # Acreage
    if comp_acres is not None:
        tol = COMP_TOLERANCES["acreage_village"] if is_village else COMP_TOLERANCES["acreage_town"]
        if abs(comp_acres - s_acres) > tol:
            reasons.append(f"acres {comp_acres:.2f} outside ±{tol} of {s_acres:.2f}")

    return (len(reasons) == 0, reasons)



# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------

def calc_ratio(assessed: float, market: float) -> float:
    return assessed / market if market else 0.0


def display_subject(subject: dict):
    ratio = calc_ratio(subject["assessment_total"], subject["full_market_value"])
    print("=" * 78)
    print("SUBJECT PROPERTY")
    print("=" * 78)
    print(f"  SBL:              {subject['sbl']}")
    print(f"  Address:          {subject['address']}, {subject['city']}, {subject['state']} {subject['zip']}")
    print(f"  Class:            {subject['property_class']} — {subject['property_class_desc']}")
    print(f"  Living Area:      {subject['living_area_sqft']:,} sq ft")
    print(f"  Year Built:       {subject['year_built']}")
    print(f"  Acreage:          {subject['acreage']} acres")
    print(f"  Bedrooms/Baths:   {subject['bedrooms']} bed / {subject['full_baths']} bath")
    print(f"  Condition:        {subject['condition']} | Style: {subject['style']}")
    print(f"  Assessment:       ${subject['assessment_total']:,}")
    print(f"  Full Market Value:${subject['full_market_value']:,}")
    print(f"  Assessment Ratio: {ratio:.2%}")
    print(f"  Equalization Rate:{subject['equalization_rate']:.0%}")
    print(f"  Neighborhood:     {subject['neighborhood']}")
    print("=" * 78)
    return ratio


def display_results(comps: list[dict], subject_ratio: float):
    """Display filtered comparable results."""
    qualified = [c for c in comps if c.get("nys_qualified")]
    unqualified = [c for c in comps if not c.get("nys_qualified") and c.get("enriched")]
    no_data = [c for c in comps if not c.get("enriched")]

    print(f"\n{'NYS-QUALIFIED COMPARABLES (meets all filtering criteria)':^78}")
    print("-" * 78)
    header = (
        f"{'#':<3} {'SBL':<16} {'Address':<20} {'Sq Ft':>6} {'Year':>5} "
        f"{'Acres':>5} {'Assessed':>10} {'Market':>10} {'Ratio':>7}"
    )
    print(header)
    print("-" * 78)

    lower_count = 0
    for i, c in enumerate(qualified, 1):
        ratio = c["ratio"]
        flag = " <<" if ratio < subject_ratio else ""
        if ratio < subject_ratio:
            lower_count += 1
        sqft_s = f"{c.get('sqft', 0):>6,.0f}" if c.get("sqft") else "   N/A"
        yr_s = f"{c.get('year_built', 0):>5}" if c.get("year_built") else "  N/A"
        ac_s = f"{c.get('acres', 0):>5.2f}" if c.get("acres") else "  N/A"
        print(
            f"{i:<3} {c['sbl']:<16} {c['address'][:20]:<20} {sqft_s} {yr_s} "
            f"{ac_s} ${c['assessed']:>9,.0f} ${c['market']:>9,.0f} {ratio:>6.2%}{flag}"
        )

    print("-" * 78)
    print(f"\nQualified comps: {len(qualified)} | Lower ratio than subject: {lower_count}")
    print(f"Enriched but filtered out: {len(unqualified)} | No building data: {len(no_data)}")
    return lower_count, len(qualified)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="NYS-compliant inequality-of-assessment finder for Ridgeway/Medina, NY"
    )
    parser.add_argument("--year", default="2025", help="Roll year (default: 2025)")
    parser.add_argument("--limit", type=int, default=200, help="Max SODA records to scan (default: 200)")
    parser.add_argument("--enrich-limit", type=int, default=30,
                        help="Max enrichment lookups (default: 30)")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--datasource", choices=["beacon", "rentcast", "cache"],
                        default="beacon",
                        help="Enrichment source: beacon (default), rentcast, or cache-only")
    args = parser.parse_args()

    subject = SUBJECT
    subject_ratio = calc_ratio(subject["assessment_total"], subject["full_market_value"])

    display_subject(subject)

    api_key = None
    enrich_limit = args.enrich_limit
    if args.datasource == "rentcast":
        api_key = load_rentcast_key()
    elif args.datasource == "cache":
        enrich_limit = 0

    # Fetch all class-210 properties from SODA
    print(f"\nFetching class {subject['property_class']} properties from NYS roll ({args.year})...")
    soda_comps = find_soda_comps(subject["property_class"], subject["assessment_total"], args.year, args.limit)
    print(f"Found {len(soda_comps)} properties in SODA.\n")

    # Build comps with cache-first enrichment
    CACHE_FILE = Path(__file__).parent / "rentcast_cache.json"
    cache = json.loads(CACHE_FILE.read_text()) if CACHE_FILE.exists() else {}

    results = []
    needs_fetch = []
    cache_hits = 0

    for rec in soda_comps:
        sbl = rec.get("print_key_code", "")
        if sbl == subject["sbl"]:
            continue

        assessed = float(rec.get("assessment_total", 0))
        market = float(rec.get("full_market_value", 0))
        addr = format_soda_address(rec)

        comp = {
            "sbl": sbl, "address": addr,
            "assessed": assessed, "market": market,
            "ratio": calc_ratio(assessed, market),
            "enriched": False, "nys_qualified": False,
            "sqft": None, "year_built": None, "acres": None,
            "bedrooms": None, "bathrooms": None,
            "filter_reasons": [],
        }

        if not addr:
            results.append(comp)
            continue

        cache_key = addr.lower().strip()
        if cache_key in cache:
            rc = cache[cache_key]
            cache_hits += 1
            if rc and isinstance(rc, dict) and "squareFootage" in rc:
                comp["enriched"] = True
                comp["sqft"] = rc.get("squareFootage")
                comp["year_built"] = rc.get("yearBuilt")
                comp["acres"] = rc.get("lotSize", 0) / 43560 if rc.get("lotSize") else None
                comp["bedrooms"] = rc.get("bedrooms")
                comp["bathrooms"] = rc.get("bathrooms")
                passes, reasons = is_nys_comparable(comp["sqft"], comp["year_built"], comp["acres"], subject)
                comp["nys_qualified"] = passes
                comp["filter_reasons"] = reasons
            results.append(comp)
        else:
            needs_fetch.append((comp, rec))

    # Fetch uncached entries
    api_calls = 0
    if needs_fetch and enrich_limit > 0:
        to_fetch = needs_fetch[:enrich_limit]
        if args.datasource == "beacon":
            import beacon_lookup
            fetch_recs = [rec for _, rec in to_fetch]
            cache, api_calls = beacon_lookup.enrich_comps(fetch_recs, cache, len(to_fetch))
            CACHE_FILE.write_text(json.dumps(cache, indent=2))
            for comp, rec in to_fetch:
                cache_key = format_soda_address(rec).lower().strip()
                rc = cache.get(cache_key)
                if rc and isinstance(rc, dict) and "squareFootage" in rc:
                    comp["enriched"] = True
                    comp["sqft"] = rc.get("squareFootage")
                    comp["year_built"] = rc.get("yearBuilt")
                    comp["acres"] = rc.get("lotSize", 0) / 43560 if rc.get("lotSize") else None
                    comp["bedrooms"] = rc.get("bedrooms")
                    comp["bathrooms"] = rc.get("bathrooms")
                    passes, reasons = is_nys_comparable(comp["sqft"], comp["year_built"], comp["acres"], subject)
                    comp["nys_qualified"] = passes
                    comp["filter_reasons"] = reasons
                results.append(comp)
        elif args.datasource == "rentcast" and api_key:
            for comp, rec in to_fetch:
                addr = comp["address"]
                cache_key = addr.lower().strip()
                print(f"  [{api_calls + 1}/{enrich_limit}] {addr}...", end="")
                rc = fetch_rentcast(addr, "Medina", "NY", "14103", api_key)
                api_calls += 1
                time.sleep(0.3)
                cache[cache_key] = rc
                if rc:
                    comp["enriched"] = True
                    comp["sqft"] = rc.get("squareFootage")
                    comp["year_built"] = rc.get("yearBuilt")
                    comp["acres"] = rc.get("lotSize", 0) / 43560 if rc.get("lotSize") else None
                    comp["bedrooms"] = rc.get("bedrooms")
                    comp["bathrooms"] = rc.get("bathrooms")
                    passes, reasons = is_nys_comparable(comp["sqft"], comp["year_built"], comp["acres"], subject)
                    comp["nys_qualified"] = passes
                    comp["filter_reasons"] = reasons
                    status = "QUALIFIED" if passes else f"filtered ({'; '.join(reasons)})"
                    print(f" {status}")
                else:
                    print(" no data")
                results.append(comp)
            CACHE_FILE.write_text(json.dumps(cache, indent=2))

        for comp, _ in needs_fetch[enrich_limit:]:
            results.append(comp)
    else:
        for comp, _ in needs_fetch:
            results.append(comp)

    print(f"\n{args.datasource.capitalize()} calls: {api_calls} | Cache hits: {cache_hits}")

    if args.json:
        output = {
            "subject": subject,
            "subject_ratio": subject_ratio,
            "comparables": results,
            "api_calls_used": api_calls,
        }
        print(json.dumps(output, indent=2, default=str))
        return

    # Display
    lower_count, qualified_count = display_results(results, subject_ratio)

    # Grievance calculation
    eq_rate = subject["equalization_rate"]
    requested = subject["full_market_value"] * eq_rate
    print(f"\n{'=' * 78}")
    print("GRIEVANCE CALCULATION (for RP-524)")
    print(f"{'=' * 78}")
    print(f"  Full Market Value (Town):  ${subject['full_market_value']:,}")
    print(f"  Equalization Rate:         {eq_rate:.0%}")
    print(f"  Current Assessment:        ${subject['assessment_total']:,}")
    print(f"  Requested Assessment:      ${requested:,.0f}")
    print(f"  Potential Reduction:       ${subject['assessment_total'] - requested:,.0f}")
    print(f"{'=' * 78}")

    print(f"\nSUMMARY: {lower_count} NYS-qualified comps have a lower ratio than yours ({subject_ratio:.2%}).")
    if lower_count > 0:
        print("This supports an 'Inequality of Assessment' claim on Form RP-524.\n")


if __name__ == "__main__":
    main()
