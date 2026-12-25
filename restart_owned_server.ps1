
param([string]$ExpectedPython)
$ErrorActionPreference = 'Stop'
$listeners = @(Get-NetTCPConnection -LocalPort 8766 -State Listen | Select-Object -ExpandProperty OwningProcess -Unique)
if ($listeners.Count -ne 1) { throw 'Cannot uniquely identify the prototype server.' }
$serverId = $listeners[0]
$serverProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$serverId"
$matchesProject = $false
$candidate = $serverProcess
for ($depth = 0; $depth -lt 3 -and $null -ne $candidate; $depth++) {
    if ($candidate.ExecutablePath -and [string]::Equals($candidate.ExecutablePath, $ExpectedPython, [StringComparison]::OrdinalIgnoreCase)) { $matchesProject = $true; break }
    $parentId = $candidate.ParentProcessId
    $candidate = Get-CimInstance Win32_Process -Filter "ProcessId=$parentId"
}
if (-not $matchesProject -or $serverProcess.CommandLine -notmatch '\bapp\.py\b') {
    throw 'The port belongs to a process that could not be verified as this prototype. Close the old prototype server manually.'
}
Stop-Process -Id $serverId -ErrorAction Stop
