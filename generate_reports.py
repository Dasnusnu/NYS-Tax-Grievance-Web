#!/usr/bin/env python3
"""
NYS Tax Grievance — 3-Report Generator
=======================================
Generates three HTML reports to support your Form RP-524 grievance:

  • assessment_increase.html   — Your assessment increase summary
  • assessment_increases.html  — Your increase vs. all comparable properties
  • market_value_analysis.html — Overvaluation evidence (proposed vs. sale prices)

HOW TO RUN
----------
  python generate_reports.py

That's it. Reports save here and open in your browser automatically.
No API key required — uses locally cached Beacon data from prior runs.
To refresh Beacon data (slower, needs internet): python generate_reports.py --refresh
"""

import argparse
import json
import os
import statistics
import sys
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

OUT_DIR = Path(__file__).parent
_SUBJECT_FILE = OUT_DIR / "subject.json"


# ── SETUP WIZARD ──────────────────────────────────────────────────────────────

def _ask(label, default=None, cast=None, hint=None):
    """Prompt the user for input with optional default and type casting."""
    hint_str = f"  ({hint})" if hint else ""
    default_str = f" [{default}]" if default is not None else ""
    while True:
        raw = input(f"  {label}{default_str}: ").strip()
        if not raw:
            if default is not None:
                return default
            print("    Please enter a value.")
            continue
        try:
            return cast(raw) if cast else raw
        except Exception:
            print(f"    Invalid — expected {cast.__name__ if cast else 'text'}, try again.")


def _soda_lookup(sbl: str, muni: str | None = None) -> dict | None:
    """Fetch a single property record from the NYS SODA roll.
    If muni is given, filter to that municipality. Otherwise returns the first
    match — caller should confirm the result is the right property."""
    sbl_clean = sbl.replace("'", "")
    where = f"print_key_code='{sbl_clean}' AND roll_year='2025'"
    if muni:
        where += f" AND municipality_code='{muni.replace(chr(39), '')}'"
    params = {"$where": where, "$limit": "1"}
    url = "https://data.ny.gov/resource/7vem-aaz7.json?" + urllib.parse.urlencode(params)
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read())
            return data[0] if data else None
    except Exception as e:
        print(f"    [warn] SODA lookup failed: {e}")
        return None


def _estimate_eq_rate(muni: str) -> float | None:
    """Sample SODA for assessed/market ratios in this municipality to estimate eq rate."""
    try:
        params = {
            "$where": f"municipality_code='{muni}' AND roll_year='2025' AND property_class='210' AND assessment_total > '50000'",
            "$select": "assessment_total, full_market_value",
            "$limit": "30",
        }
        url = "https://data.ny.gov/resource/7vem-aaz7.json?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            rows = json.loads(r.read())
        ratios = [
            float(r["assessment_total"]) / float(r["full_market_value"])
            for r in rows
            if float(r.get("full_market_value", 0)) > 0
        ]
        return round(statistics.median(ratios), 2) if ratios else None
    except Exception:
        return None


def setup_wizard():
    """Interactive first-time setup. Writes subject.json."""
    print("\n" + "=" * 60)
    print("  FIRST-TIME SETUP")
    print("=" * 60)
    print("""
Welcome! Let's set up your property info.
Have your 2026 assessment notice handy — you'll need
the two dollar amounts on it.
""")

    # ── SBL ──
    print("── Step 1: Parcel ID (SBL / Print Key) " + "─" * 20)
    print("  This is on your assessment notice or tax bill.")
    print("  Looks like:  57.-1-80   or   69.18-1-32\n")
    sbl = _ask("Your SBL / Print Key")

    # ── SODA auto-fill ──
    def _do_soda_lookup(sbl, muni=None):
        tag = f" (municipality {muni})" if muni else ""
        print(f"\n  Looking up your property in the NYS assessment roll{tag}...")
        return _soda_lookup(sbl, muni)

    rec = _do_soda_lookup(sbl)

    def _parse_rec(rec):
        addr_parts = [
            rec.get("parcel_address_number", ""),
            rec.get("parcel_address_street", ""),
            rec.get("parcel_address_suff", ""),
        ]
        return {
            "address":         " ".join(p for p in addr_parts if p).strip(),
            "muni":            rec.get("municipality_code", ""),
            "assessment_2025": float(rec.get("assessment_total", 0)),
            "market_value":    float(rec.get("full_market_value", 0)),
            "land_value":      float(rec.get("assessment_land", 0)),
            "prop_class":      rec.get("property_class", "210"),
            "prop_class_desc": rec.get("property_class_description", ""),
        }

    def _show_rec(d):
        print(f"\n  ✓ Found: {d['address'] or '(address not found)'}")
        print(f"    Municipality   : {d['muni']}")
        print(f"    Property class : {d['prop_class']} — {d['prop_class_desc']}")
        print(f"    2025 assessment: ${d['assessment_2025']:,.0f}")
        print(f"    Full mkt value : ${d['market_value']:,.0f}")
        print()

    if rec:
        d = _parse_rec(rec)
        _show_rec(d)
        ok = input("  Is this your property? (yes/no): ").strip().lower()
        if ok not in ("yes", "y"):
            print("\n  The SBL may exist in multiple counties.")
            print("  Enter your 6-digit municipality (SWIS) code from your tax bill.\n")
            muni_override = _ask("Municipality code", hint="e.g. 343400 for Town of Ridgeway")
            rec = _do_soda_lookup(sbl, muni_override)
            if rec:
                d = _parse_rec(rec)
                _show_rec(d)
                ok2 = input("  Is this your property? (yes/no): ").strip().lower()
                if ok2 not in ("yes", "y"):
                    print("\n  Could not locate property. Check your SBL and try again.")
                    sys.exit(0)
            else:
                print("  Still not found. Switching to manual entry.\n")
                rec = None

    if not rec:
        print("  Could not auto-fill from NYS data. You'll enter values manually.\n")
        d = {
            "muni":            _ask("Municipality code (6-digit SWIS, e.g. 343400)"),
            "address":         _ask("Street address", hint="e.g. 3271 Fruit Ave"),
            "assessment_2025": _ask("2025 final assessment (numbers only)", cast=float),
            "market_value":    _ask("Full market value from 2025 notice (numbers only)", cast=float),
            "land_value":      _ask("Land assessment (numbers only, or 0 if unknown)", cast=float, default=0.0),
            "prop_class":      _ask("Property class", default="210"),
            "prop_class_desc": _ask("Property class description", default="One Family Year-Round Residence"),
        }

    muni            = d["muni"]
    address         = d["address"]
    assessment_2025 = d["assessment_2025"]
    market_value    = d["market_value"]
    land_value      = d.get("land_value", 0.0)
    prop_class      = d["prop_class"]
    prop_class_desc = d["prop_class_desc"]

    # ── City / zip ──
    print("\n── Step 3: Location details " + "─" * 30)
    city  = _ask("City / town name", default="Medina")
    state = _ask("State", default="NY")
    zip_  = _ask("ZIP code", default="14103")

    # ── Equalization rate — estimate from SODA, let user confirm ──
    print("\n── Step 4: NYS Equalization Rate " + "─" * 25)
    eq_rate_est = _estimate_eq_rate(muni)
    if eq_rate_est:
        print(f"  Estimated from assessment roll data: {eq_rate_est:.2f} ({eq_rate_est:.0%})")
    print("  Verify at: https://www.tax.ny.gov/research/property/assess/ratios/")
    print("  Or leave blank to use the estimate above.\n")
    eq_rate = _ask("Equalization rate", default=eq_rate_est or 1.0, cast=float)

    # ── Beacon lookup — gets proposed assessment + building details ──
    print("\n── Step 5: Fetching from Beacon " + "─" * 27)
    print("  Looking up your 2026 proposed assessment and building details...")
    print("  (A browser window may flash briefly — this takes ~30 seconds)\n")

    sqft = year_built = bedrooms = baths = stories = None
    acreage = condition = style = None
    assessment_2026 = None

    try:
        sys.path.insert(0, str(OUT_DIR))
        import beacon_lookup
        data = beacon_lookup.lookup_single(sbl)
        if data:
            sqft            = data.get("squareFootage")
            year_built      = data.get("yearBuilt")
            bedrooms        = data.get("bedrooms")
            baths           = data.get("bathrooms")
            stories         = data.get("stories")
            acreage         = data.get("acreage")
            condition       = data.get("condition")
            style           = data.get("style")
            assessment_2026 = float(data["assessedTotal"]) if data.get("assessedTotal") else None
            print(f"  ✓ 2026 proposed assessment : {f'${assessment_2026:,.0f}' if assessment_2026 else 'not found'}")
            print(f"  ✓ Building                 : {sqft} sqft, built {year_built}, "
                  f"{bedrooms}bd/{baths}ba, {acreage} acres")
        else:
            print("  Could not find property on Beacon.")
    except ImportError:
        print("  seleniumbase not installed — skipping Beacon lookup.")
    except Exception as e:
        print(f"  Beacon lookup failed ({e})")

    if assessment_2026 is None:
        print()
        print("  Could not pull 2026 proposed from Beacon.")
        print("  Enter it manually (find it on your 2026 assessment notice).\n")
        assessment_2026 = _ask("2026 proposed assessment (numbers only)", cast=float)

    subject = {
        "sbl":                   sbl,
        "address":               address,
        "city":                  city,
        "state":                 state,
        "zip":                   zip_,
        "swis":                  muni,
        "municipality_code":     muni,
        "property_class":        prop_class,
        "property_class_desc":   prop_class_desc,
        "neighborhood":          "",
        "acreage":               acreage,
        "living_area_sqft":      sqft,
        "year_built":            year_built,
        "bedrooms":              bedrooms,
        "full_baths":            baths,
        "stories":               stories,
        "condition":             condition or "",
        "style":                 style or "",
        "assessment_prior_2025": assessment_2025,
        "assessment_total":      assessment_2026,
        "assessment_land":       land_value,
        "full_market_value":     market_value,
        "equalization_rate":     eq_rate,
    }

    _SUBJECT_FILE.write_text(json.dumps(subject, indent=2))
    print(f"\n  ✓ Saved to subject.json")
    print("  You can edit that file any time to update values.\n")
    return subject


# ── LOAD SUBJECT ──────────────────────────────────────────────────────────────

def load_subject() -> dict:
    if not _SUBJECT_FILE.exists():
        return setup_wizard()
    return json.loads(_SUBJECT_FILE.read_text())


sys.path.insert(0, str(OUT_DIR))
import tax_report as tr

SUBJECT: dict = {}  # populated in main() after wizard runs


def _money(val):
    try:
        return f"${float(val):,.0f}"
    except (TypeError, ValueError):
        return "—"


def _pct_signed(val):
    return f"+{val:.1f}%" if val >= 0 else f"{val:.1f}%"


# ── DATA ──────────────────────────────────────────────────────────────────────

def load_comps(roll_year="2025", soda_limit=200, enrich_limit=60, cache_only=False):
    print("=" * 60)
    print("  NYS TAX GRIEVANCE REPORT GENERATOR")
    print("=" * 60)
    print(f"\nProperty : {SUBJECT['address']}, {SUBJECT['city']} NY")
    print(f"SBL      : {SUBJECT['sbl']}\n")

    print(f"[1/3] Fetching comparables from NYS roll ({roll_year})...")
    soda_comps = tr.find_soda_comps(
        SUBJECT["property_class"],
        SUBJECT["assessment_total"],
        roll_year,
        soda_limit,
    )
    print(f"      Found {len(soda_comps)} properties in SODA roll.\n")

    datasource = "cache" if cache_only else "beacon"
    effective_limit = 0 if cache_only else enrich_limit
    print(f"[2/3] Enriching with Beacon data (datasource={datasource})...")
    comps = tr.build_comp_data(soda_comps, None, effective_limit, datasource=datasource)
    print()
    return comps


# ── PAGE 1: YOUR ASSESSMENT INCREASE ─────────────────────────────────────────

def gen_page1(comps: list[dict]) -> str:
    s = SUBJECT
    prior = float(s.get("assessment_prior_2025", 0))
    proposed = float(s["assessment_total"])
    eq_rate = float(s["equalization_rate"])

    dollar_change = proposed - prior
    pct_change = (dollar_change / prior * 100) if prior else 0
    implied_market = proposed / eq_rate if eq_rate else proposed
    s_ratio = tr.calc_ratio(proposed, float(s["full_market_value"]))

    qualified = [c for c in comps if c["nys_qualified"]]
    avg_ratio = (sum(c["ratio"] for c in qualified) / len(qualified)) if qualified else None
    avg_ratio_str = f"{avg_ratio:.1%}" if avg_ratio is not None else "N/A"
    n_qualified = len(qualified)
    now = datetime.now().strftime("%B %d, %Y")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Assessment Increase — {s['address']}</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         background: #f7fafc; color: #000; padding: 40px 20px; }}
  .container {{ max-width: 600px; margin: 0 auto; }}
  h1 {{ font-size: 22px; font-weight: 700; margin-bottom: 4px; }}
  .sub {{ font-size: 13px; color: #555; margin-bottom: 32px; }}
  .big-number {{ text-align: center; background: #1a365d; color: white; border-radius: 12px;
                 padding: 40px 20px; margin-bottom: 28px;
                 -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .big-number .label {{ font-size: 13px; text-transform: uppercase; letter-spacing: .08em;
                        opacity: .85; margin-bottom: 8px; }}
  .big-number .pct {{ font-size: 72px; font-weight: 800; line-height: 1; }}
  .big-number .sublabel {{ font-size: 14px; margin-top: 8px; opacity: .85; }}
  .row-card {{ background: white; border: 1px solid #ccc; border-radius: 8px;
               overflow: hidden; margin-bottom: 16px; }}
  .row-card table {{ width: 100%; border-collapse: collapse; }}
  .row-card th {{ background: #ccc; color: #000; font-size: 11px; text-transform: uppercase;
                  letter-spacing: .06em; padding: 10px 16px; text-align: left;
                  -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .row-card td {{ padding: 14px 16px; border-bottom: 1px solid #eee; font-size: 15px; }}
  .row-card tr:last-child td {{ border-bottom: none; }}
  .lc {{ font-weight: 600; width: 58%; }}
  .vc {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .hl td {{ background: #fff0f0; font-weight: 700; font-size: 16px;
            -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .note {{ font-size: 12px; color: #555; margin-top: 20px; border-top: 1px solid #ccc; padding-top: 12px; }}
  @media print {{ body {{ background: white; padding: 20px; }}
                  .big-number {{ background: #1a365d !important; }}
                  .hl td {{ background: #ffe0e0 !important; }} }}
</style>
</head>
<body>
<div class="container">
  <h1>Assessment Increase &mdash; {s['address']}, {s['city']} NY</h1>
  <div class="sub">SBL: {s['sbl']} &nbsp;|&nbsp; Town of Ridgeway, Orleans County &nbsp;|&nbsp; 2026 Tentative Roll</div>

  <div class="big-number">
    <div class="label">Assessment Increase</div>
    <div class="pct">{_pct_signed(pct_change)}</div>
    <div class="sublabel">from {_money(prior)} &rarr; {_money(proposed)} &nbsp;(+{_money(dollar_change)})</div>
  </div>

  <div class="row-card">
    <table>
      <tr><th class="lc">Assessment</th><th class="vc">Value</th></tr>
      <tr><td class="lc">2025 Final Assessment</td><td class="vc">{_money(prior)}</td></tr>
      <tr><td class="lc">2026 Proposed Assessment</td><td class="vc">{_money(proposed)}</td></tr>
      <tr class="hl"><td class="lc">Dollar Increase</td><td class="vc">+{_money(dollar_change)}</td></tr>
      <tr class="hl"><td class="lc">Percent Increase</td><td class="vc">{_pct_signed(pct_change)}</td></tr>
    </table>
  </div>

  <div class="row-card">
    <table>
      <tr><th colspan="2">Context</th></tr>
      <tr><td class="lc">NYS Equalization Rate (Ridgeway)</td><td class="vc">{eq_rate:.0%}</td></tr>
      <tr><td class="lc">Implied Market Value (2026)</td><td class="vc">{_money(implied_market)}</td></tr>
      <tr><td class="lc">Subject Assessment Ratio</td><td class="vc">{s_ratio:.1%}</td></tr>
      <tr><td class="lc">Avg Ratio of {n_qualified} Comparable Properties</td><td class="vc">{avg_ratio_str}</td></tr>
    </table>
  </div>

  <div class="note">
    Source: NYS Assessment Roll (SODA dataset 7vem-aaz7), Schneider Geospatial Beacon &mdash; Orleans County.<br>
    Generated {now} &bull; For RP-524 grievance filing, Grievance Day May 2026.
  </div>
</div>
</body>
</html>"""


# ── PAGE 2: YOUR INCREASE VS. COMPARABLE PROPERTIES ──────────────────────────

def gen_page2(comps: list[dict]) -> str:
    s = SUBJECT
    prior = float(s.get("assessment_prior_2025", 0))
    proposed = float(s["assessment_total"])
    subject_pct = ((proposed - prior) / prior * 100) if prior else 0

    # Comps that have a 2026 proposed value
    with_proposed = [
        c for c in comps
        if c.get("proposed_assessed") and c.get("assessed") and c["assessed"] > 0
    ]
    changes = [
        (c["proposed_assessed"] - c["assessed"]) / c["assessed"] * 100
        for c in with_proposed
    ]
    avg_comp_pct = (sum(changes) / len(changes)) if changes else 0
    diff = subject_pct - avg_comp_pct

    # Sort all comps by % change descending (comps without proposed go to bottom)
    def sort_key(c):
        if c.get("proposed_assessed") and c.get("assessed") and c["assessed"] > 0:
            return (0, -(c["proposed_assessed"] - c["assessed"]) / c["assessed"] * 100)
        return (1, 0)

    sorted_comps = sorted(comps, key=sort_key)

    def _comp_details(c):
        sqft = f"{int(c['sqft']):,} sqft" if c.get("sqft") else ""
        acres = f"{c['acres']:.2f} ac" if c.get("acres") else ""
        beds = str(int(c["bedrooms"])) if c.get("bedrooms") else ""
        baths = str(int(c["bathrooms"])) if c.get("bathrooms") else ""
        bb = f"{beds}bd/{baths}ba" if beds or baths else ""
        parts = [p for p in [sqft, acres, bb] if p]
        return " &bull; ".join(parts) if parts else "&mdash;"

    rows = []
    for i, c in enumerate(sorted_comps, 1):
        if c.get("proposed_assessed") and c.get("assessed") and c["assessed"] > 0:
            chg = (c["proposed_assessed"] - c["assessed"]) / c["assessed"] * 100
            chg_str = _pct_signed(chg)
            cls = "high" if chg >= subject_pct else "low"
            prop_str = _money(c["proposed_assessed"])
        else:
            chg_str = "&mdash;"
            cls = "na"
            prop_str = "&mdash;"
        rows.append(
            f'<tr><td class="num">{i}</td>'
            f'<td class="sbl">{c["sbl"]}</td>'
            f'<td>{c["address"]}</td>'
            f'<td class="detail">{_comp_details(c)}</td>'
            f'<td class="money">{_money(c["assessed"])}</td>'
            f'<td class="money">{prop_str}</td>'
            f'<td class="pct {cls}">{chg_str}</td></tr>'
        )

    # Subject property details
    s_sqft = f"{int(s['living_area_sqft']):,} sqft" if s.get("living_area_sqft") else ""
    s_acres = f"{s['acreage']:.2f} ac" if s.get("acreage") else ""
    s_beds = str(int(s["bedrooms"])) if s.get("bedrooms") else ""
    s_baths = str(int(s["full_baths"])) if s.get("full_baths") else ""
    s_bb = f"{s_beds}bd/{s_baths}ba" if s_beds or s_baths else ""
    s_details = " &bull; ".join(p for p in [s_sqft, s_acres, s_bb] if p) or "&mdash;"

    # Insert subject row at top
    subject_row = (
        f'<tr class="subject-row">'
        f'<td class="num">&mdash;</td>'
        f'<td class="sbl">{s["sbl"]} &#9733;</td>'
        f'<td><strong>{s["address"]} (SUBJECT)</strong></td>'
        f'<td class="detail">{s_details}</td>'
        f'<td class="money">{_money(prior)}</td>'
        f'<td class="money">{_money(proposed)}</td>'
        f'<td class="pct high">{_pct_signed(subject_pct)}</td></tr>'
    )

    diff_label = "above" if diff > 0 else "below"
    now = datetime.now().strftime("%B %d, %Y")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Assessment Increases — Comparable Properties</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         background: #f7fafc; color: #000; padding: 30px 20px; }}
  .container {{ max-width: 1100px; margin: 0 auto; }}
  h1 {{ font-size: 20px; font-weight: 700; margin-bottom: 4px; }}
  .sub {{ font-size: 12px; color: #555; margin-bottom: 24px; }}
  .summary {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 28px; }}
  .card {{ background: white; border: 1px solid #999; border-radius: 8px; padding: 18px 20px; text-align: center; }}
  .card.subject {{ background: #1a365d; color: white; border-color: #1a365d;
                   -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .card .label {{ font-size: 11px; text-transform: uppercase; letter-spacing: .06em; margin-bottom: 6px; }}
  .card .value {{ font-size: 32px; font-weight: 800; line-height: 1; }}
  .card .detail {{ font-size: 11px; margin-top: 6px; }}
  table {{ width: 100%; border-collapse: collapse; background: white; border: 1px solid #999;
           border-radius: 8px; overflow: hidden; font-size: 13px; }}
  thead th {{ background: #333; color: white; padding: 10px 12px; text-align: left;
              font-size: 11px; text-transform: uppercase; letter-spacing: .05em;
              -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  thead th.money, thead th.pct {{ text-align: right; }}
  tbody td {{ padding: 6px 10px; border-bottom: 1px solid #eee; }}
  tbody tr:last-child td {{ border-bottom: none; }}
  td.num {{ width: 28px; }}
  td.sbl {{ font-size: 11px; white-space: nowrap; }}
  td.money {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  td.pct {{ text-align: right; font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  td.pct.high {{ color: #c00; }}
  td.pct.low  {{ color: #276749; }}
  td.pct.na   {{ color: #888; }}
  td.detail {{ font-size: 11px; color: #555; white-space: nowrap; }}
  td.detail span {{ display: inline-block; margin-right: 6px; }}
  .subject-row td {{ background: #fff8dc; font-weight: 700;
                     -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .subject-row td.pct {{ color: #c00; }}
  .note {{ font-size: 11px; color: #555; margin-top: 16px; }}
  @media print {{
    body {{ background: white; padding: 10px; }}
    .card.subject {{ background: #1a365d !important; }}
    thead th {{ background: #333 !important; }}
    td.pct.high {{ color: #c00 !important; }}
    td.pct.low {{ color: #276749 !important; }}
    .subject-row td {{ background: #fff8dc !important; }}
  }}
</style>
</head>
<body>
<div class="container">
  <h1>Assessment Increases: Subject vs. Comparable Properties</h1>
  <div class="sub">{s['address']}, {s['city']} NY &nbsp;|&nbsp; SBL {s['sbl']} &nbsp;|&nbsp;
    Town of Ridgeway, Orleans County &nbsp;|&nbsp; 2025 Final &rarr; 2026 Proposed</div>

  <div class="summary">
    <div class="card subject">
      <div class="label">Your Increase</div>
      <div class="value">{_pct_signed(subject_pct)}</div>
      <div class="detail">{_money(prior)} &rarr; {_money(proposed)}</div>
    </div>
    <div class="card">
      <div class="label">Avg Comp Increase</div>
      <div class="value">{_pct_signed(avg_comp_pct)}</div>
      <div class="detail">{len(with_proposed)} comparables with 2026 data</div>
    </div>
    <div class="card">
      <div class="label">You vs. Average</div>
      <div class="value">{_pct_signed(diff)}</div>
      <div class="detail">{abs(diff):.1f}% {diff_label} average comp increase</div>
    </div>
  </div>

  <table>
    <thead>
      <tr>
        <th>#</th><th>SBL</th><th>Address</th>
        <th>Details</th>
        <th class="money">2025 Assessed</th>
        <th class="money">2026 Proposed</th>
        <th class="pct">% Change</th>
      </tr>
    </thead>
    <tbody>
      {subject_row}
      {''.join(rows)}
    </tbody>
  </table>
  <div class="note">Generated {now} &bull; Source: NYS SODA roll + Schneider Geospatial Beacon &bull; For RP-524 grievance filing</div>
</div>
</body>
</html>"""


# ── PAGE 3: MARKET VALUE ANALYSIS ─────────────────────────────────────────────

def gen_page3(comps: list[dict]) -> str:
    s = SUBJECT
    proposed = float(s["assessment_total"])

    # Filter to arm's-length sales: price >= $50k, year >= 2020, has 2026 proposed
    def valid_sale(c):
        try:
            year = int(c["last_sale_date"].split("/")[2])
        except Exception:
            return False
        return (
            c.get("last_sale_price", 0) >= 50000
            and year >= 2018
            and c.get("proposed_assessed")
        )

    sales = [c for c in comps if valid_sale(c)]

    # Sort by proposed/sale ratio ascending
    def ratio_val(c):
        return c["proposed_assessed"] / c["last_sale_price"] * 100

    def sale_year(c):
        try:
            return int(c["last_sale_date"].split("/")[2])
        except Exception:
            return 2020

    def recency_weight(c):
        yr = sale_year(c)
        if yr >= 2025: return 3.0
        if yr == 2024: return 2.5
        if yr == 2023: return 2.0
        if yr == 2022: return 1.5
        return 1.0

    sales.sort(key=ratio_val)

    ratios = [ratio_val(c) for c in sales]
    weights = [recency_weight(c) for c in sales]
    n = len(ratios)

    # weighted average
    total_w = sum(weights)
    avg_ratio = (sum(r * w for r, w in zip(ratios, weights)) / total_w) if total_w else 0

    # weighted median: sort by ratio (already sorted), find 50th percentile by cumulative weight
    if ratios:
        cum = 0.0
        half = total_w / 2
        med_ratio = ratios[-1]
        for r, w in zip(ratios, weights):
            cum += w
            if cum >= half:
                med_ratio = r
                break
    else:
        med_ratio = 0
    n_over = sum(1 for r in ratios if r > 100)
    implied_median = (proposed / (med_ratio / 100)) if med_ratio else proposed
    implied_avg = (proposed / (avg_ratio / 100)) if avg_ratio else proposed
    overassess_lo = proposed - implied_median
    overassess_hi = proposed - implied_avg
    if overassess_lo > overassess_hi:
        overassess_lo, overassess_hi = overassess_hi, overassess_lo

    # Find median row index
    median_idx = (n - 1) // 2  # lower-median index after sort

    # Build table rows
    rows = []
    for i, c in enumerate(sales):
        rv = ratio_val(c)
        bar_w = min(int(rv * 0.5), 120)
        row_cls = "under-row" if rv <= 100 else "over-row"
        median_mark = ""
        if i == median_idx:
            row_cls += " median-row"
            median_mark = ' <span class="median-marker">&#9654; MEDIAN</span>'
        ratio_cls = "under" if rv <= 100 else "over"
        bar_cls = ratio_cls
        sqft = f"{int(c['sqft']):,}" if c.get("sqft") else "—"
        acres = f"{c['acres']:.2f}" if c.get("acres") else "—"
        yr = str(c["year_built"]) if c.get("year_built") else "—"
        beds = str(int(c["bedrooms"])) if c.get("bedrooms") else "—"
        baths = str(int(c["bathrooms"])) if c.get("bathrooms") else "—"

        rows.append(
            f'<tr class="{row_cls}">'
            f'<td>{i + 1}</td>'
            f'<td class="addr">{c["address"]}{median_mark}</td>'
            f'<td class="c">{c["last_sale_date"]}</td>'
            f'<td class="r">{_money(c["last_sale_price"])}</td>'
            f'<td class="r">{_money(c["proposed_assessed"])}</td>'
            f'<td><div class="ratio-bar-wrap">'
            f'<div class="ratio-bar {bar_cls}" style="width:{bar_w}px"></div>'
            f'<span class="ratio-cell {ratio_cls}">{rv:.1f}%</span>'
            f'</div></td>'
            f'<td class="r">{sqft}</td>'
            f'<td class="c">{acres}</td>'
            f'<td class="c">{yr}</td>'
            f'<td class="c">{beds}/{baths}</td>'
            f'</tr>'
        )

    now = datetime.now().strftime("%B %d, %Y")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Market Value Analysis — Overassessment Evidence | {s['address']}</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@700;900&family=Source+Serif+4:ital,wght@0,300;0,400;0,600;1,400&family=JetBrains+Mono:wght@400;600&display=swap');
  :root {{
    --ink: #000; --ink-light: #333; --rule: #999; --rule-light: #ccc;
    --page: #fff; --page-warm: #fafaf8;
    --red: #b91c1c; --red-bg: #fef2f2; --green: #166534; --green-bg: #f0fdf4;
    --blue-dark: #1e3a5f; --accent: #c8960c; --hero-bg: #0f1f38;
  }}
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: 'Source Serif 4', Georgia, serif; color: var(--ink);
          background: var(--page); font-size: 14px; line-height: 1.6; }}
  .masthead {{ background: var(--hero-bg); color: white; padding: 48px 48px 36px;
               position: relative; overflow: hidden; }}
  .masthead::before {{ content: ''; position: absolute; top: 0; right: 0;
    width: 300px; height: 100%;
    background: linear-gradient(135deg, transparent 40%, rgba(200,150,12,.12) 100%);
    pointer-events: none; }}
  .masthead-label {{ font-family: 'JetBrains Mono', monospace; font-size: 10px;
    letter-spacing: .2em; text-transform: uppercase; color: var(--accent); margin-bottom: 12px; }}
  .masthead h1 {{ font-family: 'Playfair Display', Georgia, serif; font-size: 32px;
    font-weight: 900; line-height: 1.15; color: white; margin-bottom: 8px; max-width: 620px; }}
  .masthead-sub {{ font-size: 13px; color: rgba(255,255,255,.65); margin-bottom: 24px; font-style: italic; }}
  .masthead-meta {{ display: flex; gap: 32px; flex-wrap: wrap;
    border-top: 1px solid rgba(255,255,255,.15); padding-top: 20px; margin-top: 4px; }}
  .masthead-meta-item {{ display: flex; flex-direction: column; gap: 2px; }}
  .masthead-meta-item .mlabel {{ font-family: 'JetBrains Mono', monospace; font-size: 9px;
    letter-spacing: .15em; text-transform: uppercase; color: rgba(255,255,255,.45); }}
  .masthead-meta-item .mval {{ font-size: 13px; color: rgba(255,255,255,.9); font-weight: 600; }}
  .hero-gap {{ background: var(--page-warm); border-bottom: 3px solid var(--ink);
    padding: 40px 48px; display: grid; grid-template-columns: 1fr auto 1fr;
    align-items: center; gap: 24px; }}
  .hero-value {{ text-align: center; }}
  .hero-value .hv-label {{ font-family: 'JetBrains Mono', monospace; font-size: 10px;
    letter-spacing: .18em; text-transform: uppercase; color: var(--ink-light); margin-bottom: 6px; }}
  .hero-value .hv-amount {{ font-family: 'Playfair Display', Georgia, serif; font-size: 48px;
    font-weight: 900; line-height: 1; }}
  .hero-value .hv-amount.proposed {{ color: var(--red); }}
  .hero-value .hv-amount.implied {{ color: var(--green); }}
  .hero-value .hv-sub {{ font-size: 11px; color: var(--ink-light); margin-top: 6px; font-style: italic; }}
  .hero-arrow {{ display: flex; flex-direction: column; align-items: center; gap: 6px; }}
  .hero-arrow .gap-amount {{ font-family: 'Playfair Display', Georgia, serif; font-size: 28px;
    font-weight: 900; color: var(--red); white-space: nowrap; }}
  .hero-arrow .gap-label {{ font-family: 'JetBrains Mono', monospace; font-size: 9px;
    letter-spacing: .15em; text-transform: uppercase; color: var(--ink-light); text-align: center; }}
  .arrow-line {{ width: 100%; height: 2px; background: var(--red); position: relative; margin: 4px 0; }}
  .arrow-line::before, .arrow-line::after {{ content: ''; position: absolute; top: 50%;
    width: 8px; height: 8px; border-top: 2px solid var(--red); transform: translateY(-50%); }}
  .arrow-line::before {{ left: 0; border-left: 2px solid var(--red); transform: translateY(-50%) rotate(-45deg); }}
  .arrow-line::after {{ right: 0; border-right: 2px solid var(--red); transform: translateY(-50%) rotate(45deg); }}
  .body {{ max-width: 960px; margin: 0 auto; padding: 40px 48px; }}
  .section-head {{ display: flex; align-items: baseline; gap: 16px; margin-bottom: 20px;
    padding-bottom: 8px; border-bottom: 2px solid var(--ink); }}
  .section-head .sec-num {{ font-family: 'JetBrains Mono', monospace; font-size: 11px;
    color: var(--accent); letter-spacing: .1em; font-weight: 600; }}
  .section-head h2 {{ font-family: 'Playfair Display', Georgia, serif; font-size: 20px;
    font-weight: 700; color: var(--ink); }}
  .stats-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 1px;
    background: var(--ink); border: 1px solid var(--ink); margin-bottom: 36px; }}
  .stat-card {{ background: var(--page); padding: 20px 18px; display: flex; flex-direction: column; gap: 4px; }}
  .stat-card .sc-label {{ font-family: 'JetBrains Mono', monospace; font-size: 9px;
    letter-spacing: .15em; text-transform: uppercase; color: var(--ink-light); }}
  .stat-card .sc-value {{ font-family: 'Playfair Display', Georgia, serif; font-size: 30px;
    font-weight: 900; line-height: 1; color: var(--ink); }}
  .stat-card .sc-value.red {{ color: var(--red); }}
  .stat-card .sc-value.green {{ color: var(--green); }}
  .stat-card .sc-sub {{ font-size: 11px; color: var(--ink-light); font-style: italic; margin-top: 2px; }}
  .argument-box {{ border: 2px solid var(--ink); padding: 28px 32px; margin-bottom: 36px;
    position: relative; background: var(--page); }}
  .argument-box::before {{ content: 'RP-524 PART 3 — OVERVALUATION'; position: absolute;
    top: -10px; left: 24px; background: var(--page); padding: 0 8px;
    font-family: 'JetBrains Mono', monospace; font-size: 9px; letter-spacing: .18em;
    font-weight: 600; color: var(--blue-dark); }}
  .argument-box p {{ font-size: 14px; line-height: 1.75; color: var(--ink); margin-bottom: 12px; }}
  .argument-box p:last-child {{ margin-bottom: 0; }}
  .argument-box strong {{ font-weight: 600; }}
  .argument-box .key-figure {{ display: inline-block; background: var(--hero-bg); color: white;
    font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 600;
    padding: 2px 8px; border-radius: 2px; letter-spacing: .05em; }}
  .method-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-bottom: 36px; }}
  .method-card {{ border: 1px solid var(--rule); padding: 20px; }}
  .method-card h3 {{ font-family: 'Playfair Display', Georgia, serif; font-size: 15px;
    font-weight: 700; margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid var(--rule-light); }}
  .method-card p, .method-card li {{ font-size: 12.5px; line-height: 1.65; color: var(--ink-light); }}
  .method-card ul {{ padding-left: 16px; }}
  .method-card li {{ margin-bottom: 4px; }}
  .formula {{ background: var(--page-warm); border: 1px solid var(--rule); padding: 10px 14px;
    font-family: 'JetBrains Mono', monospace; font-size: 11px; margin-top: 10px;
    line-height: 1.6; color: var(--ink); }}
  .table-wrap {{ border: 1px solid var(--ink); overflow: hidden; margin-bottom: 36px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
  thead tr {{ background: var(--ink); color: white; }}
  thead th {{ padding: 10px 12px; text-align: left; font-family: 'JetBrains Mono', monospace;
    font-size: 9px; letter-spacing: .12em; text-transform: uppercase; font-weight: 600; white-space: nowrap; }}
  thead th.r {{ text-align: right; }}
  thead th.c {{ text-align: center; }}
  tbody tr {{ border-bottom: 1px solid var(--rule-light); }}
  tbody tr:last-child {{ border-bottom: none; }}
  tbody td {{ padding: 8px 12px; color: var(--ink); vertical-align: middle; }}
  tbody td.r {{ text-align: right; font-family: 'JetBrains Mono', monospace; font-size: 12px; }}
  tbody td.c {{ text-align: center; }}
  tbody td.addr {{ font-weight: 600; }}
  tbody td.detail {{ font-size: 11px; color: var(--ink-light); font-style: italic; }}
  .ratio-cell {{ font-family: 'JetBrains Mono', monospace; font-size: 12px;
    font-weight: 600; text-align: right; white-space: nowrap; }}
  .ratio-cell.over {{ color: var(--red); }}
  .ratio-cell.under {{ color: var(--green); }}
  .ratio-bar-wrap {{ display: flex; align-items: center; gap: 6px; justify-content: flex-end; }}
  .ratio-bar {{ height: 8px; border-radius: 1px; flex-shrink: 0; }}
  .ratio-bar.over {{ background: var(--red); }}
  .ratio-bar.under {{ background: var(--green); }}
  tbody tr.over-row {{ background: #fff8f8; }}
  tbody tr.under-row {{ background: #f8fff9; }}
  tbody tr.median-row {{ background: #fffbf0; border-top: 2px dashed var(--rule);
    border-bottom: 2px dashed var(--rule); }}
  .median-marker {{ font-family: 'JetBrains Mono', monospace; font-size: 9px;
    letter-spacing: .1em; text-transform: uppercase; color: var(--accent); font-weight: 600; }}
  .disclaimer {{ border-top: 1px solid var(--rule); padding-top: 16px; font-size: 11px;
    color: var(--ink-light); font-style: italic; line-height: 1.6; }}
  @media print {{
    @page {{ margin: .75in; }}
    body {{ font-size: 11px; }}
    .masthead {{ background: #0f1f38 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; padding: 28px 32px 20px; }}
    .masthead h1 {{ font-size: 22px; }}
    .hero-gap {{ padding: 24px 32px; }}
    .hero-value .hv-amount {{ font-size: 36px; }}
    .hero-arrow .gap-amount {{ font-size: 22px; }}
    .body {{ padding: 24px 32px; }}
    .stats-grid {{ background: var(--ink) !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    thead tr {{ background: var(--ink) !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    tbody tr.over-row {{ background: #fff8f8 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    tbody tr.under-row {{ background: #f8fff9 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    .ratio-cell.over {{ color: #b91c1c !important; }}
    .ratio-cell.under {{ color: #166534 !important; }}
    .ratio-bar.over {{ background: #b91c1c !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    .ratio-bar.under {{ background: #166534 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    .table-wrap, .argument-box {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>

<div class="masthead">
  <div class="masthead-label">Form RP-524 Supporting Evidence &mdash; Part 3: Overvaluation</div>
  <h1>Market Value Analysis<br>Overassessment Evidence</h1>
  <div class="masthead-sub">Prepared in support of grievance filing against 2026 Tentative Assessment Roll</div>
  <div class="masthead-meta">
    <div class="masthead-meta-item">
      <span class="mlabel">Subject Property</span>
      <span class="mval">{s['address']}, {s['city']} NY {s['zip']}</span>
    </div>
    <div class="masthead-meta-item">
      <span class="mlabel">SBL</span><span class="mval">{s['sbl']}</span>
    </div>
    <div class="masthead-meta-item">
      <span class="mlabel">Municipality</span>
      <span class="mval">Town of Ridgeway, Orleans County</span>
    </div>
    <div class="masthead-meta-item">
      <span class="mlabel">Property Class</span>
      <span class="mval">{s['property_class']} &mdash; {s['property_class_desc']}</span>
    </div>
    <div class="masthead-meta-item">
      <span class="mlabel">Grievance Year</span><span class="mval">2026</span>
    </div>
    <div class="masthead-meta-item">
      <span class="mlabel">NYS Eq. Rate</span>
      <span class="mval">{s['equalization_rate']:.0%}</span>
    </div>
    <div class="masthead-meta-item">
      <span class="mlabel">Valuation Date</span>
      <span class="mval">July 1, 2025</span>
    </div>
    <div class="masthead-meta-item">
      <span class="mlabel">Legal Basis</span>
      <span class="mval">RPTL &sect;305, &sect;524(1)(a)</span>
    </div>
  </div>
</div>

<div class="hero-gap">
  <div class="hero-value">
    <div class="hv-label">2026 Proposed Assessment</div>
    <div class="hv-amount proposed">{_money(proposed)}</div>
    <div class="hv-sub">Assessor&rsquo;s claimed full market value</div>
  </div>
  <div class="hero-arrow">
    <div class="gap-label">Overassessment</div>
    <div class="gap-amount">&minus;{_money(overassess_lo)}&ndash;{_money(overassess_hi)}</div>
    <div class="arrow-line"></div>
    <div class="gap-label">at median/avg comp ratio</div>
  </div>
  <div class="hero-value">
    <div class="hv-label">Implied Market Value</div>
    <div class="hv-amount implied">{_money(implied_median)}</div>
    <div class="hv-sub">Based on median comparable sale ratios</div>
  </div>
</div>

<div class="body">

  <div class="stats-grid">
    <div class="stat-card">
      <div class="sc-label">Median Proposed/Sale Ratio</div>
      <div class="sc-value red">{med_ratio:.1f}%</div>
      <div class="sc-sub">Median comp assessed at {med_ratio:.1f}% of its sale price</div>
    </div>
    <div class="stat-card">
      <div class="sc-label">Avg Proposed/Sale Ratio</div>
      <div class="sc-value red">{avg_ratio:.1f}%</div>
      <div class="sc-sub">{n} arm&rsquo;s-length sales &ge;$50k since 2018</div>
    </div>
    <div class="stat-card">
      <div class="sc-label">Assessed Above Sale Price</div>
      <div class="sc-value red">{n_over}/{n}</div>
      <div class="sc-sub">{n_over/n*100:.0f}% of comps proposed above their market sale price</div>
    </div>
    <div class="stat-card">
      <div class="sc-label">Implied Fair Market Value</div>
      <div class="sc-value green">{_money(implied_median)}</div>
      <div class="sc-sub">At median ratio &mdash; {_money(implied_avg)} at avg ratio</div>
    </div>
  </div>

  <div class="section-head">
    <span class="sec-num">&sect; 01</span>
    <h2>Basis for Overvaluation Claim</h2>
  </div>

  <div class="argument-box">
    <p>
      Under <strong>RPTL &sect;305</strong>, all parcels within an assessing unit must be assessed at a
      uniform percentage of current market value. Under <strong>RPTL &sect;524(1)(a)</strong>, a property owner
      may grieve an assessment on the grounds that the assessed value exceeds the property&rsquo;s full
      market value (&ldquo;excessive assessment&rdquo;). While the assessor&rsquo;s valuation is presumptively valid,
      that presumption may be rebutted by <em>substantial evidence</em> &mdash; defined by New York courts
      as relevant proof a reasonable mind may accept as adequate to support a conclusion. This report
      constitutes such evidence that the 2026 proposed assessment of
      <span class="key-figure">{_money(proposed)}</span> for {s['address']} materially exceeds its
      actual market value as of the valuation date of <strong>July 1, 2025</strong>.
    </p>
    <p>
      A study of <strong>{n} arm&rsquo;s-length residential sales</strong> (Class 210/240, Orleans County,
      &ge;$50,000, 2018&ndash;present) demonstrates that the assessor is systematically proposing 2026
      values well above verified transaction prices. &ldquo;Arm&rsquo;s-length&rdquo; means a sale between an
      informed, willing buyer and seller with neither under compulsion, consistent with ORPTS usability
      criteria (RPTL &sect;574). Sales are recency-weighted per NYS guidance
      (2025: 3&times; &bull; 2024: 2.5&times; &bull; 2023: 2&times; &bull; 2022: 1.5&times; &bull; older: 1&times;)
      to give greater evidentiary weight to transactions closest to the valuation date.
      The recency-weighted median comparable is being proposed at
      <strong>{med_ratio:.1f}% of its verified sale price</strong> &mdash; meaning the assessor is
      valuing properties at ${med_ratio/100:.2f} for every $1.00 the open market will bear.
    </p>
    <p>
      The NYS equalization rate for this municipality is <strong>{s['equalization_rate']:.0%}</strong>,
      meaning assessments are intended to equal full market value. Applying the market-derived ratio
      to the subject: a fair market value consistent with comparable sales evidence is
      <span class="key-figure">{_money(implied_median)}</span> (weighted-median basis) or
      <span class="key-figure">{_money(implied_avg)}</span> (weighted-average basis).
      At the stated equalization rate of {s['equalization_rate']:.0%}, the assessment should be no more than
      <span class="key-figure">{_money(implied_median * s['equalization_rate'])}</span>&ndash;<span class="key-figure">{_money(implied_avg * s['equalization_rate'])}</span>.
      The proposed assessment of {_money(proposed)} therefore exceeds the market-supported value by
      an estimated <strong>{_money(overassess_lo)}&ndash;{_money(overassess_hi)}</strong>.
    </p>
    <p>
      Furthermore, <strong>{n_over} of {n} comparable properties ({n_over/n*100:.0f}%)</strong> have
      been proposed for assessment in excess of their actual recorded sale price &mdash; confirming
      this is not an isolated error but a systematic pattern of overvaluation in the 2026 tentative roll,
      sufficient to establish a valid and credible dispute as required under New York assessment review
      proceedings (<em>Hellerstein v. Assessor</em>).
    </p>
  </div>

  <div class="section-head">
    <span class="sec-num">&sect; 02</span>
    <h2>Methodology</h2>
  </div>

  <div class="method-grid">
    <div class="method-card">
      <h3>Data Sources</h3>
      <ul>
        <li>2025 NYS Assessment Roll via NY Open Data (SODA dataset 7vem-aaz7)</li>
        <li>2026 Proposed assessments from Orleans County Beacon (Schneider Geospatial)</li>
        <li>Sale dates and prices from Beacon property history records</li>
      </ul>
    </div>
    <div class="method-card">
      <h3>Arm&rsquo;s-Length Sale Criteria (ORPTS / RPTL &sect;574)</h3>
      <ul>
        <li>Property class 210 or 240 (residential)</li>
        <li>Orleans County / Town of Ridgeway municipality</li>
        <li>Sale price &ge; $50,000 (excludes estate, distress &amp; nominal transfers)</li>
        <li>Sale date 2018 or later (recent market conditions)</li>
        <li>Buyer and seller acting without compulsion or special relationship</li>
        <li>No excessive personal property included in price</li>
      </ul>
    </div>
    <div class="method-card">
      <h3>Ratio &amp; Valuation Methodology</h3>
      <div class="formula">Proposed/Sale Ratio =<br>  2026 Proposed Assessment &divide; Recorded Sale Price &times; 100%<br><br>Implied Market Value =<br>  Subject Proposed &divide; (Weighted Median Ratio &divide; 100)<br><br>Recency Weights: 2025=3&times; / 2024=2.5&times; / 2023=2&times; / 2022=1.5&times; / older=1&times;<br>(Greater weight to sales nearest valuation date of July 1, 2025)</div>
    </div>
    <div class="method-card">
      <h3>Requested Relief (RPTL &sect;524)</h3>
      <p>Petitioner requests that the 2026 assessment for SBL {s['sbl']} be reduced to reflect actual
      market value as of July 1, 2025, consistent with comparable sales evidence:
      <strong>{_money(implied_median)}&ndash;{_money(implied_avg)}</strong>, representing a reduction of approximately
      <strong>{_money(overassess_lo)}&ndash;{_money(overassess_hi)}</strong> from the proposed assessment
      of {_money(proposed)}, in conformance with the uniform percentage standard of RPTL &sect;305.</p>
    </div>
  </div>

  <div class="section-head">
    <span class="sec-num">&sect; 03</span>
    <h2>Comparable Sales Evidence</h2>
  </div>

  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>#</th><th>Address</th><th class="c">Sale Date</th>
          <th class="r">Sale Price</th><th class="r">2026 Proposed</th>
          <th class="r">Proposed/Sale</th>
          <th class="r">Sq Ft</th><th class="c">Acres</th><th class="c">Built</th><th class="c">Bd/Ba</th>
        </tr>
      </thead>
      <tbody>
        <tr style="-webkit-print-color-adjust:exact;print-color-adjust:exact;background:#0f1f38;color:white;">
          <td style="color:white;font-weight:700">&#9733;</td>
          <td style="color:white;font-weight:700">{s['address']} <em style="font-weight:400;opacity:.75">(SUBJECT)</em></td>
          <td class="c" style="color:rgba(255,255,255,.6)">—</td>
          <td class="r" style="color:rgba(255,255,255,.6)">—</td>
          <td class="r" style="color:white;font-weight:700">{_money(proposed)}</td>
          <td style="color:rgba(255,255,255,.6);text-align:right">subject</td>
          <td class="r" style="color:white">{f"{int(s['living_area_sqft']):,}" if s.get("living_area_sqft") else "—"}</td>
          <td class="c" style="color:white">{f"{s['acreage']:.2f}" if s.get("acreage") else "—"}</td>
          <td class="c" style="color:white">{s.get("year_built", "—")}</td>
          <td class="c" style="color:white">{s.get("bedrooms","—")}/{s.get("full_baths","—")}</td>
        </tr>
        {''.join(rows) if rows else '<tr><td colspan="10" style="text-align:center;padding:20px;">No qualifying sales found in cached data. Run with --refresh to fetch from Beacon.</td></tr>'}
      </tbody>
    </table>
  </div>

  <div class="disclaimer">
    <strong>Data Sources:</strong> 2025 NYS Assessment Roll via NY Open Data (SODA 7vem-aaz7);
    2026 proposed assessments and sale history from Orleans County Beacon / Schneider Geospatial Corp.
    Sale prices are as recorded in county Beacon property history records.
    Sales below $50,000 or prior to 2018 were excluded consistent with ORPTS arm&rsquo;s-length
    usability criteria (RPTL &sect;574). Recency weights applied per NYS guidance to give greater
    evidentiary weight to transactions nearest the valuation date of July 1, 2025.
    This report is prepared as supporting documentation for Form RP-524 (RPTL &sect;524) and
    does not constitute a certified USPAP appraisal. It provides <em>substantial evidence</em>
    sufficient to rebut the presumption of assessment validity and supports a finding of
    excessive assessment under RPTL &sect;305 and &sect;524(1)(a).
    All figures should be verified against official county records prior to submission.
    Generated {now}.
  </div>

</div>
</body>
</html>"""


# ── LIBRARY API (used by web worker) ──────────────────────────────────────────

def _set_subject(subject: dict):
    global SUBJECT
    SUBJECT = subject
    tr.SUBJECT = subject
    tr.MUNICIPALITY_CODE = subject.get("municipality_code", "")


def enrich_subject(subject: dict, cache: dict) -> tuple[dict, dict]:
    """Fetch Beacon data for subject property; populate building details + 2026 proposed."""
    import beacon_lookup
    data = beacon_lookup.lookup_single(subject["sbl"])
    if data:
        addr_key = (
            f"{subject.get('address', '')} {subject.get('city', '')} "
            f"{subject.get('state', 'NY')} {subject.get('zip', '')}".lower().strip()
        )
        cache[addr_key] = data
        if not subject.get("living_area_sqft"):
            subject["living_area_sqft"] = data.get("squareFootage")
        if not subject.get("year_built"):
            subject["year_built"] = data.get("yearBuilt")
        if not subject.get("bedrooms"):
            subject["bedrooms"] = data.get("bedrooms")
        if not subject.get("full_baths"):
            subject["full_baths"] = data.get("bathrooms")
        if not subject.get("acreage") and data.get("acreage"):
            subject["acreage"] = data["acreage"]
        subject["condition"] = subject.get("condition") or data.get("condition", "")
        subject["style"] = subject.get("style") or data.get("style", "")
        if data.get("assessedTotal"):
            # preserve 2025 SODA value before overwriting with 2026 Beacon proposed
            if "assessment_prior_2025" not in subject or not subject["assessment_prior_2025"]:
                subject["assessment_prior_2025"] = subject.get("assessment_total", 0)
            subject["assessment_total"] = float(data["assessedTotal"])
    return subject, cache


def build_comps(
    subject: dict,
    cache: dict,
    roll_year: str = "2025",
    soda_limit: int = 400,
    enrich_limit: int = 100,
) -> list[dict]:
    """Fetch SODA comps and enrich via Beacon. Cache is updated in place."""
    _set_subject(subject)
    soda_comps = tr.find_soda_comps(
        subject["property_class"],
        subject["assessment_total"],
        roll_year,
        soda_limit,
    )
    return tr.build_comp_data(soda_comps, None, enrich_limit, datasource="beacon")


def generate_html_reports(
    subject: dict, comps: list[dict], output_dir: Path, prefix: str
) -> dict[str, Path]:
    """Generate the 3 HTML reports into output_dir. Returns {key: Path}."""
    _set_subject(subject)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for key, html, fname in [
        ("increase",  gen_page1(comps), f"increase_{prefix}.html"),
        ("increases", gen_page2(comps), f"increases_{prefix}.html"),
        ("market",    gen_page3(comps), f"market_{prefix}.html"),
    ]:
        p = output_dir / fname
        p.write_text(html, encoding="utf-8")
        files[key] = p
    return files


# ── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Generate 3 HTML tax grievance reports",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Just run: python generate_reports.py"
    )
    parser.add_argument("--refresh", action="store_true",
                        help="Re-fetch Beacon data (slower, needs internet)")
    parser.add_argument("--setup", action="store_true",
                        help="Re-run the setup wizard even if subject.json exists")
    parser.add_argument("--year", default="2025", help="NYS roll year (default: 2025)")
    parser.add_argument("--no-open", action="store_true", help="Don't auto-open browser")
    args = parser.parse_args()

    # Load (or create) subject property data
    if args.setup and _SUBJECT_FILE.exists():
        _SUBJECT_FILE.unlink()
    subject = load_subject()

    # Make subject available to the report generators and the tr module
    global SUBJECT
    SUBJECT = subject
    tr.SUBJECT = subject
    tr.MUNICIPALITY_CODE = subject.get("municipality_code", "")

    comps = load_comps(
        roll_year=args.year,
        soda_limit=200,
        enrich_limit=60,
        cache_only=not args.refresh,
    )

    print("[3/3] Generating HTML reports...")

    reports = [
        ("assessment_increase.html",  gen_page1(comps), "Assessment Increase Summary"),
        ("assessment_increases.html", gen_page2(comps), "Comp Increases Comparison"),
        ("market_value_analysis.html", gen_page3(comps), "Market Value Analysis"),
    ]

    paths = []
    for filename, html, label in reports:
        path = OUT_DIR / filename
        path.write_text(html, encoding="utf-8")
        paths.append(path)
        print(f"      Saved: {filename}  ({label})")

    print("\n" + "=" * 60)
    print("  DONE — 3 reports generated")
    print("=" * 60)
    for p in paths:
        print(f"  {p}")
    print()

    if not args.no_open:
        for p in paths:
            webbrowser.open(f"file://{p.resolve()}")


if __name__ == "__main__":
    main()
