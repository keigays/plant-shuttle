# Known offline suites only, each once. Run from repository root.
param([string]$Python = (Join-Path $env:USERPROFILE 'anaconda3\envs\plant-shuttle\python.exe'))
$ErrorActionPreference = 'Stop'
$head = git rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'Cannot identify test commit' }
$dirty = git status --porcelain
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Test only a clean committed worktree' }
& (Join-Path $PSScriptRoot 'run_t08_mock.ps1') -Python $Python
Write-Host 'Suite: test_t09_offline_adapter.py'
& $Python -m unittest discover -s tests -p test_t09_offline_adapter.py -v
$code = $LASTEXITCODE
Write-Host "ExitCode: $code"
if ($code -ne 0) { throw 'T09 offline suite failed' }
$endHead = git rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $endHead -ne $head) { throw 'HEAD changed during tests' }
$dirty = git status --porcelain
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Worktree changed during tests' }
Write-Host "All 14 suites passed once; HEAD: $head"
