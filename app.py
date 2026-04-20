#!/usr/bin/env python3
"""Flask web server for the NYS Tax Grievance report generator."""

import json
import os
import threading
import time
import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file

import worker

app = Flask(__name__)

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()

CACHE_FILE = Path(os.environ.get("CACHE_FILE", "rentcast_cache.json"))
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "/tmp/reports"))
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Cap concurrent Chrome sessions so two simultaneous users don't OOM the container
CHROME_SEMAPHORE = threading.Semaphore(2)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/generate", methods=["POST"])
def generate():
    data = request.get_json(force=True)
    sbl = (data.get("sbl") or "").strip()
    municipality_code = (data.get("municipality_code") or "").strip()
    roll_year = (data.get("roll_year") or "2025").strip()
    if roll_year not in {"2025", "2026"}:
        roll_year = "2025"

    if not sbl or not municipality_code:
        return jsonify({"error": "SBL and municipality code are required."}), 400

    job_id = str(uuid.uuid4())
    with JOBS_LOCK:
        JOBS[job_id] = {"status": "queued", "progress": 0, "message": "Starting…", "files": {}}

    t = threading.Thread(
        target=worker.run_job,
        args=(job_id, sbl, municipality_code, roll_year, CACHE_FILE, OUTPUT_DIR, JOBS, JOBS_LOCK, CHROME_SEMAPHORE),
        daemon=True,
    )
    t.start()

    return jsonify({"job_id": job_id})


@app.route("/api/status/<job_id>")
def status(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        return jsonify({"error": "Unknown job"}), 404
    return jsonify(job)


REPORT_FILENAMES = {
    "increase":  "Assessment_Increase_Summary.pdf",
    "increases": "Comparable_Properties_Comparison.pdf",
    "market":    "Market_Value_Analysis.pdf",
}

@app.route("/api/download/<job_id>/<report>")
def download(job_id, report):
    if report not in REPORT_FILENAMES:
        return jsonify({"error": "Unknown report"}), 400

    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job or job["status"] != "done":
        return jsonify({"error": "Reports not ready"}), 404

    path = job["files"].get(report)
    if not path or not Path(path).exists():
        return jsonify({"error": "File not found"}), 404

    return send_file(path, as_attachment=True, download_name=REPORT_FILENAMES[report])


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8765))
    app.run(host="0.0.0.0", port=port, debug=False)
