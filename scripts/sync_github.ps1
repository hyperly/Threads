<#
.SYNOPSIS
  Safe one-step Git commit & GitHub push helper for Threads Content Core.

.DESCRIPTION
  1. Verifies repository state and checks for accidentally tracked secrets/DB files.
  2. Displays changed files and prompts for a commit message (or uses -Message).
  3. Stages changes, commits, safely rebases against origin/<branch> if needed, and pushes to GitHub.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\sync_github.ps1
  powershell -ExecutionPolicy Bypass -File .\scripts\sync_github.ps1 -Message "feat: update prompt templates" -Yes
  powershell -ExecutionPolicy Bypass -File .\scripts\sync_github.ps1 -DryRun
#>

[CmdletBinding()]
param(
    [string]$Message = "",
    [string]$Remote = "origin",
    [switch]$Yes,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Threads - Git Commit & GitHub Sync" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Verify git & repository
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "[ERROR] Git not found in PATH." -ForegroundColor Red
    exit 1
}

$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or -not $branch) {
    Write-Host "[ERROR] Not a valid Git repository." -ForegroundColor Red
    exit 1
}

$remoteUrl = (git remote get-url $Remote 2>$null)
if ($LASTEXITCODE -ne 0 -or -not $remoteUrl) {
    Write-Host "[ERROR] Remote '$Remote' is not configured." -ForegroundColor Red
    exit 1
}

Write-Host "Repository : $RepoRoot"
Write-Host "Branch     : $branch -> $Remote ($remoteUrl)"
Write-Host ""

# 2. Inspect working tree
$statusLines = @(git status --porcelain)
$hasChanges = ($statusLines.Count -gt 0 -and ($statusLines -join "").Trim().Length -gt 0)

if (-not $hasChanges) {
    Write-Host "[INFO] Working tree is clean (no uncommitted changes)." -ForegroundColor Yellow
} else {
    Write-Host "Changed / untracked files:" -ForegroundColor Green
    git status -s
    Write-Host ""

    # Guard against accidentally staging secrets or local databases
    $forbiddenPattern = '(^|[/\\])(\.env(\..*)?|\.threads_token\.json|.*\.db|.*\.sqlite3|.*\.pem)$'
    $blocked = @()
    foreach ($line in $statusLines) {
        if ($line.Length -ge 4) {
            $relPath = $line.Substring(3).Trim().Trim('"')
            if ($relPath -match $forbiddenPattern -and $relPath -notmatch '\.env\.example$') {
                $blocked += $relPath
            }
        }
    }
    if ($blocked.Count -gt 0) {
        Write-Host "[BLOCKED] Sensitive or local DB files detected in git status:" -ForegroundColor Red
        $blocked | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
        Write-Host "Please check .gitignore before committing." -ForegroundColor Red
        exit 1
    }

    if (-not $Message) {
        $defaultMsg = "chore: sync updates $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
        $inputMsg = Read-Host "Enter commit message (Press Enter for '$defaultMsg')"
        if ([string]::IsNullOrWhiteSpace($inputMsg)) {
            $Message = $defaultMsg
        } else {
            $Message = $inputMsg.Trim()
        }
    }

    if (-not $Yes -and -not $DryRun) {
        $confirm = Read-Host "Stage all changes and commit with '$Message'? [Y/n]"
        if ($confirm -match '^[nN]') {
            Write-Host "[CANCELLED] Aborted by user." -ForegroundColor Yellow
            exit 0
        }
    }

    if ($DryRun) {
        Write-Host "[DRY-RUN] Would run: git add -A && git commit -m `"$Message`"" -ForegroundColor Magenta
    } else {
        git add -A
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

        git commit -m $Message
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        Write-Host "[OK] Committed successfully." -ForegroundColor Green
    }
}

# 3. Sync with remote and push
if ($DryRun) {
    Write-Host "[DRY-RUN] Would run: git fetch $Remote && git pull --rebase $Remote $branch && git push $Remote $branch" -ForegroundColor Magenta
    exit 0
}

Write-Host ""
Write-Host "Fetching $Remote/$branch..." -ForegroundColor Cyan
git fetch $Remote $branch
if ($LASTEXITCODE -ne 0) {
    Write-Host "[WARN] Fetch failed; attempting direct push..." -ForegroundColor Yellow
} else {
    $behindCount = [int](git rev-list --count "HEAD..$Remote/$branch" 2>$null)
    if ($behindCount -gt 0) {
        Write-Host "[INFO] Remote is ahead by $behindCount commit(s). Rebasing local commits..." -ForegroundColor Yellow
        git pull --rebase $Remote $branch
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[ERROR] Rebase conflict detected. Resolve conflicts, then run 'git rebase --continue'." -ForegroundColor Red
            exit 1
        }
    }
}

$aheadCount = [int](git rev-list --count "$Remote/$branch..HEAD" 2>$null)
if ($aheadCount -eq 0 -and -not $hasChanges) {
    Write-Host "[OK] Already up to date with $Remote/$branch. Nothing to push." -ForegroundColor Green
    exit 0
}

Write-Host "Pushing to $Remote/$branch..." -ForegroundColor Cyan
git push $Remote $branch
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] git push failed. Check network or GitHub credentials." -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "[OK] Synced successfully with $Remote/$branch!" -ForegroundColor Green
git log -n 3 --oneline
