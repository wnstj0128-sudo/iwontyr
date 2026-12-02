$ErrorActionPreference = "Stop"

python -m PyInstaller `
  --onefile `
  --windowed `
  --name IwontYR-Stock-Intelligence `
  app.py

Write-Host "Build complete: dist\IwontYR-Stock-Intelligence.exe"

