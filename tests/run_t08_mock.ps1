# Run from the repository root. Explicitly select the existing plant-shuttle interpreter.
param([string]$Python = (Join-Path $env:USERPROFILE 'anaconda3\envs\plant-shuttle\python.exe'))
$ErrorActionPreference = 'Stop'
$head = git rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'Cannot identify test commit' }
$dirty = git status --porcelain
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Test only a clean committed worktree' }
Write-Host "HEAD: $head"
& $Python -c "import sys; from pathlib import Path; print(sys.executable); print(sys.version); sys.exit(sys.version_info[:3] != (3,14,10) or Path(sys.prefix).name != 'plant-shuttle')"
if ($LASTEXITCODE -ne 0) { throw 'Expected plant-shuttle Python 3.14.10' }

$all = @('arm_manager','pollination','arm_communication','motion_interlock','safety_manager','arm_controller_integration','t06_close','arm_controller','t06_standby_evidence','arm_models','mock_communication','workspace','t05_review_regressions')
foreach ($suite in $all) {
    $file = "test_$suite.py"
    if (!(Test-Path -LiteralPath (Join-Path 'tests' $file))) { throw "Missing $file" }
    Write-Host "Suite: $file"
    & $Python -m unittest discover -s tests -p $file
    $code = $LASTEXITCODE
    Write-Host "ExitCode: $code"
    if ($code -ne 0) { throw "$file failed" }
}
$endHead = git rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $endHead -ne $head) { throw 'HEAD changed during tests' }
$dirty = git status --porcelain
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Worktree changed during tests' }
Write-Host "All 13 suites passed once; HEAD: $head"
