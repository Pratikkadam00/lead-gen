$ErrorActionPreference = "Stop"

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Invoke-Checked {
    param(
        [string]$Label,
        [string]$FilePath,
        [string[]]$Arguments = @()
    )
    Write-Step $Label
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE"
    }
}

function Test-PythonCandidate {
    param(
        [string]$Command,
        [string[]]$Arguments = @()
    )
    try {
        $output = & $Command @Arguments --version 2>&1
        if ($LASTEXITCODE -eq 0 -and $output) {
            return [pscustomobject]@{
                Command = $Command
                Arguments = $Arguments
                Version = ($output | Select-Object -First 1).ToString().Trim()
            }
        }
    } catch {
        return $null
    }
    return $null
}

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot

if (-not (Test-Path "requirements.txt") -or -not (Test-Path "app") -or -not (Test-Path "scripts")) {
    throw "This script must be run from the sales-agent-system project root."
}

Write-Host "Project root: $ProjectRoot"
Write-Host "Keeping .env file. Only .venv will be recreated." -ForegroundColor Yellow

$stopScript = Join-Path $ProjectRoot "scripts\stop_all.ps1"
if (Test-Path $stopScript) {
    Write-Step "Stopping local backend/frontend if they are running"
    try {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $stopScript
    } catch {
        Write-Warning "Stop script reported a problem, continuing with venv recreation: $($_.Exception.Message)"
    }
}

Write-Step "Checking available Python commands"
$candidates = @(
    @{ Command = "py"; Arguments = @("-3.12") },
    @{ Command = "py"; Arguments = @() },
    @{ Command = "python"; Arguments = @() }
)

$selected = $null
foreach ($candidate in $candidates) {
    $result = Test-PythonCandidate -Command $candidate.Command -Arguments $candidate.Arguments
    $label = ($candidate.Command + " " + ($candidate.Arguments -join " ")).Trim()
    if ($result) {
        Write-Host "$label -> $($result.Version)"
        if (-not $selected) {
            $selected = $result
        }
    } else {
        Write-Host "$label -> not found"
    }
}

if (-not $selected) {
    throw "Python not found. Install Python 3.12 from python.org, tick Add python.exe to PATH, then rerun this script."
}

Write-Host "Selected Python: $($selected.Command) $($selected.Arguments -join ' ') ($($selected.Version))" -ForegroundColor Green

$venvPath = Join-Path $ProjectRoot ".venv"
$resolvedRoot = [System.IO.Path]::GetFullPath($ProjectRoot)
$resolvedVenv = [System.IO.Path]::GetFullPath($venvPath)
if (-not $resolvedVenv.StartsWith($resolvedRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Safety check failed: .venv path is outside the project root."
}

if (Test-Path $venvPath) {
    Write-Step "Removing existing broken .venv"
    Remove-Item -LiteralPath $venvPath -Recurse -Force
}

Write-Step "Creating fresh .venv"
& $selected.Command @($selected.Arguments + @("-m", "venv", ".venv"))
if ($LASTEXITCODE -ne 0) {
    throw "Creating .venv failed with exit code $LASTEXITCODE"
}

$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Fresh .venv was created, but .venv\Scripts\python.exe was not found."
}

Invoke-Checked -Label "Verifying fresh venv Python" -FilePath $venvPython -Arguments @("--version")
Invoke-Checked -Label "Upgrading pip" -FilePath $venvPython -Arguments @("-m", "pip", "install", "--upgrade", "pip")
Invoke-Checked -Label "Installing requirements.txt" -FilePath $venvPython -Arguments @("-m", "pip", "install", "-r", "requirements.txt")
Invoke-Checked -Label "Installing Playwright Chromium" -FilePath $venvPython -Arguments @("-m", "playwright", "install", "chromium")
Invoke-Checked -Label "Verifying pip" -FilePath $venvPython -Arguments @("-m", "pip", "--version")
Invoke-Checked -Label "Running test_system.py" -FilePath $venvPython -Arguments @("test_system.py")
Invoke-Checked -Label "Running pytest" -FilePath $venvPython -Arguments @("-m", "pytest")

Write-Host ""
Write-Host "SUCCESS: .venv was recreated, dependencies installed, Chromium installed, and tests passed." -ForegroundColor Green
Write-Host "Your .env file was preserved." -ForegroundColor Green
