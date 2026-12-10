<#
.SYNOPSIS
    Identifies and re-transcribes Deeper Dhamma episodes whose raw ASR baseline
    in databases/pipeline_state.db is missing or contains synthetic 0.90 word
    probabilities.

.DESCRIPTION
    Targets only transcribed episodes that lack a true Whisper raw_words
    probability baseline in episode_raw_asr, passing their IDs to
    `python main.py transcribe --id ...`. Execution requires the explicit -Run
    (or -List) switch.
#>

[CmdletBinding()]
param(
    [switch]$Run,
    [switch]$List,
    [int]$Year,
    [int]$Limit,
    [string]$ModelSize = "turbo",
    [string]$Device = "cuda:0",
    [switch]$NoProgress,
    [switch]$Help
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Show-Usage {
    $scriptRel = "scripts\retranscribe_legacy_raw_asr.ps1"
    Write-Host ""
    Write-Host "Deeper Dhamma: Re-transcribe Legacy / Synthetic Raw ASR Baselines"
    Write-Host "================================================================="
    Write-Host "Finds transcribed episodes whose episode_raw_asr entry is missing or"
    Write-Host "uses synthetic 0.90 fallback word probabilities, and re-runs"
    Write-Host "Whisper ASR to capture pristine raw_text and word probabilities."
    Write-Host ""
    Write-Host "Usage:"
    Write-Host "  .\$scriptRel -List [-Year <YYYY>] [-NoProgress]"
    Write-Host "  .\$scriptRel -Run  [-Year <YYYY>] [-Limit <N>] [-ModelSize <name>] [-Device <dev>] [-NoProgress]"
    Write-Host "  .\$scriptRel -Help"
    Write-Host ""
    Write-Host "Options:"
    Write-Host "  -List          Read-only summary of remaining legacy episodes and per-year counts."
    Write-Host "  -Run           Execute re-transcription via main.py transcribe --id."
    Write-Host "  -Year <YYYY>   Restrict inspection or re-transcription to a single year."
    Write-Host "  -Limit <N>     Maximum number of episodes to re-transcribe in this run (> 0)."
    Write-Host "  -ModelSize     Whisper model size (default: turbo)."
    Write-Host "  -Device        Compute device (default: cuda:0)."
    Write-Host "  -NoProgress    Disable both database scan and live transcription progress bars."
    Write-Host "  -Help          Show this help message."
    Write-Host ""
    Write-Host "Examples:"
    Write-Host "  .\$scriptRel -List"
    Write-Host "  .\$scriptRel -List -Year 1994"
    Write-Host "  .\$scriptRel -Run -Limit 25"
    Write-Host "  .\$scriptRel -Run -Year 1994"
    Write-Host ""
}

function Format-DurationSec {
    param([double]$Seconds)
    $clamped = [int][Math]::Max(0, [Math]::Round($Seconds))
    $hrs = [int][Math]::Floor($clamped / 3600)
    $rem = $clamped % 3600
    $mins = [int][Math]::Floor($rem / 60)
    $secs = $rem % 60
    if ($hrs -gt 0) {
        return ("{0:D2}:{1:D2}:{2:D2}" -f $hrs, $mins, $secs)
    }
    return ("{0:D2}:{1:D2}" -f $mins, $secs)
}

if ($Run -and $List) {
    Write-Host "[-] -Run and -List are mutually exclusive. Choose one action." -ForegroundColor Red
    Show-Usage
    exit 1
}

if ($Help -or (-not $Run -and -not $List)) {
    Show-Usage
    exit 0
}

if ($PSBoundParameters.ContainsKey("Limit") -and $Limit -le 0) {
    Write-Host "[-] -Limit must be greater than 0 (got $Limit)." -ForegroundColor Red
    exit 1
}

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $PythonExe = $VenvPython
} else {
    $PythonExe = "python"
}

if (Test-Path "C:\ai-models") {
    if (-not $env:HF_HOME) { $env:HF_HOME = "C:\ai-models\cache\huggingface" }
    if (-not $env:OLLAMA_MODELS) { $env:OLLAMA_MODELS = "C:\ai-models\cache\ollama" }
    if (-not $env:TORCH_HOME) { $env:TORCH_HOME = "C:\ai-models\cache\torch" }
}

$hasYearFilter = $PSBoundParameters.ContainsKey("Year")
$scopeLabel = if ($hasYearFilter) { "year $Year" } else { "all years" }

Push-Location $ProjectRoot
try {
    $transcriptsDb = Join-Path $ProjectRoot "databases\dhamma_transcripts.db"
    $pipelineDb = Join-Path $ProjectRoot "databases\pipeline_state.db"

    if (-not (Test-Path $transcriptsDb)) {
        Write-Host "[-] Missing database: $transcriptsDb" -ForegroundColor Red
        exit 1
    }
    if (-not (Test-Path $pipelineDb)) {
        Write-Host "[-] Missing database: $pipelineDb" -ForegroundColor Red
        exit 1
    }

    $prevTargetYear = $env:DD_TARGET_YEAR
    try {
        if ($hasYearFilter) {
            $env:DD_TARGET_YEAR = "$Year"
        } else {
            Remove-Item Env:DD_TARGET_YEAR -ErrorAction SilentlyContinue
        }

        $pyQuery = @'
import json
import os
import sqlite3
import sys
import time
import zlib
from collections import Counter

target_year_raw = (os.environ.get("DD_TARGET_YEAR") or "").strip()
target_year = int(target_year_raw) if target_year_raw else None

tdb = sqlite3.connect("databases/dhamma_transcripts.db")
pdb = sqlite3.connect("databases/pipeline_state.db")

if target_year is not None:
    ep_rows = tdb.execute(
        "SELECT id, year, COALESCE(date, '') FROM episodes "
        "WHERE is_transcribed = 1 AND year = ? "
        "ORDER BY year ASC, date ASC, id ASC;",
        (target_year,),
    ).fetchall()
else:
    ep_rows = tdb.execute(
        "SELECT id, year, COALESCE(date, '') FROM episodes "
        "WHERE is_transcribed = 1 "
        "ORDER BY year ASC, date ASC, id ASC;"
    ).fetchall()

raw_cols = {r[1] for r in pdb.execute("PRAGMA table_info(episode_raw_asr);").fetchall()}
if "episode_state_id" in raw_cols:
    raw_map = dict(
        pdb.execute(
            "SELECT es.episode_uid, r.raw_segments_zlib "
            "FROM episode_raw_asr r "
            "JOIN episode_states es ON es.id = r.episode_state_id;"
        ).fetchall()
    )
else:
    raw_map = dict(pdb.execute("SELECT episode_uid, raw_segments_zlib FROM episode_raw_asr;").fetchall())

legacy_ids = []
by_year = Counter()
total_eps = len(ep_rows)
last_emit = 0.0

for idx, (ep_id, ep_year, _) in enumerate(ep_rows, 1):
    blob = raw_map.get(ep_id)
    needs_retranscribe = False
    if not blob:
        needs_retranscribe = True
    else:
        segs = json.loads(zlib.decompress(blob).decode("utf-8"))
        probs = set()
        for seg in segs[:10]:
            for word in (seg.get("raw_words") or seg.get("words") or []):
                probs.add(word.get("prob"))
                if len(probs) > 2:
                    break
            if len(probs) > 2:
                break
        if not probs or probs == {0.9}:
            needs_retranscribe = True

    if needs_retranscribe:
        legacy_ids.append(ep_id)
        yr_key = str(ep_year if ep_year is not None else "unknown")
        by_year[yr_key] += 1

    now = time.monotonic()
    if idx == total_eps or idx == 1 or (idx % 25 == 0 and (now - last_emit) >= 0.08):
        last_emit = now
        print(f"PROGRESS {idx} {total_eps} {len(legacy_ids)}", flush=True)

payload = {
    "ids": legacy_ids,
    "by_year": dict(sorted(by_year.items())),
    "total_transcribed": total_eps,
}
print("RESULT " + json.dumps(payload, ensure_ascii=True), flush=True)
'@

        $scanWatch = [System.Diagnostics.Stopwatch]::StartNew()
        $jsonText = ""
        $progressShown = $false
        $scanActivity = "Scanning raw ASR baselines ($scopeLabel)"
        try {
            $pyQuery | & $PythonExe - | ForEach-Object {
                $line = [string]$_
                if ($line -like "PROGRESS *") {
                    if (-not $NoProgress) {
                        $parts = $line.Split(" ", [System.StringSplitOptions]::RemoveEmptyEntries)
                        if ($parts.Count -ge 4) {
                            $done = [int]$parts[1]
                            $total = [int]$parts[2]
                            $found = [int]$parts[3]
                            $pct = if ($total -gt 0) { [Math]::Min(100.0, ($done / [double]$total) * 100.0) } else { 100.0 }
                            $elapsed = $scanWatch.Elapsed.TotalSeconds
                            $etaStr = if ($done -gt 0 -and $done -lt $total -and $elapsed -gt 0.05) {
                                Format-DurationSec (($elapsed / $done) * ($total - $done))
                            } elseif ($done -ge $total) {
                                "00:00"
                            } else {
                                "--:--"
                            }
                            $filled = [int][Math]::Round(($pct / 100.0) * 24)
                            $bar = ("=" * $filled) + ("." * (24 - $filled))
                            Write-Progress -Id 1 -Activity $scanActivity -Status ("{0}/{1} episodes | {2} legacy | {3:N1}% | ETA {4}" -f $done, $total, $found, $pct, $etaStr) -PercentComplete ([int][Math]::Round($pct))
                            Write-Host -NoNewline ("`r[*] Scanning raw ASR: [{0}] {1,5:N1}% ({2}/{3}, {4} legacy, ETA {5})   " -f $bar, $pct, $done, $total, $found, $etaStr)
                            $progressShown = $true
                        }
                    }
                } elseif ($line -like "RESULT *") {
                    $jsonText = $line.Substring(7).Trim()
                }
            }
        } finally {
            if ($progressShown) {
                Write-Progress -Id 1 -Activity $scanActivity -Completed
                Write-Host ""
            }
        }

        if ($LASTEXITCODE -ne 0) {
            Write-Host "[-] Failed to query databases with $PythonExe (exit code $LASTEXITCODE)." -ForegroundColor Red
            exit $LASTEXITCODE
        }
    } finally {
        if ($null -ne $prevTargetYear) {
            $env:DD_TARGET_YEAR = $prevTargetYear
        } else {
            Remove-Item Env:DD_TARGET_YEAR -ErrorAction SilentlyContinue
        }
    }

    if (-not $jsonText) {
        Write-Host "[-] Empty JSON response from database inspection." -ForegroundColor Red
        exit 1
    }

    $result = $jsonText | ConvertFrom-Json
    $ids = @($result.ids)

    if ($List) {
        Write-Host ""
        Write-Host "[*] Legacy / synthetic raw ASR episodes ($scopeLabel): $($ids.Count) of $($result.total_transcribed) transcribed"
        if ($ids.Count -gt 0) {
            Write-Host ""
            Write-Host "Per-year breakdown:"
            foreach ($prop in ($result.by_year.PSObject.Properties | Sort-Object Name)) {
                Write-Host ("  {0}: {1}" -f $prop.Name, $prop.Value)
            }
            $sampleCount = [Math]::Min(10, $ids.Count)
            $sampleList = ($ids[0..($sampleCount - 1)]) -join ", "
            if ($ids.Count -gt $sampleCount) {
                $sampleList = "$sampleList, ..."
            }
            Write-Host ""
            Write-Host "Sample IDs: $sampleList"
            Write-Host ""
            if ($hasYearFilter) {
                Write-Host "Run command: .\scripts\retranscribe_legacy_raw_asr.ps1 -Run -Year $Year"
            } else {
                Write-Host "Run command: .\scripts\retranscribe_legacy_raw_asr.ps1 -Run"
            }
        } else {
            Write-Host "[OK] All transcribed episodes in scope already have true Whisper raw ASR baselines."
        }
        Write-Host ""
        exit 0
    }

    if ($ids.Count -eq 0) {
        Write-Host "[OK] No legacy/synthetic raw ASR baselines remaining. Nothing to do."
        exit 0
    }

    $targetSummary = "$($ids.Count) episode(s)"
    if ($hasYearFilter) {
        $targetSummary = "$targetSummary in year $Year"
    }
    if ($PSBoundParameters.ContainsKey("Limit")) {
        $targetSummary = "$targetSummary (batch limit: $Limit)"
    }
    Write-Host "[*] Re-transcribing $targetSummary using model '$ModelSize' on '$Device'..."

    $pyArgs = @("main.py", "transcribe", "--id") + $ids + @("--model-size", $ModelSize, "--device", $Device)
    if ($PSBoundParameters.ContainsKey("Limit")) {
        $pyArgs += @("--limit", "$Limit")
    }
    if ($NoProgress) {
        $pyArgs += "--no-progress"
    }

    & $PythonExe @pyArgs
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
