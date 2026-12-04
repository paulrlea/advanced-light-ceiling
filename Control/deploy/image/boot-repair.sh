#!/bin/bash
set -euo pipefail
printf 'REPAIR STAGE: configure early boot\n'
mountpoint -q /proc || mount -t proc proc /proc
mountpoint -q /sys || mount -t sysfs sysfs /sys
mount -o remount,rw /
cp -an /boot/armbianEnv.txt /boot/armbianEnv.txt.before-lightceiling-repair
python3 - <<'PY'
from pathlib import Path
p=Path('/boot/armbianEnv.txt')
lines=p.read_text().splitlines()
values={}
for line in lines:
    if '=' in line and not line.startswith('#'):
        key,value=line.split('=',1); values[key]=value
args=[a for a in values.get('extraargs','').split() if not a.startswith(('module_blacklist=','modprobe.blacklist=','systemd.show_status='))]
args += ['module_blacklist=raid6_pq,btrfs','modprobe.blacklist=raid6_pq,btrfs','systemd.show_status=yes']
changes={'verbosity':'7','console':'both','overlay_prefix':'meson','rootdev':'UUID=bc0009df-2de3-47e4-a0ea-f076614f1d9f','rootfstype':'ext4','extraargs':' '.join(args)}
result=[]
for line in lines:
    key=line.split('=',1)[0]
    if key in changes:
        result.append(key+'='+changes.pop(key))
    else: result.append(line)
result.extend(k+'='+v for k,v in changes.items())
p.write_text('\n'.join(result)+'\n')
PY
printf 'blacklist raid6_pq\nblacklist btrfs\n' > /etc/modprobe.d/lightceiling-boot.conf
# This appliance uses ext4. Override the packaged Btrfs scan in the initramfs.
mkdir -p /etc/initramfs-tools/scripts/local-premount
printf '#!/bin/sh\n# LightCeiling root is ext4; do not probe Btrfs or load RAID6 during early boot.\nexit 0\n' > /etc/initramfs-tools/scripts/local-premount/btrfs
chmod 0755 /etc/initramfs-tools/scripts/local-premount/btrfs
systemctl enable getty@tty2.service
if [ -f /usr/sbin/policy-rc.d ] && [ "$(cat /usr/sbin/policy-rc.d)" = "$(printf '#!/bin/sh\nexit 101')" ]; then
    rm /usr/sbin/policy-rc.d
fi
mkdir -p /etc/initramfs-tools/scripts/init-bottom
python3 - <<'PY'
from pathlib import Path
source=Path('/usr/share/initramfs-tools/scripts/init-bottom/udev').read_text()
source=source.replace('udevadm settle --timeout=60\n','udevadm settle --timeout=60 || echo "LightCeiling: udev settle failed; continuing device handoff" >&2\n')
source=source.replace('udevadm control --exit\n','udevadm control --exit || echo "LightCeiling: udevd already stopped; continuing device handoff" >&2\n')
target=Path('/etc/initramfs-tools/scripts/init-bottom/udev')
target.write_text(source)
target.chmod(0o755)
PY
printf 'REPAIR STAGE: rebuild initramfs\n'
update-initramfs -u -k 6.18.44-current-meson64
printf 'REPAIR STAGE: verify init and boot configuration\n'
test -x /sbin/init
test -x /usr/lib/systemd/systemd
systemd-analyze verify /etc/systemd/system/lightceiling-panel.service /etc/systemd/system/lightceiling-firstboot.service
cat /boot/armbianEnv.txt
mkdir -p /tmp/lightceiling-initramfs-check
unmkinitramfs /boot/initrd.img-6.18.44-current-meson64 /tmp/lightceiling-initramfs-check
checkroot=/tmp/lightceiling-initramfs-check
[ ! -d "$checkroot/main" ] || checkroot="$checkroot/main"
grep -q 'do not probe Btrfs' "$checkroot/scripts/local-premount/btrfs"
grep -q 'blacklist raid6_pq' "$checkroot/etc/modprobe.d/lightceiling-boot.conf"
rm -rf /tmp/lightceiling-initramfs-check
sync
mount -o remount,ro /
echo LIGHTCEILING_BOOT_REPAIR_SUCCESS
/sbin/poweroff -f
