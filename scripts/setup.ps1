# Create the virtual environment and install the studio with its development tools.
# Run from the repository root:  .\scripts\setup.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 is required: winget install Python.Python.3.12' }
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
& .\.venv\Scripts\python.exe -m ai_video_studio init
& .\.venv\Scripts\python.exe -m ai_video_studio doctor
