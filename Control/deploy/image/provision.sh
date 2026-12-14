#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
echo "IMAGE STAGE: install panel dependencies"
apt-get -o Acquire::PDiffs=false update
apt-get -o Dpkg::Use-Pty=0 install -y --no-install-recommends python3-venv python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets qt6-qpa-plugins python3-mido python3-rtmidi python3-serial fonts-dejavu-core libegl1 libgl1 libgles2 libxkbcommon0 libfontconfig1 libinput10 openssh-server sudo avahi-daemon teensy-loader-cli
echo "IMAGE STAGE: install application and operator account"
id roof >/dev/null 2>&1 || useradd --create-home --shell /bin/bash --comment "LightCeiling operator" roof
for group in video render input audio dialout tty sudo; do
    getent group "$group" >/dev/null || groupadd --system "$group"
    usermod -aG "$group" roof
done
printf 'roof:%s\n' "$(tr -d '\r\n' < /tmp/lightceiling-password)" | chpasswd
passwd -l root
mkdir -p /home/roof/LightCeiling
tar -xzf /tmp/lightceiling-app.tar.gz -C /home/roof/LightCeiling
python3 -m venv --system-site-packages /home/roof/panelvenv
mkdir -p /home/roof/LightCeiling/Control/presets /home/roof/.config/lightceiling
printf 'PANEL_ARGS="--link teensy"\n' > /home/roof/.config/lightceiling/panel.env
chown -R roof:roof /home/roof/LightCeiling /home/roof/panelvenv /home/roof/.config
ln -snf /usr/share/zoneinfo/America/New_York /etc/localtime
printf 'America/New_York\n' > /etc/timezone
printf 'lightceiling\n' > /etc/hostname
sed -i '/^127\.0\.1\.1[[:space:]]/d' /etc/hosts
printf '\n127.0.1.1 lightceiling\n' >> /etc/hosts
install -m 0644 /tmp/lightceiling-panel.service /etc/systemd/system/lightceiling-panel.service
install -m 0755 /tmp/lightceiling-launch /usr/local/bin/lightceiling-launch
install -m 0755 /home/roof/LightCeiling/Control/deploy/panel-watchdog.sh /usr/local/bin/panel-watchdog.sh
install -m 0644 /home/roof/LightCeiling/Control/deploy/panel-watchdog.service /etc/systemd/system/
install -m 0644 /home/roof/LightCeiling/Control/deploy/panel-watchdog.timer /etc/systemd/system/
install -m 0755 /tmp/lightceiling-firstboot /usr/local/bin/lightceiling-firstboot
install -m 0644 /tmp/lightceiling-firstboot.service /etc/systemd/system/
install -m 0644 /tmp/99-lightceiling.rules /etc/udev/rules.d/99-lightceiling.rules
mkdir -p /etc/ssh/sshd_config.d /etc/systemd/journald.conf.d
printf 'PermitRootLogin no\n' > /etc/ssh/sshd_config.d/00-lightceiling.conf
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=32M\n' > /etc/systemd/journald.conf.d/lightceiling.conf
cat > /etc/sudoers.d/99-lightceiling <<'EOF'
roof ALL=(ALL:ALL) ALL
EOF
chmod 0440 /etc/sudoers.d/99-lightceiling
visudo -cf /etc/sudoers
# The image has an account already; skip Armbian's interactive first-login wizard.
rm -f /root/.not_logged_in_yet
systemctl mask getty@tty1.service
systemctl disable systemd-networkd-wait-online.service NetworkManager-wait-online.service 2>/dev/null || true
systemctl enable lightceiling-firstboot.service lightceiling-panel.service panel-watchdog.timer ssh.service avahi-daemon.service
echo "IMAGE STAGE: verify application on ARM64"
cd /home/roof/LightCeiling
runuser -u roof -- /home/roof/panelvenv/bin/python Control/panel/panel_check.py
runuser -u roof -- env QT_QPA_PLATFORM=offscreen /home/roof/panelvenv/bin/python Control/panel/keys_check.py
runuser -u roof -- env QT_QPA_PLATFORM=offscreen /home/roof/panelvenv/bin/python Control/panel/main.py --link none --no-midi --duration 3 --screenshot /tmp/lightceiling-panel.png
QT_QPA_PLATFORM=offscreen /home/roof/panelvenv/bin/python -c "from PySide6 import QtCore; from pathlib import Path; p=Path(QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.PluginsPath))/'platforms'/'libqlinuxfb.so'; assert p.exists(), p; print('PASS: linuxfb Qt plugin installed:', p)"
systemd-analyze verify /etc/systemd/system/lightceiling-panel.service /etc/systemd/system/lightceiling-firstboot.service /etc/systemd/system/panel-watchdog.service /etc/systemd/system/panel-watchdog.timer
echo "IMAGE STAGE: remove build-only data"
apt-get clean
rm -f /etc/ssh/ssh_host_*key /etc/ssh/ssh_host_*key.pub
truncate -s 0 /etc/machine-id
rm -f /var/lib/dbus/machine-id
ln -s /etc/machine-id /var/lib/dbus/machine-id
rm -f /tmp/lightceiling-password
touch /tmp/lightceiling-verified
echo "IMAGE PROVISIONING VERIFIED"
