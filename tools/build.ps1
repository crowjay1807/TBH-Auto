param([string]$Python = "python")
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
& $Python -m tbh_v1_1.test_routing
if ($LASTEXITCODE) { throw 'Routing tests failed' }
& $Python -m tbh_v1_1.test_farm
if ($LASTEXITCODE) { throw 'Farm tests failed' }
& $Python -m unittest discover -s tbh_v1_1 -p test_updates.py -v
if ($LASTEXITCODE) { throw 'Update tests failed' }
& $Python -m PyInstaller --noconfirm --onefile --windowed --noupx --name TBH_Auto --specpath build --add-data "$PWD/templates;templates" "$PWD/tbh_auto_v1_1.py"
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
$app = (Resolve-Path 'dist/TBH_Auto.exe').Path
$test = Start-Process -FilePath $app -ArgumentList '--self-test' -WorkingDirectory $env:TEMP -WindowStyle Hidden -PassThru
if (!$test.WaitForExit(180000) -or $test.ExitCode -ne 0) { throw 'Packaged app self-test failed' }
$hash = (Get-FileHash -LiteralPath $app -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  TBH_Auto.exe" | Set-Content -Encoding ascii dist/SHA256SUMS.txt
