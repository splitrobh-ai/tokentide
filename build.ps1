# Gera dist\TokenTide.exe (um arquivo so, sem janela de console).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m pip install --upgrade pillow pyinstaller
python -m PyInstaller --noconfirm --onefile --noconsole --name TokenTide tokentide.pyw
Write-Host ""
Write-Host "Pronto: dist\TokenTide.exe" -ForegroundColor Green
