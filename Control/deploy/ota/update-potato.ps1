<#
.SYNOPSIS
  Update the panel on the Potato over the network: no SD card, about a minute.

.EXAMPLE
  .\Control\deploy\ota\update-potato.ps1                 # send this checkout's committed code
  .\Control\deploy\ota\update-potato.ps1 -Ref paul/main  # send a branch or commit
  .\Control\deploy\ota\update-potato.ps1 -Rollback       # put the previous version back

Sends the Control/ folder as committed in git (uncommitted edits are not sent), checks it starts
on the Potato before switching, restarts the panel, and puts the previous version back by itself
if the new one doesn't stay up. Saved presets on the Potato are kept.

One-time setup: an SSH key on this PC that the Potato trusts (see Control/deploy/ota/README.md).
#>
param(
    [string]$PotatoHost = "lightceiling.local",
    [string]$User = "roof",
    [string]$Ref = "HEAD",
    [switch]$Rollback
)
$ErrorActionPreference = "Stop"
$repo = (git -C $PSScriptRoot rev-parse --show-toplevel).Trim()
$target = "$User@$PotatoHost"
$sshOpts = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=8")
$applier = Join-Path $repo "Control/deploy/ota/apply-update.sh"

function Invoke-Checked([string]$what, [scriptblock]$block) {
    & $block
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" }
}

Invoke-Checked "SSH login to $target (one-time key setup: see Control/deploy/ota/README.md)" {
    ssh @sshOpts $target "true"
}
Invoke-Checked "copying the updater" { scp @sshOpts $applier "${target}:/tmp/lc-apply-update.sh" }
# A Windows checkout may have turned its line endings into CRLF, which bash rejects.
Invoke-Checked "preparing the updater" { ssh @sshOpts $target "sed -i 's/\r`$//' /tmp/lc-apply-update.sh" }

if ($Rollback) {
    ssh @sshOpts $target "bash /tmp/lc-apply-update.sh --rollback"
    exit $LASTEXITCODE
}

$sha = (git -C $repo rev-parse --short $Ref).Trim()
$dirty = git -C $repo -c core.fileMode=false status --porcelain -- Control
if ($dirty -and $Ref -eq "HEAD") { Write-Warning "Uncommitted changes under Control/ are NOT sent; commit them first to include them." }
$version = "$sha $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
$bundle = Join-Path ([IO.Path]::GetTempPath()) "lc-update-$sha.tar.gz"
Invoke-Checked "packing $Ref" { git -C $repo archive --format=tar.gz -o $bundle $Ref Control }
try {
    Invoke-Checked "copying the update" { scp @sshOpts $bundle "${target}:/tmp/lc-update.tar.gz" }
    ssh @sshOpts $target "bash /tmp/lc-apply-update.sh /tmp/lc-update.tar.gz '$version'; rc=`$?; rm -f /tmp/lc-update.tar.gz; exit `$rc"
    $rc = $LASTEXITCODE
} finally {
    Remove-Item -Force $bundle -ErrorAction SilentlyContinue
}
if ($rc -eq 0) { Write-Host "Potato updated to $version" -ForegroundColor Green }
else { Write-Host "Update not applied (see above). The Potato is running its previous version." -ForegroundColor Red }
exit $rc
