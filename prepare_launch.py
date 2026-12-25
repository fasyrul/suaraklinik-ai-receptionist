"""Reuse current server, or stop an older server only after verifying project ownership."""
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import webbrowser
from engine import APP_VERSION

ROOT = Path(__file__).resolve().parent
URL = 'http://127.0.0.1:8766'


def current_version():
    try:
        with urllib.request.urlopen(URL + '/api/info', timeout=3) as response:
            return json.load(response).get('version')
    except Exception:
        return None


def main():
    version = current_version()
    if version == APP_VERSION:
        print('Current prototype is already running. Opening the page.')
        webbrowser.open(URL + '/')
        return 10
    if version is None:
        return 0
    # The port plus exact virtual-environment executable identifies our server.
    # A venv wrapper may own the real base-Python worker, so inspect its parent too.
    script = r'''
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
'''
    helper = ROOT / 'restart_owned_server.ps1'
    helper.write_text(script, encoding='utf-8-sig')
    print(f'Updating prototype server {version} to {APP_VERSION}. Existing files and database are retained.')
    result = subprocess.run(['powershell.exe', '-NoProfile', '-File', str(helper),
                             '-ExpectedPython', sys.executable],
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        print('Could not restart the old server automatically. Close its command window, then try again.')
        return 1
    for _ in range(30):
        if current_version() is None:
            return 0
        time.sleep(0.2)
    print('Old server is still stopping. Try the launcher again shortly.')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
