# Run from the repository root in the existing Windows Anaconda environment.
$ErrorActionPreference = 'Stop'
$py = Join-Path $env:USERPROFILE 'anaconda3\envs\plant-shuttle\python.exe'
git rev-parse HEAD
git status --short
& $py -c "import sys; print(sys.executable); print(sys.version); sys.exit(sys.version_info[:3] != (3, 14, 10))"
if ($LASTEXITCODE -ne 0) { throw 'Expected plant-shuttle Python 3.14.10' }

$repeat = @('arm_manager','pollination','arm_communication','motion_interlock','safety_manager','arm_controller_integration','t06_close')
$all = $repeat + @('arm_controller','t06_standby_evidence','arm_models','mock_communication','workspace','t05_review_regressions')
foreach ($round in 0..3) {
    $suites = if ($round -eq 0) { $all } else { $repeat }
    foreach ($suite in $suites) {
        $file = "test_$suite.py"
        if (!(Test-Path -LiteralPath (Join-Path 'tests' $file))) { throw "Missing $file" }
        Write-Host "Round $round - $file"
        & $py -m unittest discover -s tests -p $file -v
        $code = $LASTEXITCODE
        Write-Host "ExitCode: $code"
        if ($code -ne 0) { throw "$file failed" }
    }
}
