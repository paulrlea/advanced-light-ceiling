<#
.SYNOPSIS
  Update the Teensy's firmware through the Potato over Wi-Fi: nothing to unplug.

.EXAMPLE
  .\Control\deploy\ota\update-teensy.ps1

Compiles Visualizer (with the effects library) on this PC, copies the .hex to the Potato and
flashes the Teensy plugged into it with teensy_loader_cli. The ceiling is dark for a few
seconds while the Teensy reboots; the panel reconnects by itself.

One-time setup on the Potato (asks for roof's password, from output\LOGIN.txt):
  ssh -t roof@lightceiling.local "sudo bash ~/LightCeiling/Control/deploy/ota/setup-teensy-upload.sh"
#>
param(
    [string]$PotatoHost = "lightceiling.local",
    [string]$User = "roof",
    [string]$ArduinoCli = ""
)
$ErrorActionPreference = "Stop"
$repo = (git -C $PSScriptRoot rev-parse --show-toplevel).Trim()
$target = "$User@$PotatoHost"
$sshOpts = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=8")
if (-not $ArduinoCli) {
    $local = Join-Path $repo "sim\build\firmware-tools\arduino-cli.exe"
    $ArduinoCli = if (Test-Path $local) { $local } else { "arduino-cli" }
}

function Invoke-Checked([string]$what, [scriptblock]$block) {
    & $block
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" }
}

$cliConfig = @()
$localConfig = Join-Path $repo "sim\build\firmware-tools\arduino-cli.yaml"
if (Test-Path $localConfig) { $cliConfig = @("--config-file", $localConfig) }

# Build from a copy without sketch.yaml: its default_port names the Teensy's USB port on this PC,
# and arduino-cli refuses to compile at all when that port is missing (the Teensy is on the Potato).
$work = Join-Path ([IO.Path]::GetTempPath()) "lc-teensy-build"
$sketch = Join-Path $work "Visualizer"
$out = Join-Path $work "out"
Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $sketch | Out-Null
Get-ChildItem (Join-Path $repo "Visualizer") -File | Where-Object Name -ne "sketch.yaml" | Copy-Item -Destination $sketch
Invoke-Checked "compiling Visualizer" {
    & $ArduinoCli @cliConfig compile --fqbn teensy:avr:teensy41 --library (Join-Path $repo "effects") `
        --output-dir $out $sketch
}
$hex = Join-Path $out "Visualizer.ino.hex"
if (-not (Test-Path $hex)) { throw "no firmware file at $hex" }
$sha = (git -C $repo rev-parse --short HEAD).Trim()

Invoke-Checked "SSH login to $target (see Control/deploy/ota/README.md)" { ssh @sshOpts $target "true" }
Invoke-Checked "copying the firmware" { scp @sshOpts $hex "${target}:/tmp/lc-teensy.hex" }
Invoke-Checked "copying the flasher" {
    scp @sshOpts (Join-Path $repo "Control/deploy/ota/flash-teensy.sh") "${target}:/tmp/lc-flash-teensy.sh"
}
# The flasher writes progress to stderr. With "Stop", Windows PowerShell 5.1 turns that into a
# fatal error when output is redirected, killing ssh (and the flash) mid-write.
$ErrorActionPreference = "Continue"
ssh @sshOpts $target "sed -i 's/\r`$//' /tmp/lc-flash-teensy.sh && bash /tmp/lc-flash-teensy.sh /tmp/lc-teensy.hex; rc=`$?; rm -f /tmp/lc-teensy.hex; exit `$rc"
$rc = $LASTEXITCODE
if ($rc -eq 0) { Write-Host "Teensy updated to $sha" -ForegroundColor Green }
else { Write-Host "Teensy not updated (see above)." -ForegroundColor Red }
exit $rc
