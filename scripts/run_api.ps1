# Start the API (single worker; SQLite-friendly). Usage: .\scripts\run_api.ps1
python -m uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000
