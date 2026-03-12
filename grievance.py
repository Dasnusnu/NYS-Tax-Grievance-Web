#!/usr/bin/env python3
"""
All-in-one NYS Property Tax Grievance Tool
Orleans County, NY

Provide your SBL and this tool will:
  1. Pull your assessment data from NYS SODA
  2. Pull building details from Beacon (county portal)
  3. Find comparable properties with lower assessment ratios
  4. Generate a print-ready HTML report for Form RP-524

Usage:
    python3 grievance.py --sbl "57.-1-80" --eq-rate 0.97
    python3 grievance.py --sbl "57.-1-80" --eq-rate 0.97 --open
    python3 grievance.py --sbl "57.-1-80" --eq-rate 0.97 --year 2026
"""

import argparse
import json
import os
import sys
import webbrowser
from pathlib import Path

SUBJECT_FILE = Path(__file__).parent / "subject.json"


def build_subject(sbl: str, year: str, eq_rate: float = None) -> dict:
    """Fetch subject property data from SODA + Beacon and return a subject dict."""
    import urllib.request
    import urllib.parse

    SODA_BASE_URL = "https://data.ny.gov/resource/7vem-aaz7.json"

    print(f"[1/2] Looking up {sbl} in NYS assessment roll ({year})...")
    query = urllib.parse.urlencode({
        "$where": f"print_key_code='{sbl}' AND roll_year='{year}'",
        "$limit": "1",
    }, quote_via=urllib.parse.quote)
    req = urllib.request.Request(f"{SODA_BASE_URL}?{query}")
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
            rec = data[0] if data else {}
    except Exception as e:
        print(f"[ERROR] SODA lookup failed: {e}", file=sys.stderr)
        sys.exit(1)

    if not rec:
        print(f"[ERROR] SBL '{sbl}' not found in roll year {year}.", file=sys.stderr)
        print("        Check the SBL format (e.g. '57.-1-80') and year.", file=sys.stderr)
        sys.exit(1)

    addr_parts = [rec.get("parcel_address_number", ""),
                  rec.get("parcel_address_street", ""),
                  rec.get("parcel_address_suff", "")]
    address = " ".join(p for p in addr_parts if p).strip()

    assessed_total = float(rec.get("assessment_total", 0))
    assessed_land  = float(rec.get("assessment_land", 0))
    market_value   = float(rec.get("full_market_value", 0))

    print(f"    {address} — assessed ${assessed_total:,.0f}, market ${market_value:,.0f}")

    subject = {
        "sbl":                sbl,
        "address":            address,
        "city":               rec.get("mailing_address_city") or rec.get("municipality_name", ""),
        "state":              "NY",
        "zip":                rec.get("mailing_address_zip", ""),
        "swis":               rec.get("swis_code", ""),
        "municipality_code":  rec.get("municipality_code", "343400"),
        "property_class":     rec.get("property_class", "210"),
        "property_class_desc":rec.get("property_class_description", ""),
        "neighborhood":       "",
        "acreage":            None,
        "living_area_sqft":   None,
        "year_built":         None,
        "bedrooms":           None,
        "full_baths":         None,
        "stories":            None,
        "condition":          None,
        "style":              None,
        "assessment_total":   assessed_total,
        "assessment_land":    assessed_land,
        "full_market_value":  market_value,
        "equalization_rate":  eq_rate if eq_rate is not None else 1.0,
    }

    print(f"[2/2] Fetching building details from Beacon...")
    try:
        import beacon_lookup
        beacon = beacon_lookup.lookup_single(sbl)
        if beacon:
            subject["living_area_sqft"] = beacon.get("squareFootage")
            subject["year_built"]       = beacon.get("yearBuilt")
            subject["bedrooms"]         = beacon.get("bedrooms")
            subject["full_baths"]       = beacon.get("bathrooms")
            if beacon.get("lotSize"):
                subject["acreage"] = round(beacon["lotSize"] / 43560, 2)
            print(f"    {beacon.get('squareFootage')} sqft, built {beacon.get('yearBuilt')}, "
                  f"{beacon.get('bedrooms')}bd/{beacon.get('bathrooms')}ba, {subject['acreage']} acres")
        else:
            print("    [WARN] No Beacon data found for this SBL.")
    except ImportError:
        print("    [WARN] beacon_lookup not available — install seleniumbase.")

    return subject


def main():
    parser = argparse.ArgumentParser(
        description="Generate an NYS RP-524 inequality-of-assessment report",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 grievance.py --sbl "57.-1-80" --eq-rate 0.97
  python3 grievance.py --sbl "57.-1-80" --eq-rate 0.97 --year 2026 --open

Equalization rate lookup:
  https://www.tax.ny.gov/research/property/assess/ratios/
        """,
    )
    parser.add_argument("--sbl", required=True,
                        help='Your property SBL (e.g. "57.-1-80")')
    parser.add_argument("--eq-rate", type=float, default=None, metavar="RATE",
                        help="Equalization rate as decimal (e.g. 0.97 for 97%%)")
    parser.add_argument("--year", default="2025",
                        help="Assessment roll year (default: 2025)")
    parser.add_argument("--limit", type=int, default=150,
                        help="Max SODA comp records to scan (default: 150)")
    parser.add_argument("--enrich-limit", type=int, default=50,
                        help="Max Beacon lookups for comps (default: 50)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output HTML filename (default: report_<sbl>.html)")
    parser.add_argument("--open", action="store_true",
                        help="Open report in browser when done")
    args = parser.parse_args()

    if args.eq_rate is None:
        print("[WARN] --eq-rate not provided, defaulting to 1.0 (100%).")
        print("       Look up your rate: https://www.tax.ny.gov/research/property/assess/ratios/\n")

    # Step 1: Build subject
    subject = build_subject(args.sbl, args.year, args.eq_rate)
    SUBJECT_FILE.write_text(json.dumps(subject, indent=2))

    # Step 2: Inject into tax_report and run pipeline
    import tax_report
    tax_report.SUBJECT = subject
    tax_report.MUNICIPALITY_CODE = subject["municipality_code"]

    print(f"\nFetching class {subject['property_class']}+240 comps from SODA ({args.year})...")
    soda_comps = tax_report.find_soda_comps(
        subject["property_class"], subject["assessment_total"], args.year, args.limit
    )
    print(f"Found {len(soda_comps)} comp candidates.\n")

    comps = tax_report.build_comp_data(soda_comps, None, args.enrich_limit, datasource="beacon")

    html = tax_report.generate_html(comps, args.year)

    sbl_safe = args.sbl.replace(".", "_").replace("-", "_")
    outfile = args.output or f"report_{sbl_safe}.html"
    Path(outfile).write_text(html)

    qualified = [c for c in comps if c["nys_qualified"]]
    s_ratio = tax_report.calc_ratio(subject["assessment_total"], subject["full_market_value"])
    lower = sum(1 for c in qualified if c["ratio"] < s_ratio)

    print(f"\nReport saved: {outfile}")
    print(f"Qualified comps: {len(qualified)}  |  Lower ratio than yours: {lower}")

    if args.open:
        webbrowser.open(f"file://{os.path.abspath(outfile)}")


if __name__ == "__main__":
    main()
