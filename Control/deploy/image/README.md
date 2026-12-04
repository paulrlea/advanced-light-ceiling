**Current hardware status (2026-11-06):** The replacement Le Potato boots the lighting application successfully, as reported by the user. The previous board's repeated kernel panics may have been a hardware fault. The latest prepared update is `output/lightceiling-lepotato-mk4-fixture-ui-2026-11-06.img`: It includes the latest large-button fixture interface, MIDI laser/setup/scene controls, and MK IV wheels unmapped in Ceiling mode but retained for DMX Manual Aim. The prior working application image is retained separately.

The November image contains the current MK IV controller preset, switchable Ceiling/DMX
pages and manual scanner aiming. Startup uses `--link teensy --controller mk4 --dmx preview`.
Preview does not send live DMX: OLA adapter setup/verification is still a separate step.
Credentials remain in the private `output/LOGIN.txt`. The image is based on the patched
Armbian handoff image below, retaining its boot fixes and automatic card expansion.

# Le Potato SD image

The finished files are written to `output/`. Flash the `.img.xz` file to a 16 GB
or larger microSD card using an image-writing application. Read `output/FLASHING.md`
for setup and `output/LOGIN.txt` for the generated maintenance credentials.

Target: original Libre Computer AML-S905X-CC. The image contains the LightCeiling
control panel; the Teensy must already have the project's LED firmware installed.
The panel starts on the HDMI framebuffer and connects to the Teensy over USB.

## Builder

`build_image.py` runs a temporary ARM64 Alpine VM using portable QEMU on Windows.
It preserves the Armbian image's bootloader, expands its root partition to 4 GiB,
and provisions Debian using `guest-build.sh` and `provision.sh`. Package downloads
need an internet connection. Only the image file is attached to the VM; the
builder does not write a physical SD card.

The local build cache needs:

- Downloads from `prepare.py`, including the ARM64 kernel, initramfs and modloop.
- Extracted Windows QEMU, with the absolute path to `qemu-system-x86_64.exe` in
  `build/qemu-path.txt`. The builder uses the sibling `qemu-system-aarch64.exe`.
- Portable 7-Zip, with its absolute executable path in `build/7zip-path.txt`.

Run `python Control/deploy/image/build_image.py` from the repository root.
After an interrupted provisioning run, use `--resume` to keep the existing raw
image. Stop any previous builder VM first. A completed compressed image is never
overwritten automatically.

The builder runs the existing panel model and keyboard checks under ARM64,
renders an offscreen screenshot, checks the Linux framebuffer plugin and systemd
units, and checks the final ext4 filesystem before compression. This does not
test physical board boot, HDMI, USB serial or MIDI hardware.

`build/` and `output/` are ignored by Git. They contain large images and private
generated credentials. Do not publish those credentials with an image release.

## Boot recovery

The initial 6.18.44 image hit a RAID6 NEON kernel Oops on the physical Le Potato.
Use the recovery image named in `output/FLASHING.md` rather than the original
October 13 image. `boot-repair.sh` records the repair for this specific base
image: skip unused Btrfs/RAID6 early boot probes, regenerate the initramfs and
U-Boot ramdisk, enable verbose boot and tty2, and remove the build-only service
startup guard. It is intended to run as root in the image maintenance VM.

The recovery kernel/initramfs reached systemd under ARM64 emulation, and the
SD-card write was verified by a complete read-back checksum. Physical boot
with the workaround still needs confirmation.

## Initramfs device handoff correction

The RAID6 workaround alone did not fix the subsequent boot failure. The
`init-bottom/udev` script used `set -e`, so a failed `udevadm control --exit`
prevented moving `/dev` into the real root filesystem. That caused the
misleading missing-console/missing-init error. `initramfs-udev-handoff` is the
local override installed at `/etc/initramfs-tools/scripts/init-bottom/udev`.
`boot-repair.sh` now installs the same override before regenerating initramfs.

The latest image is `output/lightceiling-lepotato-handoff-2026-10-14.img.xz`.
A control test with early udev deliberately stopped reproduced the exact error;
the patched handoff booted to systemd with the same injected fault, and the
production ramdisk booted normally without test injection. The installed
ramdisk was compared byte-for-byte with the tested one and its U-Boot CRCs
were verified. Physical-board retesting is still required.
