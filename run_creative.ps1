# run_creative.ps1
# 1-click runner for the creative script

param(
    [string]$VideoName = "Video 06"
)

Write-Host "Starting Discord Chat Simulator: Creative Script..." -ForegroundColor Cyan
Write-Host "Video Project: $VideoName" -ForegroundColor Yellow

# Check for Python
if (-not (Get-Command "python" -ErrorAction SilentlyContinue)) {
    Write-Host "[ERROR] Python is not installed or not in PATH." -ForegroundColor Red
    exit 1
}

# Run the pipeline with project management
python main.py data/input/creative_script.txt --video "$VideoName"

if ($LASTEXITCODE -eq 0) {
    Write-Host "`n✅ Pipeline completed successfully!" -ForegroundColor Green
    Write-Host "Output video can be found in data/videos/$VideoName/output/" -ForegroundColor Yellow
} else {
    Write-Host "`n❌ Pipeline failed with exit code $LASTEXITCODE." -ForegroundColor Red
}

pause
