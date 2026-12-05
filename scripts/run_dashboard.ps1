# Starts the Streamlit dashboard on http://localhost:8501. Start the API first (scripts/run_api.ps1).
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONPATH = $root
python -m uv run streamlit run dashboard/app.py
