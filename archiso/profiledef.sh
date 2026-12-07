#!/usr/bin/env bash
# shellcheck disable=SC2034

iso_name="d4rthv4der-linux"
iso_label="D4RTHV4DER"
iso_publisher="d4rthv4der Linux"
iso_application="d4rthv4der Linux - Live environment / Installer"
iso_version="$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y.%m.%d)"
install_dir="d4rthv4der"
buildmodes=('iso')
# BIOS/legacy laptops -> syslinux menu, UEFI laptops -> GRUB menu.
# Both menus contain the same two entries: Live and Installer.
bootmodes=('bios.syslinux'
           'uefi.grub')
arch="x86_64"
pacman_conf="pacman.conf"
airootfs_image_type="squashfs"
# zstd compression: much faster to decompress than xz, which matters on a
# 4 GB / i5-4210U laptop.
airootfs_image_tool_options=('-comp' 'zstd' '-Xcompression-level' '19' '-b' '1M')
bootstrap_tarball_compression=('zstd' '-c' '-T0' '--long' '-19')
# Messages stay on the physical screen (tty0) and are also mirrored to the
# first serial port, which is how the CI boot test can read the live boot.
# systemd.firstboot=off: the live ISO has no /etc/machine-id, so systemd
# would otherwise run firstboot and wait on an interactive prompt before
# the tty1 autologin ever starts.
kernel_params_x86_64="quiet loglevel=3 nowatchdog systemd.firstboot=off console=tty0 console=ttyS0,115200"

file_permissions=(
  ["/etc/shadow"]="0:0:400"
  ["/root"]="0:0:700"
  ["/usr/local/bin/d4rthv4der-install"]="0:0:755"
  ["/etc/fish/conf.d/00-d4rthv4der.fish"]="0:0:644"
  # paru is injected by .github/scripts/build-paru.sh during CI builds
  ["/usr/bin/paru"]="0:0:755"
  ["/etc/paru.conf"]="0:0:644"
)
