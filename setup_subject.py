#!/usr/bin/env python3
"""
Subject Property Setup
Auto-populates subject.json from SODA + Beacon for any Orleans County property.

Usage:
    python3 setup_subject.py --sbl "57.-1-80"
    python3 setup_subject.py --sbl "57.-1-80" --year 2025

After running, review subject.json and correct any fields if needed,
then run tax_comps.py or tax_report.py as normal.
"""

import argparse
import json
import sys
import time
import urllib.request
import urllib.parse
from pathlib import Path

SODA_BASE_URL = "https://data.ny.gov/resource/7vem-aaz7.json"
SUBJECT_FILE = Path(__file__).parent / "subject.json"


def fetch_soda_record(sbl: str, roll_year: str, municipality_code: str | None = None) -> dict:
    where = f"print_key_code='{sbl}' AND roll_year='{roll_year}'"
    if municipality_code:
        where += f" AND municipality_code='{municipality_code}'"
    query = urllib.parse.urlencode({"$where": where, "$limit": "1"}, quote_via=urllib.parse.quote)
    url = f"{SODA_BASE_URL}?{query}"
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
            return data[0] if data else {}
    except Exception as e:
        print(f"[ERROR] SODA lookup failed: {e}", file=sys.stderr)
        return {}


def fetch_beacon_record(sbl: str) -> dict:
    try:
        import beacon_lookup
    except ImportError:
        print("[WARN] beacon_lookup not available — skipping building details.", file=sys.stderr)
        return {}
    print(f"  Looking up building details on Beacon for {sbl}...")
    data = beacon_lookup.lookup_single(sbl)
    return data or {}


def build_subject(sbl: str, roll_year: str, municipality_code: str | None = None) -> dict:
    print(f"[1/2] Fetching assessment data from NYS SODA (year={roll_year})...")
    rec = fetch_soda_record(sbl, roll_year, municipality_code)
    if not rec:
        print(f"[ERROR] No SODA record found for SBL '{sbl}' in roll year {roll_year}.")
        print("        Check the SBL format (e.g. '57.-1-80') and year.")
        sys.exit(1)

    # Parse address parts
    addr_num    = rec.get("parcel_address_number", "")
    addr_street = rec.get("parcel_address_street", "")
    addr_suff   = rec.get("parcel_address_suff", "")
    address = " ".join(p for p in [addr_num, addr_street, addr_suff] if p).strip()

    assessed_total = float(rec.get("assessment_total", 0))
    assessed_land  = float(rec.get("assessment_land", 0))
    market_value   = float(rec.get("full_market_value", 0))
    eq_rate_raw    = rec.get("uniform_percent", "")
    try:
        eq_rate = float(eq_rate_raw.strip("%")) / 100 if "%" in str(eq_rate_raw) else float(eq_rate_raw or 1.0)
    except:
        eq_rate = 1.0

    subject = {
        "sbl":                sbl,
        "address":            address,
        "city":               rec.get("mailing_address_city") or rec.get("municipality_name", ""),
        "state":              "NY",
        "zip":                rec.get("mailing_address_zip", ""),
        "swis":               rec.get("swis_code", ""),
        "municipality_code":  rec.get("municipality_code", ""),
        "property_class":     rec.get("property_class", "210"),
        "property_class_desc":rec.get("property_class_description", ""),
        "neighborhood":       "",
        "acreage":            None,   # filled from Beacon below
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
        "equalization_rate":  eq_rate,
        "_roll_year":         roll_year,
    }

    print(f"  Found: {address}, assessed ${assessed_total:,.0f}, market ${market_value:,.0f}")

    print(f"\n[2/2] Fetching building details from Beacon...")
    beacon = fetch_beacon_record(sbl)
    if beacon:
        subject["living_area_sqft"] = beacon.get("squareFootage")
        subject["year_built"]       = beacon.get("yearBuilt")
        subject["bedrooms"]         = beacon.get("bedrooms")
        subject["full_baths"]       = beacon.get("bathrooms")
        if beacon.get("lotSize"):
            subject["acreage"] = round(beacon["lotSize"] / 43560, 2)
        print(f"  Found: {beacon.get('squareFootage')} sqft, built {beacon.get('yearBuilt')}, "
              f"{beacon.get('bedrooms')}bd/{beacon.get('bathrooms')}ba")
    else:
        print("  No Beacon data — fill in building details manually in subject.json")

    return subject


def main():
    parser = argparse.ArgumentParser(description="Auto-configure subject property from SBL")
    parser.add_argument("--sbl", required=True, help='Property SBL, e.g. "57.-1-80"')
    parser.add_argument("--year", default="2025", help="Roll year (default: 2025)")
    parser.add_argument("--eq-rate", type=float, default=None,
                        help="Equalization rate as decimal, e.g. 0.97 for 97%%. "
                             "Look up at: https://www.tax.ny.gov/research/property/assess/ratios/")
    args = parser.parse_args()

    subject = build_subject(args.sbl, args.year)
    if args.eq_rate is not None:
        subject["equalization_rate"] = args.eq_rate
    elif subject["equalization_rate"] == 1.0:
        print("[WARN] equalization_rate defaulted to 1.0 (100%).")
        print("       Look yours up at: https://www.tax.ny.gov/research/property/assess/ratios/")
        print("       Then re-run with: --eq-rate 0.97  (or whatever your rate is)")

    SUBJECT_FILE.write_text(json.dumps(subject, indent=2))
    print(f"\n[✓] Saved to {SUBJECT_FILE}")
    print("\nReview subject.json and fill in any missing fields, then run:")
    print("    python3 tax_comps.py --datasource beacon")
    print("    python3 tax_report.py --datasource beacon --open")
    print()

    # Print summary
    print("=" * 50)
    for k, v in subject.items():
        if not k.startswith("_"):
            print(f"  {k:<22} {v}")
    print("=" * 50)


if __name__ == "__main__":
    main()
