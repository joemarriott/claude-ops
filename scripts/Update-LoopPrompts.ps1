<#
  Keeps the installed prompts of each unattended loop equal to origin/main of the loop's repository, so a merged
  prompt change takes effect without anyone copying files. Loops are listed in machines\loops.json; only the entries
  for this computer are touched.

    Update-LoopPrompts.ps1            update what differs
    Update-LoopPrompts.ps1 -WhatIf    say what would change, change nothing

  It never writes an empty or very short prompt: if a prompt cannot be read from origin/main, the installed file is
  left as it is. It does not touch scheduled tasks, repositories' working files or anything else.
  Run by the scheduled task ClaudeOps-Update-LoopPrompts (registered once by the owner). Windows PowerShell 5.1. ASCII only.
#>
param(
    [string]$Config,
    [switch]$WhatIf
)
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
if (-not $Config) { $Config = Join-Path $root 'machines\loops.json' }

# pick up changes to loops.json and to this script; a failed pull changes nothing
git -C $root pull -q --ff-only 2>$null | Out-Null

if (-not (Test-Path -LiteralPath $Config)) { "no config at $Config"; exit 0 }
# Windows PowerShell 5.1 hands a JSON array down the pipeline as ONE object; assigning it first and then
# piping makes it one entry per loop (without this, every loop was treated as a single merged entry and skipped).
$parsed = Get-Content -LiteralPath $Config -Raw | ConvertFrom-Json
$loops = @($parsed | ForEach-Object { $_ })
$mine = @($loops | Where-Object { $_.machine -eq $env:COMPUTERNAME })
if ($mine.Count -eq 0) { "no loops listed for $env:COMPUTERNAME"; exit 0 }

foreach ($loop in $mine) {
    $repo = [string]$loop.repo
    if (-not (Test-Path -LiteralPath (Join-Path $repo '.git'))) { "skip $($loop.name): no checkout at $repo"; continue }
    git -C $repo fetch -q origin 2>$null | Out-Null
    foreach ($p in @($loop.prompts)) {
        $source = [string]$p.source
        $target = [string]$p.target
        $lines = git -C $repo show "origin/main:$source" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $lines) { "keep $target (could not read $source from origin/main)"; continue }
        $new = (@($lines) -join "`r`n") + "`r`n"
        if ($new.Length -lt 200) { "keep $target ($source is only $($new.Length) characters)"; continue }
        $old = ''
        if (Test-Path -LiteralPath $target) { $old = [IO.File]::ReadAllText($target) }
        if ($new -eq $old) { continue }
        if (-not (Test-Path -LiteralPath (Split-Path -Parent $target))) { "keep $target (its folder does not exist)"; continue }
        if ($WhatIf) { "would update $target ($($old.Length) -> $($new.Length) characters)"; continue }
        [IO.File]::WriteAllText($target, $new, [Text.Encoding]::ASCII)
        "updated $target ($($old.Length) -> $($new.Length) characters)"
    }
}
