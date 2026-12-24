# Asztali ikon es automatikus inditas keszenletben (hogy az iPad el tudja inditani)
$ErrorActionPreference = "Stop"
$mappa = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $mappa "kornyezet\Scripts\pythonw.exe"
$sh = New-Object -ComObject WScript.Shell
function Ikon($hova, $param) {
  $l = $sh.CreateShortcut((Join-Path $hova "Darts szamlalo.lnk"))
  $l.TargetPath = $exe
  $l.Arguments = $param
  $l.WorkingDirectory = $mappa
  $l.IconLocation = (Join-Path $mappa "darts.ico") + ",0"
  $l.Save()
}
Ikon ([Environment]::GetFolderPath("Desktop")) "start.py"
Ikon ([Environment]::GetFolderPath("Startup")) "start.py --hatter"
$f = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Darts frissites.lnk"))
$f.TargetPath = Join-Path $mappa "FRISSITES.bat"
$f.WorkingDirectory = $mappa
$f.IconLocation = (Join-Path $mappa "darts.ico") + ",0"
$f.Save()
Write-Host "  Kesz az asztali ikon: Darts szamlalo es Darts frissites"
