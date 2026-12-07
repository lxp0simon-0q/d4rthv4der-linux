#!/usr/bin/env bash
# Builds the AUR package "paru-bin" and injects it into the archiso profile.
#
#   ./build-paru.sh archiso
#
# Needs root (makepkg itself refuses to run as root, so a "builder" user is
# created). On GitHub Actions the whole job already runs as root in the Arch
# container, so this just works there.
set -Eeuo pipefail

PROFILE_DIR="${1:-archiso}"
AORFS="${PROFILE_DIR}/airootfs"
WORKDIR="$(mktemp -d /tmp/paru-build.XXXXXX)"

cleanup() { rm -rf "$WORKDIR"; }
trap cleanup EXIT

if [[ $EUID -ne 0 ]]; then
    echo "This script must run as root." >&2
    exit 1
fi

echo "==> Preparing build user"
id builder &>/dev/null || useradd -m -s /bin/bash builder
echo 'builder ALL=(ALL) NOPASSWD: ALL' >/etc/sudoers.d/99-builder
chmod 0440 /etc/sudoers.d/99-builder

chown -R builder:builder "$WORKDIR"

echo "==> Cloning and building paru-bin from the AUR"
sudo -u builder bash -euo pipefail -c "
    cd '$WORKDIR'
    git clone --depth 1 https://aur.archlinux.org/paru-bin.git
    cd paru-bin
    makepkg --noconfirm --nocheck --syncdeps
"

PKGFILE="$(find "$WORKDIR/paru-bin" -maxdepth 1 -name 'paru-bin-*.pkg.tar.*' | head -n1)"
if [[ -z "${PKGFILE}" || ! -f "${PKGFILE}" ]]; then
    echo "ERROR: paru package was not built." >&2
    exit 1
fi
echo "==> Built $(basename "$PKGFILE")"

EXTRACT="${WORKDIR}/extract"
mkdir -p "$EXTRACT"
bsdtar -xf "$PKGFILE" -C "$EXTRACT"

echo "==> Injecting paru into ${AORFS}"
install -Dm755 "${EXTRACT}/usr/bin/paru" "${AORFS}/usr/bin/paru"
install -Dm644 "${EXTRACT}/etc/paru.conf" "${AORFS}/etc/paru.conf"
install -Dm644 "$PKGFILE" "${AORFS}/usr/share/d4rthv4der/paru.pkg.tar.zst"

echo "==> paru injected:"
ls -l "${AORFS}/usr/bin/paru" "${AORFS}/usr/share/d4rthv4der/paru.pkg.tar.zst"
