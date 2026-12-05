# Read-only probe of TixlDev from AI-DEV over WinRM. Prints one line: idle|busy|unreachable and why.
# Uses the DPAPI-protected credential file the owner saved as this account (never printed, never in a repo).
param([string]$Computer = '10.60.0.144', [string]$CredFile = 'C:\ClaudeOps\secrets\tixldev-claude.xml')
try {
    $c = Import-Clixml $CredFile
    $r = Invoke-Command -ComputerName $Computer -Credential $c -ErrorAction Stop -ScriptBlock {
        $lock = Test-Path C:\HyptWT\gpu.lock
        $claude = @(Get-Process -Name claude -ErrorAction SilentlyContinue).Count
        $util = (& nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,nounits 2>$null | Select-Object -First 1)
        "$lock|$claude|$util"
    }
    $lock, $claude, $util = $r -split '\|'
    if ($lock -eq 'True' -or [int]$util -gt 10) {
        "busy (gpu.lock=$lock, gpu util=$util%, $claude claude processes)"
    } else { "idle (no gpu.lock, gpu util=$util%)" }
} catch { "unreachable: " + $_.Exception.Message.Split("`n")[0] }
