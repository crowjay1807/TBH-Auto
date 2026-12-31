param([string]$Python = "python", [string]$OutputDir = "dist")
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
& $Python -m tbh_v1_1.test_calibration
if ($LASTEXITCODE) { throw 'Calibration and sorting tests failed' }
& $Python -m tbh_v1_1.test_wiki
if ($LASTEXITCODE) { throw 'Wiki tests failed' }
& $Python -m tbh_v1_1.test_routing
if ($LASTEXITCODE) { throw 'Routing tests failed' }
& $Python -m tbh_v1_1.test_farm
if ($LASTEXITCODE) { throw 'Farm tests failed' }
if (Test-Path tbh_v1_1/test_portal.py) {
    & $Python -m tbh_v1_1.test_portal
    if ($LASTEXITCODE) { throw 'Portal tests failed' }
}
& $Python -m unittest discover -s tbh_v1_1 -p test_updates.py -v
if ($LASTEXITCODE) { throw 'Update tests failed' }
& $Python -m PyInstaller --noconfirm --distpath $OutputDir --onefile --windowed --noupx --icon "$PWD/templates/tbh.ico" --name TBH_Auto --specpath build --add-data "$PWD/templates;templates" "$PWD/tbh_auto_v1_1.py"
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
$app = (Resolve-Path (Join-Path $OutputDir 'TBH_Auto.exe')).Path
$test = Start-Process -FilePath $app -ArgumentList '--self-test' -WorkingDirectory $env:TEMP -WindowStyle Hidden -PassThru
if (!$test.WaitForExit(180000) -or $test.ExitCode -ne 0) { throw 'Packaged app self-test failed' }
$hash = (Get-FileHash -LiteralPath $app -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  TBH_Auto.exe" | Set-Content -Encoding ascii (Join-Path $OutputDir 'SHA256SUMS.txt')
