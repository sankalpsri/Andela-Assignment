# Runs every quality gate (AGENTS.md section 14) and stops at the first failure.
# Usage: .\scripts\check.ps1
# Native tools report through exit codes ($LASTEXITCODE); stderr text such as warnings is not a failure.
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$gates = @(
    @("ruff lint", "python -m uv run ruff check ."),
    @("ruff format", "python -m uv run ruff format --check ."),
    @("mypy", "python -m uv run mypy app scripts dashboard tests"),
    @("bandit", "python -m uv run bandit -q -c pyproject.toml -r app scripts dashboard"),
    @("pip-audit", "python -m uv run pip-audit"),
    @("secrets", "git ls-files -z | python -m uv run python scripts/scan_secrets.py"),
    @("pytest + coverage", "python -m uv run pytest --cov")
)
foreach ($gate in $gates) {
    Write-Host "==> $($gate[0])" -ForegroundColor Cyan
    cmd /c $gate[1]
    if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: $($gate[0])" -ForegroundColor Red; exit $LASTEXITCODE }
}
Write-Host "All quality gates passed." -ForegroundColor Green
