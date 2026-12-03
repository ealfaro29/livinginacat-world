# Install Entity from this checkout on Windows.
# Instalar Entity desde esta copia del repositorio en Windows.
# .\install.ps1 [-DryRun] [-Version <version>]
# ENTITY_INSTALL_SOURCE can point to a local Entity wheel.
param(
    [string]$Version,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

# Windows PowerShell 5.1 can default to TLS 1.0, which astral.sh and PyPI
# refuse - force TLS 1.2+ before any web request. No-op on PowerShell 7+,
# which already negotiates TLS 1.2/1.3 from the OS.
try {
    [Net.ServicePointManager]::SecurityProtocol =
        [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch {}

# Env var mirrors the -DryRun flag (handy when invoking via ``iwr | iex``,
# where passing a switch needs the scriptblock wrapper).
if (-not $DryRun -and $env:ENTITY_DRY_RUN -eq '1') { $DryRun = $true }

# --- Colors: respect NO_COLOR and whether the host is interactive. ---------
$useColor = -not $env:NO_COLOR -and $Host.UI.RawUI -ne $null
function Info($msg) { if ($useColor) { Write-Host "-> $msg" -ForegroundColor Green } else { Write-Host "-> $msg" } }
function Warn($msg) { if ($useColor) { Write-Host "! $msg" -ForegroundColor Yellow } else { Write-Host "! $msg" } }
function Die($msg)  {
    # `throw` so this script terminates without killing the user's shell
    # when invoked via ``iwr | iex``. `exit 1` would tear down the host
    # PowerShell process - `iex` runs in the caller's scope.
    throw $msg
}

try {
    if (-not $IsWindows -and $PSVersionTable.PSVersion.Major -ge 6) {
        Die "Entity install.ps1 is for Windows. On macOS, use install.sh."
    }

    # uv drops its tool shims under %USERPROFILE%\.local\bin.
    $localBin = Join-Path $env:USERPROFILE '.local\bin'
    if (Test-Path $localBin) {
        $env:PATH = "$localBin;$env:PATH"
    }

    # git is only needed by `entity skills install` (clones a repo with
    # skills/<name>/SKILL.md layout). Warn-and-continue - most users don't
    # need skill installation immediately.
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Warn "git not found. Install one of:"
        Warn "    winget install --id Git.Git -e             # winget (built into Windows 11)"
        Warn "    https://git-scm.com/download/win           # official installer"
        Warn "Continuing - ``entity skills install`` stays unavailable until git is on PATH."
    }

    $version = if ($Version) { $Version } else { $env:ENTITY_VERSION }
    $sourcePath = if ($env:ENTITY_INSTALL_SOURCE) { $env:ENTITY_INSTALL_SOURCE } else { $PSScriptRoot }
    if ($version) {
        if ($version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?$') { Die "Invalid Entity version: $version" }
        $wheelName = "sentient_entity-$version-py3-none-any.whl"
        if (Test-Path -LiteralPath $sourcePath -PathType Container) {
            $sourcePath = Join-Path (Join-Path $sourcePath 'dist') $wheelName
        } elseif ((Split-Path -Leaf $sourcePath) -ne $wheelName) {
            Die "The local wheel does not match Entity $version."
        }
    }
    $checkout = (Test-Path -LiteralPath (Join-Path $sourcePath 'pyproject.toml') -PathType Leaf) -and
                (Test-Path -LiteralPath (Join-Path $sourcePath 'src/entity/__init__.py') -PathType Leaf)
    $wheel = (Test-Path -LiteralPath $sourcePath -PathType Leaf) -and ((Split-Path -Leaf $sourcePath) -like 'sentient_entity-*.whl')
    if (-not ($checkout -or $wheel)) { Die 'Provide a local Entity checkout or sentient_entity wheel via ENTITY_INSTALL_SOURCE.' }
    $specPlain = (Resolve-Path -LiteralPath $sourcePath).ProviderPath
    $installPython = if ($env:ENTITY_PYTHON) { $env:ENTITY_PYTHON } else { '3.12' }

    if ($DryRun) {
        Info "Dry run - would:"
        Write-Host "    install uv (if missing) from https://astral.sh/uv/install.ps1"
        Write-Host "    uv python install $installPython (if not cached)"
        Write-Host "    uv tool install $specPlain --python $installPython --force --refresh"
        Write-Host "    entity setup local-vision-model"
        if ($useColor) { Write-Host "[OK] Dry run complete. No changes made." -ForegroundColor Green }
        else           { Write-Host "[OK] Dry run complete. No changes made." }
        $global:LASTEXITCODE = 0
        return
    }

    $freshUv = $false
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Info "Installing uv (Python + tool manager)..."

        # Run uv's installer in a CHILD PowerShell process. Its top-level
        # ``catch { exit 1 }`` (line ~653 of astral.sh's install.ps1) would
        # otherwise tear down our host - and the user's shell, if our script
        # was loaded via ``iwr | iex``. Download to a temp file, run with
        # `-File`, capture the child's exit code.
        $uvTempDir = Join-Path ([IO.Path]::GetTempPath()) ("entity-uv-" + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $uvTempDir | Out-Null
        $uvScript = Join-Path $uvTempDir 'install.ps1'
        try {
            try {
                Invoke-WebRequest -Uri https://astral.sh/uv/install.ps1 `
                                  -OutFile $uvScript -UseBasicParsing
            } catch {
                Die @"
Could not download the uv installer from astral.sh.
  Cause: $($_.Exception.Message)

Likely causes:
  - No internet, or a corporate proxy / firewall is blocking HTTPS to astral.sh
  - DNS or routing is broken for astral.sh

Fix the connection and retry, or install uv manually first:
  https://docs.astral.sh/uv/getting-started/installation/
"@
            }

            # Use the same PowerShell host that's running this script.
            $psHost = (Get-Process -Id $PID).Path
            & $psHost -NoProfile -ExecutionPolicy ByPass -File $uvScript
            $uvExit = $LASTEXITCODE
        } finally {
            Remove-Item -LiteralPath $uvTempDir -Recurse -Force -ErrorAction SilentlyContinue
        }

        if ($uvExit -ne 0) {
            Die @"
uv installer exited with code $uvExit.

Common causes on Windows:
  - Windows Defender / SmartScreen blocked the download or the new uv.exe.
    Check Defender's Protection History and allow it, or install uv manually:
      https://docs.astral.sh/uv/getting-started/installation/
  - Corporate proxy / VPN is intercepting HTTPS to astral.sh
    (TLS errors, MITM cert).
  - %USERPROFILE%\.local\bin\uv.exe is locked by another process - close
    any running ``uv`` / ``entity`` and retry.
  - Restricted execution policy. Run once, then retry:
      Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
"@
        }

        $freshUv = $true
        # uv adds %USERPROFILE%\.local\bin to PATH for new shells; patch our
        # current process so the next command finds `uv`.
        if (Test-Path $localBin) {
            $env:PATH = "$localBin;$env:PATH"
        }
    }

    # Only download Python when the selected interpreter isn't already cached.
    $pythonOk = $false
    try {
        & uv python find $installPython *> $null
        if ($LASTEXITCODE -eq 0) { $pythonOk = $true }
    } catch { $pythonOk = $false }
    if (-not $pythonOk) {
        Info "Installing Python $installPython..."
        & uv python install $installPython --quiet
        if ($LASTEXITCODE -ne 0) {
            Die @"
``uv python install $installPython`` failed (exit $LASTEXITCODE).

Likely causes:
  - Network issue downloading the Python build
    (~30 MB from python-build-standalone).
  - Disk full, or %USERPROFILE%\.local\share\uv is read-only.

uv caches per-version, so re-running this script when the connection is
stable will resume where it stopped.
"@
        }
    }

    # Follow-up commands must use the same tool directory as uv's installation.
    if ($env:UV_TOOL_BIN_DIR) {
        $env:PATH = "$env:UV_TOOL_BIN_DIR;$env:PATH"
    }

    Info "Installing $specPlain..."
    # Keep uv's diagnostics visible and treat its failure as authoritative:
    # a previously installed CLI may still run after an unsuccessful update.
    & uv tool install $specPlain --python $installPython --force --refresh
    $installExit = $LASTEXITCODE
    if ($installExit -ne 0) {
        Die "``uv tool install $specPlain`` failed (exit $installExit). See uv output above and retry. A previous installation may still be available."
    }

    # Also verify that the newly installed shim is on PATH and runnable.
    $entityCmd = Get-Command entity -ErrorAction SilentlyContinue
    $verifiedVersion = $null
    $versionFailure = 'No version output was returned.'
    if ($entityCmd) {
        try {
            $verOutput = & entity --version 2>&1
            $versionExit = $LASTEXITCODE
            if ($versionExit -eq 0 -and $verOutput) {
                $verifiedVersion = ($verOutput | Select-Object -First 1).ToString()
            } elseif ($versionExit -ne 0) {
                $versionFailure = "Exit code: $versionExit`n$($verOutput | Out-String)"
            }
        } catch {
            $versionFailure = $_.Exception.Message
        }
    }

    if (-not $verifiedVersion) {
        # Installation succeeded, but the CLI is missing or could not be verified.
        if (-not $entityCmd) {
            Warn "uv installed $specPlain, but ``entity`` isn't on PATH for this session."
            Warn ""
            Warn "PATH may not be refreshed. Add this to your PowerShell profile"
            Warn "(`$PROFILE`), then open a new shell:"
            Warn "    `$env:PATH = `"`$env:USERPROFILE\.local\bin;`$env:PATH`""
            Warn ""
            Warn "Or run it directly without changing your profile:"
            Warn "    & `"`$env:USERPROFILE\.local\bin\entity.exe`" --version"
            Die "``entity`` not on PATH after install. See uv output above + the fixes above."
        }

        Die @"
uv installed $specPlain, but ``entity --version`` could not be verified.

$versionFailure

To diagnose, run the CLI directly:
  entity --version

To reinstall with verbose output:
  uv tool install $specPlain --python $installPython --force --verbose
"@
    }

    Info "Installed: $verifiedVersion"

    # Step 5: reuse the installed detector or convert the official Microsoft weights.
    Info "Installing the vision model (one-time)..."
    & entity setup local-vision-model
    if ($LASTEXITCODE -ne 0) {
        # Non-fatal: entity itself is installed by now. The model download
        # needs huggingface.co, which a locked-down network may block - warn
        # and point to the re-run rather than aborting a complete install.
        Warn "Vision model not set up - the download or convert step failed (see above)."
        Warn "entity itself is installed. Re-run this once your machine can reach"
        Warn "huggingface.co:"
        Warn "    entity setup local-vision-model"
    }

    Write-Host ""
    if ($useColor) { Write-Host "[OK] Done." -ForegroundColor Green -NoNewline; Write-Host " Next steps:" }
    else           { Write-Host "[OK] Done. Next steps:" }
    Write-Host "    entity models key openai        add your LLM API key"
    Write-Host "    entity models use openai/gpt-5-mini  pick the model the agent runs on"
    Write-Host "    entity doctor                       check your environment"
    Write-Host "    entity                              open the operator panel"
    if ($freshUv) {
        Write-Host ""
        Warn "Open a new PowerShell window so uv is on PATH in your interactive shell."
    }
    $global:LASTEXITCODE = 0
}
catch {
    # Single, clean failure block. Don't dump PowerShell's script-position
    # stack trace - users don't need that to fix the problem; the message
    # already says what went wrong.
    $msg = $_.Exception.Message
    Write-Host ""
    if ($useColor) { Write-Host "[X] Installation failed." -ForegroundColor Red }
    else           { Write-Host "[X] Installation failed." }
    Write-Host ""
    Write-Host $msg
    Write-Host ""
    # Set exit status without exiting the host process. `return` ends the
    # iex'd block; $LASTEXITCODE lets a caller check.
    $global:LASTEXITCODE = 1
    return
}
