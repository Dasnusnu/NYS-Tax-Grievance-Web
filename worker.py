#!/usr/bin/env python3
"""Background job runner: SODA lookup → Beacon scrape → HTML reports → PDFs."""

import json
import os
import threading
import traceback
from pathlib import Path

import pdf_utils
import setup_subject
import generate_reports


def _update(jobs, lock, job_id, *, status=None, progress=None, message=None, files=None):
    with lock:
        job = jobs[job_id]
        if status is not None:
            job["status"] = status
        if progress is not None:
            job["progress"] = progress
        if message is not None:
            job["message"] = message
        if files is not None:
            job["files"].update(files)


def run_job(job_id, sbl, municipality_code, cache_file, output_dir, jobs, lock):
    try:
        up = lambda **kw: _update(jobs, lock, job_id, **kw)

        # ── 1. SODA lookup ──────────────────────────────────────────────────
        up(status="running", progress=5, message="Looking up property in NYS assessment roll…")
        roll_year = os.environ.get("ROLL_YEAR", "2025")
        subject = setup_subject.build_subject(sbl, roll_year=roll_year, municipality_code=municipality_code)
        if not subject:
            up(status="error", message=f"SBL '{sbl}' not found in municipality {municipality_code}.")
            return

        up(progress=20, message=f"Found: {subject.get('address', sbl)} — fetching building details from Beacon…")

        # ── 2. Beacon enrichment (slow) ─────────────────────────────────────
        cache = {}
        if cache_file.exists():
            try:
                cache = json.loads(cache_file.read_text())
            except Exception:
                pass

        subject, cache = generate_reports.enrich_subject(subject, cache)
        cache_file.write_text(json.dumps(cache, indent=2))

        up(progress=45, message="Finding comparable properties…")

        # ── 3. Build comps ──────────────────────────────────────────────────
        comps = generate_reports.build_comps(subject, cache, roll_year=roll_year)
        cache_file.write_text(json.dumps(cache, indent=2))

        up(progress=70, message="Generating HTML reports…")

        # ── 4. Generate HTML ────────────────────────────────────────────────
        safe_sbl = sbl.replace(".", "_").replace("-", "_").replace("/", "_")
        html_files = generate_reports.generate_html_reports(subject, comps, output_dir, safe_sbl)

        up(progress=82, message="Converting reports to PDF…")

        # ── 5. HTML → PDF ───────────────────────────────────────────────────
        pdf_files = {}
        for key, html_path in html_files.items():
            pdf_path = output_dir / f"{key}_{safe_sbl}.pdf"
            pdf_utils.html_to_pdf(html_path, pdf_path)
            pdf_files[key] = str(pdf_path)

        up(status="done", progress=100, message="Reports ready.", files=pdf_files)

    except Exception:
        _update(jobs, lock, job_id, status="error", message=traceback.format_exc())
