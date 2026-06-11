$ErrorActionPreference = "Continue"
$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot

foreach ($name in @("backend", "frontend")) {
    $pidPath = Join-Path $ProjectRoot ".run\$name.pid"
    if (Test-Path $pidPath) {
        $pidValue = Get-Content $pidPath -ErrorAction SilentlyContinue
        if ($pidValue) {
            Stop-Process -Id ([int]$pidValue) -ErrorAction SilentlyContinue
            Write-Host "Stopped $name process $pidValue"
        }
    }
    $portPath = Join-Path $ProjectRoot ".run\$name.port"
    if (Test-Path $portPath) {
        $portValue = Get-Content $portPath -ErrorAction SilentlyContinue
        if ($portValue) {
            $connections = Get-NetTCPConnection -LocalPort ([int]$portValue) -ErrorAction SilentlyContinue
            foreach ($connection in $connections) {
                Stop-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
                Write-Host "Stopped process $($connection.OwningProcess) on port $portValue"
            }
            $netstatLines = netstat -ano | Select-String ":$portValue\s+.*LISTENING"
            foreach ($line in $netstatLines) {
                $parts = ($line.ToString() -split "\s+") | Where-Object { $_ }
                if ($parts.Count -ge 5) {
                    $ownerPid = [int]$parts[-1]
                    Stop-Process -Id $ownerPid -ErrorAction SilentlyContinue
                    Write-Host "Stopped process $ownerPid on port $portValue"
                }
            }
        }
    }
}
