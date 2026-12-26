# Installs or upgrades Antar on Windows, for this user only. Run it again at any time; your data is kept.
#   powershell -ExecutionPolicy ByPass -c "(iwr -useb https://raw.githubusercontent.com/mohamedelsayadd/antar/main/install.ps1).Content | iex"

function Install-Antar {
    $ErrorActionPreference = 'Stop'

    # "throw" and never "exit", which would close the window of the user.
    function Stop-Install($step, $advice) {
        throw "Antar was not installed. This step failed: $step. $advice Then run the same line again; that is safe."
    }

    $env:Path = "$env:Path;$HOME\.local\bin;$HOME\.cargo\bin"
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host "Installing uv, which manages Antar's files..."
        $env:UV_INSTALL_DIR = "$HOME\.local\bin"
        powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
        $code = $LASTEXITCODE
        Remove-Item Env:UV_INSTALL_DIR
        if ($code -ne 0 -or -not (Get-Command uv -ErrorAction SilentlyContinue)) {
            Stop-Install 'install uv' 'Check your internet connection and the message above.'
        }
    }

    $bin = uv tool dir --bin
    if ($LASTEXITCODE -ne 0) { Stop-Install 'find the folder for programs' 'Update uv with: uv self update.' }
    $antar = Join-Path $bin 'antar.exe'
    # ANTAR_INSTALL_SOURCE is only for tests: a wheel to install instead of the released version.
    $source = if ($env:ANTAR_INSTALL_SOURCE) { $env:ANTAR_INSTALL_SOURCE } else { 'antar-agent' }
    if (Test-Path $antar) {
        # The code of the new version does this, because old versions cannot stop a job that waits or hangs.
        Write-Host 'Closing the installed version...'
        uv tool run --isolated --refresh-package antar-agent --from $source antar stop --for-update
        if ($LASTEXITCODE -ne 0) { Stop-Install 'close the installed version' 'Read the message above.' }
    }

    Write-Host 'Installing Antar...'
    uv tool install --upgrade --refresh-package antar-agent $source
    if ($LASTEXITCODE -ne 0) {
        Stop-Install 'install Antar' 'Close Antar if it is open, and check your internet connection.'
    }
    uv tool update-shell
    if ($LASTEXITCODE -ne 0) { Write-Host "Note: 'antar' works in a terminal only after you add $bin to your PATH." }

    Write-Host 'Installing the browser that Antar searches with (about 200 MB)...'
    & $antar install-browser
    if ($LASTEXITCODE -ne 0) { Stop-Install 'install the browser' 'Check your internet connection.' }

    Write-Host 'Creating the icon...'
    & $antar shortcut
    if ($LASTEXITCODE -ne 0) { Write-Host "Note: Antar works without the icon. Open it with: $antar open" }

    Write-Host 'Opening Antar...'
    & $antar open
    if ($LASTEXITCODE -ne 0) { Stop-Install 'open Antar' 'Read the message above.' }
    Write-Host 'Done. From now on, open Antar with its icon. You can close this window.'
}

Install-Antar # on the last line, so that a download that was cut off does nothing
