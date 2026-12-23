# Windows 11 bootstrapper for the Introvert Index.
# Uses existing Python >= 3.10, or offers a current Python 3.15 user install.
# Python.Python.3.15 is the official PSF package in the WinGet community source.

$ErrorActionPreference = 'Stop'
$DashboardArguments = @($args)
$DashboardFile = Join-Path $PSScriptRoot 'introvert_index.py'
$PackageId = 'Python.Python.3.15'
$ManualDownload = 'https://www.python.org/downloads/windows/'

function Find-UsablePython {
    # On Windows, 'python' may be a Microsoft Store placeholder rather than Python.
    # Executing a tiny version check avoids mistaking the placeholder for a runtime.
    $probe = 'import sys; print(sys.executable); print("%s.%s.%s" % sys.version_info[:3]); sys.exit(0 if sys.version_info >= (3, 10) else 2)'
    $candidates = @(
        @{ Program = (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python315\python.exe'); Prefix = @() },
        @{ Program = (Join-Path $env:ProgramFiles 'Python315\python.exe'); Prefix = @() },
        @{ Program = 'python'; Prefix = @() },
        @{ Program = 'py'; Prefix = @('-3') },
        @{ Program = 'python3'; Prefix = @() }
    )

    foreach ($candidate in $candidates) {
        $command = Get-Command -Name $candidate.Program -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $command) { continue }

        # The modern Python Install Manager can silently install a runtime when
        # launched without one. Query its installed-runtime list first instead
        # of allowing our *detection* probe to trigger a download.
        if ($candidate.Program -eq 'py') {
            try {
                $installed = @(& $command.Source list '--format=exe' 2>$null)
                if ($LASTEXITCODE -eq 0) {
                    $found = $false
                    foreach ($line in $installed) {
                        $possible = [string]$line
                        if ($possible -match '(?i)python(?:w)?\.exe$' -and (Test-Path -LiteralPath $possible -PathType Leaf)) {
                            $found = $true
                            break
                        }
                    }
                    if (-not $found) { continue }
                }
                # Legacy py.exe does not support 'list'. It is safe to probe.
            } catch {
                # Legacy py.exe may print an error for the newer list command.
            }
        }

        try {
            $prefix = @($candidate.Prefix)
            $lines = @(& $command.Source @prefix '-c' $probe 2>$null)
            if ($LASTEXITCODE -ne 0 -or $lines.Count -lt 2) { continue }
            $path = [string]$lines[0]
            $version = [string]$lines[1]
            if ((Test-Path -LiteralPath $path -PathType Leaf) -and $version -match '^3\.\d+\.\d+$') {
                return [pscustomobject]@{ Path = $path; Version = $version }
            }
        } catch {
            # Ignore broken PATH entries, Store aliases and obsolete launchers.
            continue
        }
    }
    return $null
}

try {
    if (-not (Test-Path -LiteralPath $DashboardFile -PathType Leaf)) {
        throw "Missing file: $DashboardFile. Extract the entire ZIP before running."
    }

    Write-Host 'Introvert Index - Python prerequisite check' -ForegroundColor Cyan
    $python = Find-UsablePython

    if ($null -eq $python) {
        Write-Host 'No usable Python 3.10+ runtime was found.' -ForegroundColor Yellow
        Write-Host 'The current stable branch (December 2026) is Python 3.15.'
        Write-Host 'Python will be installed for your Windows user only.'
        Write-Host 'This requires an internet connection and Windows Package Manager (winget).'
        Write-Host ''
        $answer = Read-Host 'Install Python 3.15 now? [Y/n]'
        if ($answer -notmatch '^(|y|yes)$') {
            throw "Installation declined. You can install Python manually: $ManualDownload"
        }

        $winget = Get-Command winget.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $winget) {
            throw "Windows Package Manager (winget) was not found. Install Python manually: $ManualDownload"
        }

        Write-Host "Installing the latest available Python 3.15 release via WinGet ($PackageId)..." -ForegroundColor Cyan
        & $winget.Source install --exact --id $PackageId --source winget --scope user --silent --accept-source-agreements --accept-package-agreements
        $installExitCode = $LASTEXITCODE
        if ($installExitCode -ne 0) {
            throw "Python installation failed (WinGet exit code: $installExitCode). Download manually: $ManualDownload"
        }

        # Installers modify the registry PATH but not the current PowerShell process.
        $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
        $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
        $env:Path = ($machinePath, $userPath -join ';')
        $python = Find-UsablePython
        if ($null -eq $python) {
            throw "Installer completed, but Python could not be found. Open a new terminal and retry. If required: $ManualDownload"
        }
    }

    Write-Host "Using Python $($python.Version): $($python.Path)" -ForegroundColor Green
    Write-Host 'Generating the Introvert Index dashboard...'
    & $python.Path $DashboardFile @DashboardArguments
    $result = $LASTEXITCODE
    if ($result -ne 0) {
        throw "Dashboard generation failed (Python exit code: $result)."
    }
    Write-Host 'Done.' -ForegroundColor Green
    exit 0
} catch {
    Write-Host ''
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
