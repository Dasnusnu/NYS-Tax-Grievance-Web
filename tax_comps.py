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
MUNICIPALITY_CODE = "343400"

# Subject property (from Image Mate)
SUBJECT = {
    "sbl": "57.-1-80",
    "address": "3271 Fruit Ave",
    "city": "Medina",
    "state": "NY",
    "zip": "14103",
    "swis": "343489",
    "property_class": "210",
    "property_class_desc": "1 Family Res",
    "neighborhood": "34002 TO S of 104",
    "acreage": 2.84,
    "living_area_sqft": 2288,
    "year_built": 1900,
    "bedrooms": 4,
    "full_baths": 2,
    "stories": 2,
    "condition": "Fair",
    "style": "Old style",
    "assessment_total": 129300,
    "assessment_land": 25300,
    "full_market_value": 143700,  # from SODA API (2025 roll)
    "equalization_rate": 0.97,
}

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


def enrich_comp_from_rentcast(soda_rec: dict, api_key: str) -> dict:
    """Try to enrich a SODA record with RentCast building data."""
    addr = format_soda_address(soda_rec)
    if not addr:
        return {}
    rc = fetch_rentcast(addr, "Medina", "NY", "14103", api_key)
    if not rc:
        return {}
    return {
        "sqft": rc.get("squareFootage"),
        "year_built": rc.get("yearBuilt"),
        "lot_size_sqft": rc.get("lotSize"),
        "acres": rc.get("lotSize", 0) / 43560 if rc.get("lotSize") else None,
        "bedrooms": rc.get("bedrooms"),
        "bathrooms": rc.get("bathrooms"),
    }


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
    print(f"Enriched but filtered out: {len(unqualified)} | No RentCast data: {len(no_data)}")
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
                        help="Max RentCast lookups to perform (default: 30, to conserve free tier)")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--skip-rentcast", action="store_true",
                        help="Skip RentCast enrichment (use SODA data only)")
    args = parser.parse_args()

    subject = SUBJECT
    subject_ratio = calc_ratio(subject["assessment_total"], subject["full_market_value"])

    display_subject(subject)

    # Load RentCast key
    api_key = None
    if not args.skip_rentcast:
        api_key = load_rentcast_key()

    # Fetch all class-210 properties from SODA
    print(f"\nFetching class {subject['property_class']} properties from NYS roll ({args.year})...")
    soda_comps = find_soda_comps(subject["property_class"], subject["assessment_total"], args.year, args.limit)
    print(f"Found {len(soda_comps)} properties in SODA.\n")

    # Enrich with RentCast and filter
    results = []
    rentcast_calls = 0

    for rec in soda_comps:
        sbl = rec.get("print_key_code", "")
        if sbl == subject["sbl"]:
            continue

        assessed = float(rec.get("assessment_total", 0))
        market = float(rec.get("full_market_value", 0))
        ratio = calc_ratio(assessed, market)
        addr = format_soda_address(rec)

        comp = {
            "sbl": sbl,
            "address": addr,
            "assessed": assessed,
            "market": market,
            "ratio": ratio,
            "enriched": False,
            "nys_qualified": False,
            "sqft": None,
            "year_built": None,
            "acres": None,
            "filter_reasons": [],
        }

        # Try RentCast enrichment
        if api_key and rentcast_calls < args.enrich_limit and addr:
            print(f"  [{rentcast_calls + 1}/{args.enrich_limit}] Looking up {addr}...", end="")
            rc_data = enrich_comp_from_rentcast(rec, api_key)
            rentcast_calls += 1
            time.sleep(0.3)  # rate limit courtesy

            if rc_data:
                comp["enriched"] = True
                comp["sqft"] = rc_data.get("sqft")
                comp["year_built"] = rc_data.get("year_built")
                comp["acres"] = rc_data.get("acres")
                comp["bedrooms"] = rc_data.get("bedrooms")
                comp["bathrooms"] = rc_data.get("bathrooms")

                passes, reasons = is_nys_comparable(
                    comp["sqft"], comp["year_built"], comp["acres"], subject
                )
                comp["nys_qualified"] = passes
                comp["filter_reasons"] = reasons
                status = "QUALIFIED" if passes else f"filtered ({'; '.join(reasons)})"
                print(f" {status}")
            else:
                print(" no RentCast data")

        results.append(comp)

    if args.json:
        output = {
            "subject": subject,
            "subject_ratio": subject_ratio,
            "comparables": results,
            "rentcast_calls_used": rentcast_calls,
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

    print(f"\nRentCast API calls used: {rentcast_calls}/{args.enrich_limit}")
    print(f"\nSUMMARY: {lower_count} NYS-qualified comps have a lower ratio than yours ({subject_ratio:.2%}).")
    if lower_count > 0:
        print("This supports an 'Inequality of Assessment' claim on Form RP-524.\n")


if __name__ == "__main__":
    main()
