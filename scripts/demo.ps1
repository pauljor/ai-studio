# Run the whole pipeline with placeholder (mock) generation and a real FFmpeg render.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = '.\.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Run .\scripts\setup.ps1 first' }
& $python -m ai_video_studio create --topic 'The History of Artificial Intelligence' --preset demo --run
exit $LASTEXITCODE
