#!/usr/bin/env bash
# Build a custom Arch ISO with ArchInstall embedded and auto-started on tty1.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="$ROOT_DIR/out-iso"
RELENG="/usr/share/archiso/configs/releng"

if [ "${EUID:-$(id -u)}" -ne 0 ]; then
    if command -v sudo >/dev/null 2>&1; then
        exec sudo "$0" "$@"
    fi
    echo "Please run as root." >&2
    exit 1
fi

if ! command -v mkarchiso >/dev/null 2>&1; then
    echo ">>> archiso not found; installing archiso ..."
    if ! pacman -S --needed --noconfirm archiso; then
        echo "Failed to install archiso. Try: sudo pacman -Syu archiso" >&2
        exit 1
    fi
fi

if [ ! -d "$RELENG" ]; then
    echo "archiso releng profile not found: $RELENG" >&2
    exit 1
fi

PROFILE="$(mktemp -d /tmp/archinstall-profile.XXXXXX)"
WORK_DIR="$(mktemp -d /tmp/archinstall-work.XXXXXX)"
cleanup() {
    rm -rf "$PROFILE" "$WORK_DIR"
}
trap cleanup EXIT

echo ">>> Preparing archiso profile ..."
cp -a "$RELENG/." "$PROFILE/"

for pkg in python git reflector curl btrfs-progs dosfstools gptfdisk parted bc; do
    if ! grep -qx "$pkg" "$PROFILE/packages.x86_64" 2>/dev/null; then
        echo "$pkg" >> "$PROFILE/packages.x86_64"
    fi
done

echo ">>> Embedding ArchInstall ..."
PROJECT_DIR="$PROFILE/airootfs/root/ArchInstall"
mkdir -p "$PROJECT_DIR"
tar -C "$ROOT_DIR" \
    --exclude=out-iso \
    --exclude=__pycache__ \
    --exclude='*.pyc' \
    --exclude=.ruff_cache \
    -cf - . | tar -C "$PROJECT_DIR" -xf -

mkdir -p "$PROFILE/airootfs/usr/local/bin"
cat > "$PROFILE/airootfs/usr/local/bin/archinstall" << 'EOF'
#!/bin/sh
exec python3 /root/ArchInstall/archinstall.py "$@"
EOF
chmod +x "$PROFILE/airootfs/usr/local/bin/archinstall"

cat > "$PROFILE/airootfs/root/.bash_profile" << 'EOF'
if [ "$(tty)" = "/dev/tty1" ] && [ -z "${ARCHINSTALL_STARTED:-}" ] && [ -f /root/ArchInstall/archinstall.py ]; then
    export ARCHINSTALL_STARTED=1
    cd /root/ArchInstall
    python3 archinstall.py
fi
EOF

# archiso root login shell is zsh, so hook .zlogin as well.
if [ ! -f "$PROFILE/airootfs/root/.zlogin" ]; then
    echo '# zlogin' > "$PROFILE/airootfs/root/.zlogin"
fi
cat >> "$PROFILE/airootfs/root/.zlogin" << 'EOF'

if [ "$(tty)" = "/dev/tty1" ] && [ -z "${ARCHINSTALL_STARTED:-}" ] && [ -f /root/ArchInstall/archinstall.py ]; then
    export ARCHINSTALL_STARTED=1
    cd /root/ArchInstall
    python3 archinstall.py
fi
EOF

chown -R 0:0 "$PROFILE/airootfs"

sed -i 's/^iso_name=.*/iso_name="archinstall"/' "$PROFILE/profiledef.sh"

echo ">>> Building ISO ..."
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
mkarchiso -v -w "$WORK_DIR" -o "$OUT_DIR" "$PROFILE"

echo ">>> ISO ready:"
ls -lh "$OUT_DIR"/*.iso
