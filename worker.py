#!/usr/bin/env python3
"""Background job runner: SODA lookup → Beacon scrape → HTML reports → PDFs."""

import json
import threading
import traceback
from pathlib import Path

from filelock import FileLock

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


def _read_cache(cache_file: Path) -> dict:
    if cache_file.exists():
        try:
            return json.loads(cache_file.read_text())
        except Exception:
            pass
    return {}


def _write_cache(cache_file: Path, cache: dict):
    lock_path = cache_file.with_suffix(".lock")
    with FileLock(str(lock_path)):
        # Re-read and merge so concurrent writers don't clobber each other
        existing = _read_cache(cache_file)
        existing.update(cache)
        cache_file.write_text(json.dumps(existing, indent=2))


def run_job(job_id, sbl, municipality_code, roll_year, cache_file, output_dir, jobs, lock, chrome_sem):
    try:
        up = lambda **kw: _update(jobs, lock, job_id, **kw)

        # ── 1. SODA lookup (fast, no Chrome) ───────────────────────────────
        up(status="running", progress=5, message="Looking up property in NYS assessment roll…")
        subject = setup_subject.build_subject(sbl, roll_year=roll_year, municipality_code=municipality_code)
        if not subject:
            up(status="error", message=f"SBL '{sbl}' not found in municipality {municipality_code}.")
            return

        up(progress=15, message=f"Found: {subject.get('address', sbl)} — waiting for Chrome slot…")

        # ── 2–3. Chrome scraping (serialised to max 2 concurrent) ──────────
        with chrome_sem:
            up(progress=20, message=f"Fetching building details from Beacon…")
            cache = _read_cache(cache_file)

            subject, cache = generate_reports.enrich_subject(subject, cache)
            _write_cache(cache_file, cache)

            up(progress=45, message="Finding comparable properties…")
            comps = generate_reports.build_comps(subject, cache, roll_year=roll_year)
            _write_cache(cache_file, cache)

        # ── 4. Generate HTML ────────────────────────────────────────────────
        up(progress=70, message="Generating HTML reports…")
        safe_sbl = sbl.replace(".", "_").replace("-", "_").replace("/", "_")
        html_files = generate_reports.generate_html_reports(subject, comps, output_dir, safe_sbl)

        # ── 5. HTML → PDF ───────────────────────────────────────────────────
        up(progress=82, message="Converting reports to PDF…")
        pdf_files = {}
        for key, html_path in html_files.items():
            pdf_path = output_dir / f"{key}_{safe_sbl}.pdf"
            pdf_utils.html_to_pdf(html_path, pdf_path)
            pdf_files[key] = str(pdf_path)

        up(status="done", progress=100, message="Reports ready.", files=pdf_files)

    except Exception:
        _update(jobs, lock, job_id, status="error", message=traceback.format_exc())
