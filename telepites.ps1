# Elso telepites vagy frissites egy sorral:
# irm https://raw.githubusercontent.com/davidmeszlenyi-arch/darts-szamlalo/main/telepites.ps1 | iex
$m = Join-Path $HOME "Darts\DartsSzamlalo"
New-Item -ItemType Directory -Force -Path $m | Out-Null
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
Invoke-WebRequest -Uri "https://raw.githubusercontent.com/davidmeszlenyi-arch/darts-szamlalo/main/frissites.ps1" -OutFile "$m\frissites.ps1" -UseBasicParsing
Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" | Where-Object { $_.CommandLine -like '*start.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
powershell -NoProfile -ExecutionPolicy Bypass -File "$m\frissites.ps1"
if ((Test-Path "$m\INDITAS.bat") -and $LASTEXITCODE -ne 1) { & "$m\INDITAS.bat" }
