# Letolti es telepiti a legfrissebb valtozatot. Az adatok mappa (beallitasok, jatekosok, meccsek) megmarad.
param([switch]$Csendes, [switch]$Hatter)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$url = "https://codeload.github.com/davidmeszlenyi-arch/darts-szamlalo/zip/refs/heads/main"
$mappa = Split-Path -Parent $MyInvocation.MyCommand.Path
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("darts_" + [Guid]::NewGuid().ToString("N"))
$log = Join-Path $mappa "adatok\frissites.txt"
try {
  New-Item -ItemType Directory -Force -Path $tmp, (Join-Path $mappa "adatok") | Out-Null
  Write-Host "Letoltes..."
  Invoke-WebRequest -Uri $url -OutFile "$tmp\uj.zip" -UseBasicParsing
  Expand-Archive -LiteralPath "$tmp\uj.zip" -DestinationPath "$tmp\uj"
  $uj = (Get-ChildItem "$tmp\uj" -Directory | Select-Object -First 1).FullName
  if (-not (Test-Path (Join-Path $uj "start.py")) -or -not (Test-Path (Join-Path $uj "app\main.py"))) { throw "Hibas a letoltott csomag." }
  $regi = Join-Path $mappa "requirements.txt"
  $csomagok = -not (Test-Path $regi) -or (Get-Content $regi -Raw) -ne (Get-Content (Join-Path $uj "requirements.txt") -Raw)
  Write-Host "Telepites..."
  try { Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8080/api/leallit" -TimeoutSec 15 | Out-Null } catch { }
  Start-Sleep 2
  Copy-Item -Path (Join-Path $uj "*") -Destination $mappa -Recurse -Force
  $py = Join-Path $mappa "kornyezet\Scripts\python.exe"
  if ($csomagok -and (Test-Path $py)) { & $py -m pip install --disable-pip-version-check -r $regi }
  "Sikeres frissites: $(Get-Date)" | Out-File $log -Encoding utf8
} catch {
  "Sikertelen frissites: $(Get-Date) $_" | Out-File $log -Encoding utf8
  Write-Host "Nem sikerult: $_" -ForegroundColor Red
  if (-not $Csendes) { Read-Host "Enter a bezarashoz"; exit 1 }
}
if ($Csendes) {      # a programbol inditva: mindenkepp induljon ujra
  $par = if ($Hatter) { @("start.py", "--hatter") } else { @("start.py", "--no-browser") }
  Start-Process -FilePath (Join-Path $mappa "kornyezet\Scripts\pythonw.exe") -ArgumentList $par -WorkingDirectory $mappa
}
