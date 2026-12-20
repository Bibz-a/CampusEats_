# Starts CampusEats connected to the PostgreSQL "campus_food" database (the one you see in pgAdmin).
#
#   .\start_demo.ps1          start the app (keeps the data that is already there)
#   .\start_demo.ps1 -Reset   wipe campus_food, load fresh demo data plus sample orders, then start
#
# It asks for your PostgreSQL password each time. Nothing is saved to disk.

param([switch]$Reset)

Set-Location $PSScriptRoot

$secure = Read-Host "PostgreSQL password for user 'postgres'" -AsSecureString
$plain  = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
            [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
$env:DATABASE_URL = "postgresql://postgres:" + [uri]::EscapeDataString($plain) + "@localhost:5432/campus_food"
$plain = $null

$flask = ".\.venv\Scripts\flask.exe"
$python = ".\.venv\Scripts\python.exe"

& $flask --app backend/wsgi init-db
if ($LASTEXITCODE -ne 0) {
    Write-Host "`nCould not connect to PostgreSQL. Check the password, and that PostgreSQL is running." -ForegroundColor Red
    exit 1
}

if ($Reset) {
    & $flask --app backend/wsgi reset-demo --yes
    & $flask --app backend/wsgi seed-sample
}

Write-Host "`nUsing PostgreSQL database campus_food. Open http://localhost:5000  (Ctrl+C to stop)`n" -ForegroundColor Green
& $python backend\run.py
