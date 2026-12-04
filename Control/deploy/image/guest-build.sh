#!/bin/sh
set -eu
echo "IMAGE STAGE: prepare Linux filesystem tools"
apk add --no-cache e2fsprogs e2fsprogs-extra parted curl util-linux
if [ "$(uname -m)" != "aarch64" ]; then
    modprobe binfmt_misc
    mountpoint -q /proc/sys/fs/binfmt_misc || mount -t binfmt_misc binfmt_misc /proc/sys/fs/binfmt_misc
    if [ "$(sha256sum /usr/bin/qemu-aarch64-static 2>/dev/null | cut -d ' ' -f 1)" != "dce64b2dc6b005485c7aa735a7ea39cb0006bf7e5badc28b324b2cd0c73d883f" ]; then
        if [ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then printf '%s\n' -1 > /proc/sys/fs/binfmt_misc/qemu-aarch64; fi
        curl -fsS http://10.0.2.2:8766/qemu-aarch64-static -o /usr/bin/qemu-aarch64-static
    fi
    chmod 0755 /usr/bin/qemu-aarch64-static
    # ELF64 little-endian AArch64, registered with the opened-interpreter flag for chroots.
    [ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ] || printf '%s\n' ':qemu-aarch64:M::\x7f\x45\x4c\x46\x02\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x02\x00\xb7\x00:\xff\xff\xff\xff\xff\xff\xff\x00\xff\xff\xff\xff\xff\xff\xff\xff\xfe\xff\xff\xff:/usr/bin/qemu-aarch64-static:CF' > /proc/sys/fs/binfmt_misc/register
fi
echo "IMAGE STAGE: expand the image filesystem"
parted -s /dev/vda unit s print
parted -s /dev/vda resizepart 1 100%
e2fsck -fy /dev/vda1 || [ "$?" -le 1 ]
resize2fs /dev/vda1
mkdir -p /mnt/image
modprobe ext4
mount -t ext4 /dev/vda1 /mnt/image
mkdir -p /mnt/image/proc /mnt/image/sys /mnt/image/dev /mnt/image/run
mount -t proc proc /mnt/image/proc
mount --rbind /sys /mnt/image/sys
mount --make-rslave /mnt/image/sys
mount --rbind /dev /mnt/image/dev
mount --make-rslave /mnt/image/dev
mount -t tmpfs tmpfs /mnt/image/run
cp /etc/resolv.conf /mnt/image/etc/resolv.conf.image-builder
if ! [ -e /mnt/image/etc/resolv.conf.original-image ] && ! [ -L /mnt/image/etc/resolv.conf.original-image ]; then
    if [ -e /mnt/image/etc/resolv.conf ] || [ -L /mnt/image/etc/resolv.conf ]; then mv /mnt/image/etc/resolv.conf /mnt/image/etc/resolv.conf.original-image; fi
fi
rm -f /mnt/image/etc/resolv.conf
cp /etc/resolv.conf /mnt/image/etc/resolv.conf
if [ -e /mnt/image/usr/sbin/policy-rc.d ] && ! [ -e /mnt/image/usr/sbin/policy-rc.d.original-image ]; then mv /mnt/image/usr/sbin/policy-rc.d /mnt/image/usr/sbin/policy-rc.d.original-image; fi
printf '#!/bin/sh\nexit 101\n' > /mnt/image/usr/sbin/policy-rc.d
chmod 0755 /mnt/image/usr/sbin/policy-rc.d
for file in provision.sh lightceiling-app.tar.gz lightceiling-password lightceiling-panel.service lightceiling-launch lightceiling-firstboot lightceiling-firstboot.service 99-lightceiling.rules; do
    curl -fsS "http://10.0.2.2:8766/$file" -o "/mnt/image/tmp/$file"
done
echo "IMAGE STAGE: recover any interrupted package configuration"
chroot /mnt/image /usr/bin/env DEBIAN_FRONTEND=noninteractive dpkg --configure -a || chroot /mnt/image /usr/bin/env DEBIAN_FRONTEND=noninteractive apt-get -o Dpkg::Use-Pty=0 -f install -y
chroot /mnt/image /bin/bash /tmp/provision.sh
cp /mnt/image/tmp/lightceiling-panel.png /tmp/lightceiling-panel.png
# Send the verification screenshot and build marker to the host before cleanup.
curl -fsS -X POST --data-binary @/tmp/lightceiling-panel.png http://10.0.2.2:8766/verification.png
test -f /mnt/image/tmp/lightceiling-verified
rm -f /mnt/image/usr/sbin/policy-rc.d
if [ -e /mnt/image/usr/sbin/policy-rc.d.original-image ]; then mv /mnt/image/usr/sbin/policy-rc.d.original-image /mnt/image/usr/sbin/policy-rc.d; fi
rm -f /mnt/image/etc/resolv.conf /mnt/image/etc/resolv.conf.image-builder
if [ -e /mnt/image/etc/resolv.conf.original-image ] || [ -L /mnt/image/etc/resolv.conf.original-image ]; then mv /mnt/image/etc/resolv.conf.original-image /mnt/image/etc/resolv.conf; fi
rm -f /mnt/image/tmp/provision.sh /mnt/image/tmp/lightceiling-app.tar.gz /mnt/image/tmp/lightceiling-panel.png /mnt/image/tmp/lightceiling-verified /mnt/image/tmp/lightceiling-panel.service /mnt/image/tmp/lightceiling-launch /mnt/image/tmp/lightceiling-firstboot /mnt/image/tmp/lightceiling-firstboot.service /mnt/image/tmp/99-lightceiling.rules
sync
umount /mnt/image/run
umount -R /mnt/image/dev
umount -R /mnt/image/sys
umount /mnt/image/proc
umount /mnt/image
e2fsck -fn /dev/vda1
echo "LIGHTCEILING_IMAGE_SUCCESS"
poweroff
