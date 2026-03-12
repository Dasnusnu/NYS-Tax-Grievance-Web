# Tax Assessment Inequality Tool — Project Plan

## Project Goal

Create a CLI tool/script to programmatically identify "Inequality of Assessment" for properties in the Town of Ridgeway and Village of Medina (Orleans County, NY). The tool will compare a "Subject Property" against the 2026 Tentative Assessment Roll to find lower-assessed comparable properties.

---

## 1. Data Sources & API Endpoints

- **Primary API:** New York State Open Data (Socrata SODA API)
- **Dataset ID:** `7vem-aaz7` (Property Assessment Data from Local Assessment Rolls)
- **Target SWIS Codes:**
  - `343400` — Town of Ridgeway (Outside Village)
  - `343401` — Village of Medina (Ridgeway portion)
- **Base URL:** `https://data.ny.gov/resource/7vem-aaz7.json`

---

## 2. Comparison Logic (NYS Guidelines)

To meet the "Inequality" or "Excessive" criteria for an appeal, the tool must filter for:

- **Property Class:** Must match the subject (e.g., Code `210` for 1-Family Residential)
- **Uniform Percentage:** Ridgeway typically assesses at 90% (verify via `uniform_percentage` field)
- **Physical Similarities:** Filter by:
  - **Square Footage:** Within ±15%
  - **Year Built:** Within ±10 years
  - **Acreage:** Within ±0.25 acres for village lots; ±1 acre for town lots
  - **Neighborhood Code:** Ideally matching the subject's specific neighborhood string

---

## 3. Required Output Fields for RP-524

For each "Comparable" found, the tool must output:

| Field | Description |
|-------|-------------|
| Print Key (SBL Number) | e.g., 79.11-1-45 |
| Street Address | Physical location |
| Total Assessed Value | The value to be challenged |
| Full Market Value | The town's estimate |
| Calculated Assessment Ratio | Total Assessed Value / Full Market Value |

---

## 4. Key Calculation for the Grievance

The tool should calculate the **Requested Assessment** using:

```
Requested Assessment = Subject Market Value × Town Uniform Percentage
```

---

## 5. Implementation Instructions

- **Filter Logic:** Use `$where` queries in the API call to limit data to Orleans County and the specific SWIS codes to prevent hitting rate limits.
- **Sorting:** Sort results by `total_assessed_val` ascending to identify the most undervalued neighbors first.
- **Update Cycle:** The script should be ready to pull 2026 data as soon as the Tentative Roll is published on **May 1st, 2026**.

---

## 6. Key Insight

> Treat the "Full Market Value" field as the Town's opinion of value, but use the "Total Assessed Value" of neighbors to prove the subject house is being taxed at a higher effective rate than theirs.
