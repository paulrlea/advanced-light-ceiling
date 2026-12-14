# Updating the Potato over the network

The Potato's panel can be updated from the PC over Wi-Fi or Ethernet. No SD card needed.

```powershell
.\Control\deploy\ota\update-potato.ps1                 # send this checkout's committed code
.\Control\deploy\ota\update-potato.ps1 -Ref paul/main  # a branch or commit
.\Control\deploy\ota\update-potato.ps1 -Rollback       # previous version back
```

What it does:
1. Packs `Control/` as committed in git (uncommitted edits are not sent) and copies it over SSH.
2. On the Potato, `apply-update.sh` unpacks it next to the live copy, keeps the saved presets,
   and starts the new panel offscreen for a moment. If that fails, nothing changes.
3. Swaps it in (`/home/roof/LightCeiling`, old copy kept as `LightCeiling.prev`) and ends the panel
   process; systemd starts the new one within seconds. No sudo needed.
4. If the new panel is not running with a fresh heartbeat after 40 s (and stable for 10 s), the
   previous version goes back by itself.

Updates the panel, DMX and phone-page code. System changes (packages, Wi-Fi, services) still
need a new image. The Teensy firmware is uploaded separately.

## One-time setup

The PC needs an SSH key the Potato trusts. In PowerShell (the second command asks for roof's
password once, from the image's `output\LOGIN.txt`, and to accept the Potato's fingerprint):

```powershell
ssh-keygen -t ed25519 -f $env:USERPROFILE\.ssh\id_ed25519 -N '""'
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh roof@lightceiling.local "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

## Teensy firmware over Wi-Fi

The Teensy stays plugged into the Potato. From the PC:

```powershell
.\Control\deploy\ota\update-teensy.ps1
```

It compiles Visualizer here, copies the `.hex` to the Potato, which asks the Teensy to enter its
bootloader through its serial port and flashes it with `teensy_loader_cli`. The ceiling is dark
for a few seconds; the panel reconnects by itself.

One-time setup (installs `teensy_loader_cli` and bootloader access; asks for roof's password):

```powershell
ssh -t roof@lightceiling.local "sudo bash ~/LightCeiling/Control/deploy/ota/setup-teensy-upload.sh"
```

The setup script reaches the Potato through `update-potato.ps1`, so send a panel update first.
