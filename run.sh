#!/bin/bash
# Run this to generate all 3 tax grievance reports.
# In terminal, type: bash run.sh
cd "$(dirname "$0")"
python3 generate_reports.py
