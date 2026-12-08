#!/bin/bash
set -euo pipefail

# Builds the Windows XP Linux Edition / WXPLE (Ubuntu 26.04 LTS Resolute + XPlasma Plus) hybrid UEFI/BIOS Live & Setup ISO.
# Intended to run inside the Ubuntu 26.04 LTS Podman build container at /work.

WORK_DIR="${WORK_DIR:-/work}"
BUILD_DIR="$WORK_DIR/build"
ROOTFS="$BUILD_DIR/rootfs"
ISO_DIR="$BUILD_DIR/iso"
OUT_ISO="$WORK_DIR/windows-xp-linux-edition-1.0-amd64.iso"
XPLASMA_VERSION="1.0.3"
XPLASMA_URL="https://github.com/andymenard/XPlasma-Plus/releases/download/v${XPLASMA_VERSION}/xplasma-plus-${XPLASMA_VERSION}-installer-kubuntu-26.04-amd64.tar.gz"
XPLASMA_TARBALL="$WORK_DIR/upstream/xplasma-plus-${XPLASMA_VERSION}-installer-kubuntu-26.04-amd64.tar.gz"
XPLASMA_RELEASE="$WORK_DIR/upstream/xplasma-release/XPlasma-Plus-${XPLASMA_VERSION}"
JOBS="${JOBS:-$(nproc)}"

if [ ! -d "$XPLASMA_RELEASE/prebuilt" ]; then
    echo "==> Fetching upstream XPlasma Plus ${XPLASMA_VERSION} (Kubuntu 26.04 amd64) release..."
    rm -rf "$WORK_DIR/upstream/xplasma-release"
    mkdir -p "$WORK_DIR/upstream/xplasma-release"
    if [ ! -f "$XPLASMA_TARBALL" ]; then
        curl -fsSL -o "$XPLASMA_TARBALL" "$XPLASMA_URL"
    fi
    tar -xzf "$XPLASMA_TARBALL" -C "$WORK_DIR/upstream/xplasma-release"
fi

echo "==> [1/7] Bootstrapping Ubuntu 26.04 LTS (Resolute) base system..."
rm -rf "$ROOTFS" "$ISO_DIR"
mkdir -p "$ROOTFS" "$ISO_DIR/live" "$ISO_DIR/boot/grub"

# mmdebstrap cleanly handles unprivileged user-namespace containers while building an Ubuntu rootfs
mmdebstrap \
    --arch=amd64 \
    --variant=minbase \
    --components="main,restricted,universe,multiverse" \
    --include="apt,ca-certificates,gnupg,systemd-sysv,udev,kmod,locales" \
    resolute "$ROOTFS" http://archive.ubuntu.com/ubuntu

echo "==> [2/7] Configuring APT sources and WXPLE identity..."
cat > "$ROOTFS/etc/apt/sources.list" <<'EOF'
deb http://archive.ubuntu.com/ubuntu resolute main restricted universe multiverse
deb http://archive.ubuntu.com/ubuntu resolute-updates main restricted universe multiverse
deb http://security.ubuntu.com/ubuntu resolute-security main restricted universe multiverse
EOF

rm -f "$ROOTFS/etc/os-release" "$ROOTFS/usr/lib/os-release"
cat > "$ROOTFS/usr/lib/os-release" <<'EOF'
PRETTY_NAME="Windows XP Linux Edition 1.0 (WXPLE / Ubuntu 26.04 LTS)"
NAME="Windows XP Linux Edition"
VERSION_ID="1.0"
VERSION="1.0 (WXPLE)"
VERSION_CODENAME=resolute
ID=wxple
ID_LIKE="ubuntu debian"
UBUNTU_CODENAME=resolute
HOME_URL="https://ubuntu.com/"
EOF
ln -sf ../usr/lib/os-release "$ROOTFS/etc/os-release"

echo "wxple" > "$ROOTFS/etc/hostname"
cat > "$ROOTFS/etc/hosts" <<'EOF'
127.0.0.1 localhost
127.0.1.1 wxple
::1 localhost ip6-localhost ip6-loopback
EOF
echo 'WXPLE - Windows XP Linux Edition 1.0 \n \l' > "$ROOTFS/etc/issue"
echo 'WXPLE - Windows XP Linux Edition 1.0' > "$ROOTFS/etc/issue.net"

# Mount pseudo-filesystems for chroot package installation
cleanup_mounts() {
    for mp in dev/pts dev proc sys; do
        if mountpoint -q "$ROOTFS/$mp" 2>/dev/null; then
            umount -R -l "$ROOTFS/$mp" 2>/dev/null || true
        fi
    done
}
trap cleanup_mounts EXIT

mount --bind /dev "$ROOTFS/dev"
mount --bind /dev/pts "$ROOTFS/dev/pts" || mount -t devpts devpts "$ROOTFS/dev/pts" || true
mount -t proc proc "$ROOTFS/proc"
mount -t sysfs sysfs "$ROOTFS/sys"
cp /etc/resolv.conf "$ROOTFS/etc/resolv.conf"

cat > "$ROOTFS/usr/sbin/policy-rc.d" <<'EOF'
#!/bin/sh
exit 101
EOF
chmod +x "$ROOTFS/usr/sbin/policy-rc.d"

# Exclude default KDE/Breeze look-and-feel, desktop themes, color schemes, wallpapers, and SDDM themes before apt-get
mkdir -p "$ROOTFS/etc/dpkg/dpkg.cfg.d"
cat > "$ROOTFS/etc/dpkg/dpkg.cfg.d/99-winxp-no-default-kde-themes" <<'EOF'
path-exclude=/usr/share/plasma/look-and-feel/org.kde.breeze*
path-exclude=/usr/share/plasma/desktoptheme/breeze*
path-exclude=/usr/share/plasma/desktoptheme/air*
path-exclude=/usr/share/plasma/desktoptheme/oxygen*
path-exclude=/usr/share/color-schemes/Breeze*
path-exclude=/usr/share/wallpapers/Next*
path-exclude=/usr/share/sddm/themes/breeze*
path-exclude=/usr/share/sddm/themes/debian-breeze*
path-exclude=/usr/share/sddm/themes/ubuntu*
path-exclude=/usr/share/plasma/look-and-feel/org.kde.kubuntu*
EOF

# Download official Epic Games Launcher Preview (.deb) into rootfs temp for installation
curl -fsSL -o "$ROOTFS/tmp/EpicGamesLauncher-x86_64.deb" \
    "https://launcher-public-service-prod06.ol.epicgames.com/launcher/api/installer/download/EpicGamesLauncher-x86_64.deb"

echo "==> [3/7] Installing Ubuntu kernel, Canonical-signed NVIDIA, KDE Plasma 6, apps, Epic Launcher, Secure Boot, Wine, and XPlasma..."
chroot "$ROOTFS" env DEBIAN_FRONTEND=noninteractive bash -e <<'CHROOT_INSTALL'
dpkg --add-architecture i386
apt-get update

# Pre-seed keyboard & locale defaults so installation is non-interactive
echo "locales locales/locales_to_be_generated multiselect en_US.UTF-8 UTF-8" | debconf-set-selections
echo "locales locales/default_environment_locale select en_US.UTF-8" | debconf-set-selections
echo "sddm shared/default-x-display-manager select sddm" | debconf-set-selections

apt-get install -y --no-install-recommends \
    linux-image-generic \
    linux-firmware \
    linux-modules-nvidia-580-generic \
    nvidia-driver-580 \
    ubuntu-drivers-common \
    live-boot \
    initramfs-tools \
    plymouth \
    plymouth-themes \
    plymouth-label \
    sddm \
    plasma-desktop \
    plasma-workspace \
    plasma-session-wayland \
    plasma-session-x11 \
    systemsettings \
    kinfocenter \
    plasma-systemmonitor \
    ksystemstats \
    ksystemlog \
    kmenuedit \
    kde-config-screenlocker \
    kde-config-sddm \
    libkf6kcmutils-bin \
    libpam-kwallet5 \
    partitionmanager \
    plasma-discover \
    packagekit \
    synaptic \
    kde-config-gtk-style \
    xdg-desktop-portal-kde \
    kwin-wayland \
    kwin-x11 \
    kwin-style-aurorae \
    kscreen \
    powerdevil \
    plasma-pa \
    plasma-nm \
    bluedevil \
    print-manager \
    cups \
    plasma-widgets-addons \
    kio-extras \
    kio-fuse \
    kdenetwork-filesharing \
    smbclient \
    udisks2 \
    kde-cli-tools \
    qt6-tools-dev-tools \
    qt6-image-formats-plugins \
    kimageformat6-plugins \
    ffmpegthumbs \
    kdegraphics-thumbnailers \
    dolphin \
    konsole \
    kwrite \
    kate \
    kcalc \
    kolourpaint \
    gwenview \
    okular \
    poppler-data \
    ark \
    kde-spectacle \
    kcharselect \
    filelight \
    kfind \
    krecorder \
    vlc \
    elisa \
    libreoffice-writer \
    libreoffice-calc \
    libreoffice-impress \
    libreoffice-kf6 \
    libreoffice-qt6 \
    claws-mail \
    kpat \
    kmines \
    kmahjongg \
    ksudoku \
    pinball \
    krdc \
    kget \
    lutris \
    flatpak \
    plasma-discover-backend-flatpak \
    gamemode \
    libgamemode0:i386 \
    mangohud \
    dxvk \
    wine \
    wine32:i386 \
    wine64 \
    fonts-wine \
    winetricks \
    q4wine \
    winbind \
    libgnutls30t64:i386 \
    libsecret-1-0 \
    gnome-keyring \
    xdg-desktop-portal-gtk \
    cabextract \
    7zip \
    unzip \
    zip \
    unrar-free \
    libnss3 \
    libnspr4 \
    libasound2t64 \
    libdbus-glib-1-2 \
    libxt6t64 \
    libx11-xcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    libgbm1 \
    mesa-vulkan-drivers \
    mesa-vulkan-drivers:i386 \
    libvulkan1 \
    libvulkan1:i386 \
    libgl1-mesa-dri \
    libgl1-mesa-dri:i386 \
    libgl1 \
    libgl1:i386 \
    libegl1 \
    vulkan-tools \
    network-manager \
    wpasupplicant \
    openssh-client \
    sudo \
    parted \
    gdisk \
    dosfstools \
    mtools \
    e2fsprogs \
    squashfs-tools \
    grub-efi-amd64 \
    grub-efi-amd64-bin \
    grub-efi-amd64-signed \
    shim-signed \
    mokutil \
    tpm2-tools \
    grub-pc-bin \
    grub2-common \
    os-prober \
    xinit \
    xserver-xorg-core \
    xserver-xorg-video-all \
    xserver-xorg-input-all \
    mesa-utils \
    dbus-bin \
    desktop-file-utils \
    libglib2.0-bin \
    fontconfig \
    pulseaudio-utils \
    pipewire-audio \
    pipewire-pulse \
    wireplumber \
    alsa-utils \
    mpg123 \
    libgtk-3-0t64 \
    libgtk-4-1 \
    gsettings-desktop-schemas \
    python3 \
    python3-pil \
    python3-pyqt6 \
    python3-pyside6.qtcore \
    python3-pyside6.qtdbus \
    qml6-module-qtcore \
    qml6-module-qt-labs-folderlistmodel \
    qml6-module-qtquick-controls \
    qml6-module-qtquick-layouts \
    qml6-module-qtquick-shapes \
    qml6-module-qt5compat-graphicaleffects \
    keyboard-configuration \
    console-setup \
    bash-completion \
    curl \
    wget \
    git \
    htop \
    fastfetch \
    rsync \
    tree \
    less \
    nano \
    vim \
    pciutils \
    usbutils \
    xz-utils \
    zstd

# Install official Epic Games Launcher Preview (.deb) & add Flathub remote
apt-get install -y --no-install-recommends /tmp/EpicGamesLauncher-x86_64.deb
rm -f /tmp/EpicGamesLauncher-x86_64.deb
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo || true

# Install build dependencies temporarily to compile XPlasma native runtime
apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    ninja-build \
    pkg-config \
    libarchive-dev \
    zlib1g-dev \
    liblzma-dev \
    libbz2-dev \
    qt6-base-dev \
    qt6-declarative-dev
CHROOT_INSTALL

echo "==> [4/7] Compiling XPlasma Plus native runtime against Ubuntu 26.04 Qt 6..."
mkdir -p "$ROOTFS/opt/wxple/xplasma-plus" "$ROOTFS/tmp/xplasma-build/src"
cp -a "$XPLASMA_RELEASE/." "$ROOTFS/opt/wxple/xplasma-plus/"
tar -xzf "$XPLASMA_RELEASE/source/xplasma-source.tar.gz" -C "$ROOTFS/tmp/xplasma-build/src"
rm -rf "$ROOTFS/opt/wxple/xplasma-plus/source"

chroot "$ROOTFS" env JOBS="$JOBS" bash -e <<'CHROOT_BUILD'
cmake -S /tmp/xplasma-build/src/xplasma -B /tmp/xplasma-build/out -G Ninja \
    -DQT_MAJOR=6 -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/opt/wxple/xplasma-runtime
cmake --build /tmp/xplasma-build/out --parallel "$JOBS" --target xplasma-runtime
cmake --install /tmp/xplasma-build/out
rm -rf /tmp/xplasma-build
CHROOT_BUILD

# Install prebuilt Plasma 6.6 forked applets and KWin caption effect from the Kubuntu 26.04 release
for prebuilt_rt in "$XPLASMA_RELEASE"/prebuilt/*/runtime/lib/xplasma; do
    [ -d "$prebuilt_rt" ] || continue
    [ -d "$prebuilt_rt/forks" ] && cp -a "$prebuilt_rt/forks" "$ROOTFS/opt/wxple/xplasma-runtime/lib/xplasma/"
    [ -d "$prebuilt_rt/caption" ] && cp -a "$prebuilt_rt/caption" "$ROOTFS/opt/wxple/xplasma-runtime/lib/xplasma/"
done

chroot "$ROOTFS" bash -e <<'CHROOT_WRAPPERS'
# Wrapper scripts preserve applicationDirPath() so xplasma finds xplasma-edit beside it
for bin in xplasma xplasma-edit xplasma-setup; do
    if [ -x "/opt/wxple/xplasma-runtime/bin/$bin" ]; then
        printf '#!/bin/sh\nexec /opt/wxple/xplasma-runtime/bin/%s "$@"\n' "$bin" > "/usr/local/bin/$bin"
        chmod +x "/usr/local/bin/$bin"
    fi
done

# Remove heavy *-dev build dependencies while preserving runtime shared libraries
apt-get purge -y \
    build-essential g++ gcc cmake ninja-build pkg-config \
    libarchive-dev zlib1g-dev liblzma-dev libbz2-dev qt6-base-dev qt6-declarative-dev || true
apt-get autoremove -y --purge || true
apt-get clean
rm -rf /var/lib/apt/lists/*
CHROOT_WRAPPERS

echo "==> [5/7] Installing centered Plymouth xp-boot, SDDM xp-welcome, sleep/wake hooks, and WXPLE Setup/OOBE..."
# Re-apply WXPLE distro branding after all apt-get operations so base-files does not overwrite it
rm -f "$ROOTFS/etc/os-release" "$ROOTFS/usr/lib/os-release"
cat > "$ROOTFS/usr/lib/os-release" <<'EOF'
PRETTY_NAME="Windows XP Linux Edition 1.0 (WXPLE / Ubuntu 26.04 LTS)"
NAME="Windows XP Linux Edition"
VERSION_ID="1.0"
VERSION="1.0 (WXPLE)"
VERSION_CODENAME=resolute
ID=wxple
ID_LIKE="ubuntu debian"
UBUNTU_CODENAME=resolute
HOME_URL="https://ubuntu.com/"
EOF
ln -sf ../usr/lib/os-release "$ROOTFS/etc/os-release"
echo 'WXPLE - Windows XP Linux Edition 1.0 \n \l' > "$ROOTFS/etc/issue"
echo 'WXPLE - Windows XP Linux Edition 1.0' > "$ROOTFS/etc/issue.net"

# Plymouth xp-boot theme (boot + shutdown artwork from XPlasma Plus + centered multi-display script)
mkdir -p "$ROOTFS/usr/share/plymouth/themes/xp-boot" "$ROOTFS/etc/plymouth" "$ROOTFS/usr/share/fonts/truetype/wxple-xp"
cp -f "$XPLASMA_RELEASE/payload/templates/boot/boot.png" "$ROOTFS/usr/share/plymouth/themes/xp-boot/boot.png"
cp -f "$XPLASMA_RELEASE/payload/templates/boot/segment.png" "$ROOTFS/usr/share/plymouth/themes/xp-boot/segment.png"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/20140.png" "$ROOTFS/usr/share/plymouth/themes/xp-boot/shutdown-bar.png"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/125.png" "$ROOTFS/usr/share/plymouth/themes/xp-boot/shutdown-top-line.png"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/126.png" "$ROOTFS/usr/share/plymouth/themes/xp-boot/shutdown-bottom-line.png"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/100.png" "$ROOTFS/usr/share/plymouth/themes/xp-boot/shutdown-glow.png"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/123.png" "$ROOTFS/usr/share/plymouth/themes/xp-boot/shutdown-logo.png"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/tahoma.ttf" "$ROOTFS/usr/share/fonts/truetype/wxple-xp/tahoma.ttf"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/tahomabd.ttf" "$ROOTFS/usr/share/fonts/truetype/wxple-xp/tahomabd.ttf"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/arial.ttf" "$ROOTFS/usr/share/fonts/truetype/wxple-xp/arial.ttf"
cp -f "$XPLASMA_RELEASE/payload/templates/sddm/assets/arialbi.ttf" "$ROOTFS/usr/share/fonts/truetype/wxple-xp/arialbi.ttf"
cp -f "$WORK_DIR/plymouth/xp-boot/xp-boot.plymouth" "$ROOTFS/usr/share/plymouth/themes/xp-boot/xp-boot.plymouth"
cp -f "$WORK_DIR/plymouth/xp-boot/xp-boot.script" "$ROOTFS/usr/share/plymouth/themes/xp-boot/xp-boot.script"
chroot "$ROOTFS" fc-cache -f || true

cat > "$ROOTFS/etc/plymouth/plymouthd.conf" <<'EOF'
[Daemon]
Theme=xp-boot
ShowDelay=0
DeviceTimeout=5
EOF

mkdir -p "$ROOTFS/etc/initramfs-tools/conf.d"
echo "FRAMEBUFFER=y" > "$ROOTFS/etc/initramfs-tools/conf.d/wxple-splash"
for mod in drm simpledrm i915 amdgpu radeon nouveau virtio_gpu bochs qxl vmwgfx; do
    grep -qx "$mod" "$ROOTFS/etc/initramfs-tools/modules" 2>/dev/null || echo "$mod" >> "$ROOTFS/etc/initramfs-tools/modules"
done

chroot "$ROOTFS" bash -e <<'CHROOT_PLYMOUTH'
update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth \
    /usr/share/plymouth/themes/xp-boot/xp-boot.plymouth 100
update-alternatives --set default.plymouth /usr/share/plymouth/themes/xp-boot/xp-boot.plymouth
update-initramfs -u -k all
CHROOT_PLYMOUTH

# SDDM xp-welcome theme & cursor & running-programs status
mkdir -p "$ROOTFS/usr/share/sddm/themes/xp-welcome" \
         "$ROOTFS/usr/share/icons/xp-windows-default" \
         "$ROOTFS/etc/sddm.conf.d" \
         "$ROOTFS/etc/xdg/autostart" \
         "$ROOTFS/etc/tmpfiles.d" \
         "$ROOTFS/usr/local/libexec"
cp -a "$XPLASMA_RELEASE/payload/templates/sddm/." "$ROOTFS/usr/share/sddm/themes/xp-welcome/"
cp -a "$XPLASMA_RELEASE/payload/templates/login-cursor/." "$ROOTFS/usr/share/icons/xp-windows-default/"
cp -f "$XPLASMA_RELEASE/payload/templates/login-status/xp-logon-status" "$ROOTFS/usr/local/libexec/xp-logon-status"
chmod 755 "$ROOTFS/usr/local/libexec/xp-logon-status"
cp -f "$XPLASMA_RELEASE/payload/templates/login-status/xp-logon-status.desktop" "$ROOTFS/etc/xdg/autostart/xp-logon-status.desktop"
cp -f "$XPLASMA_RELEASE/payload/templates/login-status/xp-logonui.conf" "$ROOTFS/etc/tmpfiles.d/xp-logonui.conf"
cp -f "$WORK_DIR/system/etc/sddm.conf.d/90-xp-welcome.conf" "$ROOTFS/etc/sddm.conf.d/90-xp-welcome.conf"

# Sleep & wake-to-SDDM configuration + PAM unlock helper
mkdir -p "$ROOTFS/etc/systemd/logind.conf.d" "$ROOTFS/etc/systemd/sleep.conf.d" "$ROOTFS/etc/systemd/system"
cp -f "$WORK_DIR/system/etc/systemd/logind.conf.d/wxple.conf" "$ROOTFS/etc/systemd/logind.conf.d/wxple.conf"
cp -f "$WORK_DIR/system/etc/systemd/sleep.conf.d/wxple.conf" "$ROOTFS/etc/systemd/sleep.conf.d/wxple.conf"
cp -f "$WORK_DIR/system/wxple-prepare-sleep" "$ROOTFS/usr/local/libexec/wxple-prepare-sleep"
cp -f "$WORK_DIR/system/wxple-unlock-reused-session" "$ROOTFS/usr/local/libexec/wxple-unlock-reused-session"
chmod 755 "$ROOTFS/usr/local/libexec/wxple-prepare-sleep" "$ROOTFS/usr/local/libexec/wxple-unlock-reused-session"

# Wire pam_exec right after @include common-auth in /etc/pam.d/sddm so reused-session unlocks automatically on login
if [ -f "$ROOTFS/etc/pam.d/sddm" ] && ! grep -q "wxple-unlock-reused-session" "$ROOTFS/etc/pam.d/sddm"; then
    python3 - "$ROOTFS/etc/pam.d/sddm" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
lines = p.read_text().splitlines()
out = []
inserted = False
for line in lines:
    out.append(line)
    if not inserted and line.strip() == "@include common-auth":
        out.append("auth    optional        pam_exec.so quiet /usr/local/libexec/wxple-unlock-reused-session")
        inserted = True
if not inserted:
    out.append("auth    optional        pam_exec.so quiet /usr/local/libexec/wxple-unlock-reused-session")
p.write_text("\n".join(out) + "\n")
PY
fi

# Install XPlasma Plus Firefox ESR system-wide as "Internet Explorer"
IE_ROOT="$ROOTFS/opt/wxple/internet-explorer"
rm -rf "$IE_ROOT"
mkdir -p "$IE_ROOT/profile-template" "$IE_ROOT/firefox/distribution" "$ROOTFS/usr/share/applications" "$ROOTFS/usr/share/pixmaps" "$ROOTFS/etc/xdg"
tar -xJf "$XPLASMA_RELEASE/payload/firefox/firefox-linux-amd64.tar.xz" -C "$IE_ROOT"
cp -a "$XPLASMA_RELEASE/payload/firefox/runtime-overrides/." "$IE_ROOT/firefox/"
cat "$WORK_DIR/system/ie-title-branding.js" >> "$IE_ROOT/firefox/ie6-ui.cfg"
cat > "$IE_ROOT/firefox/distribution/policies.json" <<'EOF'
{
  "policies": {
    "DisableAppUpdate": true,
    "DontCheckDefaultBrowser": true
  }
}
EOF
cp -a "$XPLASMA_RELEASE/payload/firefox/profile/." "$IE_ROOT/profile-template/"
cp -a "$XPLASMA_RELEASE/payload/firefox/chrome/." "$IE_ROOT/profile-template/chrome/"
cp -f "$XPLASMA_RELEASE/payload/firefox/chrome/ie6-icons/application-ie.png" "$ROOTFS/usr/share/pixmaps/internet-explorer.png"

cp -f "$WORK_DIR/system/internet-explorer-launch" "$ROOTFS/usr/local/bin/internet-explorer"
chmod 755 "$ROOTFS/usr/local/bin/internet-explorer"

cat > "$ROOTFS/usr/share/applications/internet-explorer.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Internet Explorer
GenericName=Web Browser
Comment=Browse the World Wide Web
Exec=/usr/local/bin/internet-explorer %U
Icon=/usr/share/pixmaps/internet-explorer.png
Terminal=false
Categories=Network;WebBrowser;
MimeType=text/html;application/xhtml+xml;x-scheme-handler/http;x-scheme-handler/https;
StartupNotify=true
StartupWMClass=firefox-esr
X-XPlasma-IE6=true
EOF

cat > "$ROOTFS/usr/share/applications/firefox-esr.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Internet Explorer
Exec=/usr/local/bin/internet-explorer %U
Icon=/usr/share/pixmaps/internet-explorer.png
Terminal=false
Categories=Network;WebBrowser;
NoDisplay=true
StartupWMClass=firefox-esr
X-XPlasma-IE6=true
EOF

cat > "$ROOTFS/etc/xdg/mimeapps.list" <<'EOF'
[Default Applications]
text/html=internet-explorer.desktop;
application/xhtml+xml=internet-explorer.desktop;
x-scheme-handler/http=internet-explorer.desktop;
x-scheme-handler/https=internet-explorer.desktop;
EOF

# Register Wine desktop handler for .exe files if not provided by package
if [ -f "$ROOTFS/usr/share/doc/wine/examples/wine.desktop" ] && [ ! -f "$ROOTFS/usr/share/applications/wine.desktop" ]; then
    cp -f "$ROOTFS/usr/share/doc/wine/examples/wine.desktop" "$ROOTFS/usr/share/applications/wine.desktop"
elif [ ! -f "$ROOTFS/usr/share/applications/wine.desktop" ]; then
    cat > "$ROOTFS/usr/share/applications/wine.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Wine Windows Program Loader
Exec=wine start /unix %f
MimeType=application/x-ms-dos-executable;application/x-msi;application/x-ms-shortcut;
Icon=wine
NoDisplay=true
StartupNotify=true
EOF
fi

chroot "$ROOTFS" bash -e <<'CHROOT_IE'
update-alternatives --install /usr/bin/x-www-browser x-www-browser /usr/local/bin/internet-explorer 100
update-alternatives --set x-www-browser /usr/local/bin/internet-explorer
update-desktop-database /usr/share/applications || true
CHROOT_IE

# Install Setup TUI, OOBE wizard + assets, user theme applicator, and systemd units
mkdir -p "$ROOTFS/opt/wxple/oobe"
cp -f "$WORK_DIR/oobe/xp-logo.png" "$ROOTFS/opt/wxple/oobe/xp-logo.png"
cp -f "$WORK_DIR/oobe/oobe-music.mp3" "$ROOTFS/opt/wxple/oobe/oobe-music.mp3"
cp -f "$XPLASMA_RELEASE/payload/firefox/chrome/ie6-icons/back.png" "$ROOTFS/opt/wxple/oobe/back.png"
cp -f "$XPLASMA_RELEASE/payload/firefox/chrome/ie6-icons/forward.png" "$ROOTFS/opt/wxple/oobe/forward.png"
cp -f "$WORK_DIR/installer-tui/wxple-setup.py" "$ROOTFS/usr/local/bin/wxple-setup.py"
cp -f "$WORK_DIR/oobe/wxple-oobe.py" "$ROOTFS/usr/local/bin/wxple-oobe.py"
cp -f "$WORK_DIR/oobe/wxple-oobe-launch.sh" "$ROOTFS/usr/local/bin/wxple-oobe-launch.sh"
cp -f "$WORK_DIR/system/wxple-apply-user-theme" "$ROOTFS/usr/local/bin/wxple-apply-user-theme"
cp -f "$WORK_DIR/system/wxple-first-login" "$ROOTFS/usr/local/bin/wxple-first-login"
chmod 755 "$ROOTFS/usr/local/bin/wxple-setup.py" \
          "$ROOTFS/usr/local/bin/wxple-oobe.py" \
          "$ROOTFS/usr/local/bin/wxple-oobe-launch.sh" \
          "$ROOTFS/usr/local/bin/wxple-apply-user-theme" \
          "$ROOTFS/usr/local/bin/wxple-first-login"

cp -f "$WORK_DIR/systemd/wxple-setup.service" "$ROOTFS/etc/systemd/system/wxple-setup.service"
cp -f "$WORK_DIR/systemd/wxple-oobe.service" "$ROOTFS/etc/systemd/system/wxple-oobe.service"
cp -f "$WORK_DIR/systemd/wxple-sleep-sddm.service" "$ROOTFS/etc/systemd/system/wxple-sleep-sddm.service"

# Expose XPlasma Qt6 widget style plugin system-wide (including root OOBE)
mkdir -p "$ROOTFS/usr/lib/x86_64-linux-gnu/qt6/plugins/styles"
ln -sf /opt/wxple/xplasma-runtime/lib/xplasma/qt6/styles/libxplasma.so \
    "$ROOTFS/usr/lib/x86_64-linux-gnu/qt6/plugins/styles/libxplasma.so"

# Remove default KDE / Breeze / Kubuntu themes (keep icons/breeze + shells/org.kde.plasma.desktop required by XPlasma)
rm -rf "$ROOTFS/usr/share/plasma/look-and-feel"/org.kde.breeze* \
       "$ROOTFS/usr/share/plasma/look-and-feel"/org.kde.kubuntu* \
       "$ROOTFS/usr/share/plasma/desktoptheme"/breeze* \
       "$ROOTFS/usr/share/plasma/desktoptheme"/air* \
       "$ROOTFS/usr/share/plasma/desktoptheme"/oxygen* \
       "$ROOTFS/usr/share/color-schemes"/Breeze* \
       "$ROOTFS/usr/share/wallpapers"/Next* \
       "$ROOTFS/usr/share/sddm/themes"/breeze* \
       "$ROOTFS/usr/share/sddm/themes"/debian-breeze* \
       "$ROOTFS/usr/share/sddm/themes"/ubuntu* \
       "$ROOTFS/usr/share/sddm/themes"/elarun* \
       "$ROOTFS/usr/share/sddm/themes"/maldives* \
       "$ROOTFS/usr/share/sddm/themes"/maya*

# Build & install XPlasma Plus Luna Blue system-wide and for OOBE (/root)
chroot "$ROOTFS" bash -e <<'CHROOT_XPLASMA_SYS'
/usr/local/bin/wxple-apply-user-theme root
rm -f /root/.config/autostart/wxple-first-login.desktop

HOME=/root QT_QPA_PLATFORM=offscreen /opt/wxple/xplasma-runtime/bin/xplasma build \
    "/root/.local/share/xplasma/assets/themes/XP Presets/Luna Blue.theme" \
    --out /tmp/xp-system-build

mkdir -p /usr/share/color-schemes /usr/share/aurorae/themes /usr/share/plasma/desktoptheme /usr/share/plasma/look-and-feel /usr/share/themes /usr/share/wallpapers/Bliss/contents/images /etc/xdg
[ -d /opt/wxple/xplasma-plus/payload/templates/session ] && cp -a /opt/wxple/xplasma-plus/payload/templates/session /usr/share/plasma/look-and-feel/local.xp.session.desktop
[ -d /opt/wxple/xplasma-plus/payload/templates/welcome-splash ] && cp -a /opt/wxple/xplasma-plus/payload/templates/welcome-splash /usr/share/plasma/look-and-feel/local.xp.welcome.desktop
[ -d /tmp/xp-system-build/color-schemes ] && cp -a /tmp/xp-system-build/color-schemes/. /usr/share/color-schemes/
[ -d /tmp/xp-system-build/aurorae ] && cp -a /tmp/xp-system-build/aurorae/. /usr/share/aurorae/themes/
[ -d /tmp/xp-system-build/desktoptheme ] && cp -a /tmp/xp-system-build/desktoptheme/. /usr/share/plasma/desktoptheme/
[ -d /tmp/xp-system-build/themes ] && cp -a /tmp/xp-system-build/themes/. /usr/share/themes/

if [ -f /opt/wxple/xplasma-plus/payload/assets/hires-wallpapers/Bliss.jpg ]; then
    cp -f /opt/wxple/xplasma-plus/payload/assets/hires-wallpapers/Bliss.jpg /usr/share/wallpapers/Bliss/contents/images/1920x1080.jpg
    cat > /usr/share/wallpapers/Bliss/metadata.json <<'WP_META'
{
  "KPlugin": {
    "Id": "Bliss",
    "Name": "Bliss (Windows XP)"
  }
}
WP_META
fi

COLOR_FILE=$(ls -1 /tmp/xp-system-build/color-schemes/*.colors | head -n 1)
COLOR_ID=$(basename "$COLOR_FILE" .colors)
THEME_ID=$(basename "$(ls -1d /tmp/xp-system-build/desktoptheme/* | head -n 1)")
AURORAE_ID=$(basename "$(ls -1d /tmp/xp-system-build/aurorae/* | head -n 1)")

cp -f /root/.config/xplasmarc /etc/xdg/xplasmarc
for cfg_dir in /etc/xdg /root/.config; do
    mkdir -p "$cfg_dir"
    cat > "$cfg_dir/kdeglobals" <<KDE_CFG
[General]
ColorScheme=$COLOR_ID
BrowserApplication=internet-explorer.desktop
font=Tahoma OS,8,-1,5,400,0,0,0,0,0,0,0,0,0,0,1,,0,0
menuFont=Tahoma OS,8,-1,5,400,0,0,0,0,0,0,0,0,0,0,1,,0,0
smallestReadableFont=Tahoma OS,8,-1,5,400,0,0,0,0,0,0,0,0,0,0,1,,0,0
toolBarFont=Tahoma OS,8,-1,5,400,0,0,0,0,0,0,0,0,0,0,1,,0,0
fixedFont=Lucida Console,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1,,0,0

[KDE]
widgetStyle=XPlasma
LookAndFeelPackage=local.xp.session.desktop

[WM]
activeFont=Trebuchet MS,10,-1,5,700,0,0,0,0,0,0,0,0,0,0,1,,0,0
inactiveFont=Trebuchet MS,10,-1,5,700,0,0,0,0,0,0,0,0,0,0,1,,0,0
KDE_CFG

    cat > "$cfg_dir/plasmarc" <<PLASMA_CFG
[Theme]
name=$THEME_ID
PLASMA_CFG

    cat > "$cfg_dir/kwinrc" <<KWIN_CFG
[org.kde.kdecoration2]
library=org.kde.kwin.aurorae
theme=__aurorae__svg__$AURORAE_ID
KWIN_CFG

    cat > "$cfg_dir/kcminputrc" <<INPUT_CFG
[Mouse]
cursorTheme=xp-windows-default
cursorSize=32
INPUT_CFG
done

rm -rf /tmp/xp-system-build
fc-cache -f || true
CHROOT_XPLASMA_SYS

# GRUB defaults for installed system (including EAC Linux v2 integrity/IOMMU parameters)
mkdir -p "$ROOTFS/etc/default" "$ROOTFS/etc/sysctl.d"
cp -f "$WORK_DIR/system/etc/sysctl.d/99-winxp-eac-gaming.conf" "$ROOTFS/etc/sysctl.d/99-winxp-eac-gaming.conf"
cp -f "$WORK_DIR/system/wxple-gaming-check" "$ROOTFS/usr/local/bin/wxple-gaming-check"
chmod 755 "$ROOTFS/usr/local/bin/wxple-gaming-check"
cat > "$ROOTFS/etc/default/grub" <<'EOF'
GRUB_DEFAULT=0
GRUB_TIMEOUT=3
GRUB_DISTRIBUTOR="Windows XP Linux Edition"
GRUB_CMDLINE_LINUX_DEFAULT="quiet splash"
GRUB_CMDLINE_LINUX="lockdown=integrity module.sig_enforce=1 iommu.passthrough=0 intel_iommu=on"
GRUB_GFXMODE=auto
GRUB_GFXPAYLOAD_LINUX=keep
EOF

# Configure live-only Rescue user ('live' / 'live') & live SDDM condition
mkdir -p "$ROOTFS/etc/systemd/system/sddm.service.d"
cat > "$ROOTFS/etc/systemd/system/sddm.service.d/wxple-live.conf" <<'EOF'
[Unit]
ConditionKernelCommandLine=wxple.live
EOF

chroot "$ROOTFS" bash -e <<'CHROOT_SERVICES'
useradd -m -s /bin/bash -c "WXPLE Live" -G sudo,adm,netdev,video,audio,plugdev live
echo "live:live" | chpasswd
/usr/local/bin/wxple-apply-user-theme live

systemctl enable sddm.service
systemctl enable wxple-setup.service
systemctl enable wxple-sleep-sddm.service
systemctl enable NetworkManager.service
systemctl enable cups.service
CHROOT_SERVICES

rm -f "$ROOTFS/usr/sbin/policy-rc.d"

echo "==> [6/7] Packing SquashFS and kernel/initrd into ISO staging..."
VMLINUZ=$(ls -1 "$ROOTFS"/boot/vmlinuz-* | sort -V | tail -n 1)
INITRD=$(ls -1 "$ROOTFS"/boot/initrd.img-* | sort -V | tail -n 1)
cp -f "$VMLINUZ" "$ISO_DIR/live/vmlinuz"
cp -f "$INITRD" "$ISO_DIR/live/initrd"

cleanup_mounts
trap - EXIT

mksquashfs "$ROOTFS" "$ISO_DIR/live/filesystem.squashfs" \
    -comp xz -Xbcj x86 -b 1M -noappend \
    -wildcards -e "proc/*" "sys/*" "dev/*" "run/*" "tmp/*" "var/tmp/*"

mkdir -p "$ISO_DIR/.disk" "$ISO_DIR/EFI/ubuntu" "$ISO_DIR/boot/grub/i386-pc" "$ISO_DIR/boot/grub/x86_64-efi" "$ISO_DIR/boot/grub/fonts"
echo 'Windows XP Linux Edition 1.0 (WXPLE / Ubuntu 26.04 LTS) - Official amd64' > "$ISO_DIR/.disk/info"

cat > "$ISO_DIR/boot/grub/grub.cfg" <<'EOF'
set default=0
set timeout=5
set gfxmode=auto
set gfxpayload=keep
if [ "$grub_platform" = "pc" ]; then
    insmod all_video
fi

menuentry "Windows XP Linux Edition Setup (Text Mode Installer)" {
    linux /live/vmlinuz boot=live components quiet splash lockdown=integrity module.sig_enforce=1 iommu.passthrough=0 intel_iommu=on
    initrd /live/initrd
}

menuentry "Windows XP Linux Edition Live Rescue Desktop (user: live / pass: live)" {
    linux /live/vmlinuz boot=live components quiet splash wxple.live lockdown=integrity module.sig_enforce=1 iommu.passthrough=0 intel_iommu=on
    initrd /live/initrd
}
EOF

cat > "$ISO_DIR/EFI/ubuntu/grub.cfg" <<'EOF'
search --no-floppy --file --set=root /.disk/info
set prefix=($root)/boot/grub
configfile ($root)/boot/grub/grub.cfg
EOF

echo "==> [7/7] Creating Secure-Boot-signed hybrid UEFI + Legacy BIOS ISO: $OUT_ISO ..."
rm -f "$OUT_ISO"

cp -a /usr/lib/grub/i386-pc/*.mod /usr/lib/grub/i386-pc/*.lst "$ISO_DIR/boot/grub/i386-pc/"
cp -a /usr/lib/grub/x86_64-efi/*.mod /usr/lib/grub/x86_64-efi/*.lst "$ISO_DIR/boot/grub/x86_64-efi/"
[ -f /usr/share/grub/unicode.pf2 ] && cp -f /usr/share/grub/unicode.pf2 "$ISO_DIR/boot/grub/fonts/unicode.pf2"

grub-mkimage -O i386-pc -o "$BUILD_DIR/core.img" -p /boot/grub \
    biosdisk iso9660 part_gpt part_msdos normal boot linux configfile search search_fs_file search_fs_uuid search_label ls all_video gfxterm
cat /usr/lib/grub/i386-pc/cdboot.img "$BUILD_DIR/core.img" > "$ISO_DIR/boot/grub/i386-pc/eltorito.img"
rm -f "$BUILD_DIR/core.img"

# Resolve real signed Ubuntu shim binary inside $ROOTFS (avoiding host-relative /etc/alternatives symlinks)
SHIM_BIN=""
for cand in "$ROOTFS/usr/lib/shim/shimx64.efi.dualsigned" "$ROOTFS/usr/lib/shim/shimx64.efi.signed.latest" "$ROOTFS/usr/lib/shim/shimx64.efi.signed"; do
    if [ -f "$cand" ] && [ ! -L "$cand" ]; then
        SHIM_BIN="$cand"
        break
    fi
done
if [ -z "$SHIM_BIN" ]; then
    echo "ERROR: Could not locate Canonical-signed shimx64.efi inside $ROOTFS/usr/lib/shim" >&2
    exit 1
fi
GCD_BIN="$ROOTFS/usr/lib/grub/x86_64-efi-signed/gcdx64.efi.signed"

# Build FAT16 EFI System Partition image using Canonical/Microsoft-signed shim + signed GRUB CD binary
# Note: omit fbx64.efi (fallback.efi) from live ISO /EFI/BOOT so shim does not trigger reset loops
mkdir -p "$ISO_DIR/EFI/BOOT"
cp -f "$SHIM_BIN" "$ISO_DIR/EFI/BOOT/BOOTX64.EFI"
cp -f "$GCD_BIN" "$ISO_DIR/EFI/BOOT/grubx64.efi"
for extra in mmx64.efi mmx64.efi.signed; do
    if [ -f "$ROOTFS/usr/lib/shim/$extra" ] && [ ! -L "$ROOTFS/usr/lib/shim/$extra" ]; then
        target_name="${extra%.signed}"
        cp -f "$ROOTFS/usr/lib/shim/$extra" "$ISO_DIR/EFI/BOOT/$target_name" || true
    fi
done

rm -f "$ISO_DIR/efi.img"
dd if=/dev/zero of="$ISO_DIR/efi.img" bs=1M count=16 status=none
mkfs.fat -F16 -n WXPLEEFI "$ISO_DIR/efi.img" >/dev/null
mmd -i "$ISO_DIR/efi.img" ::/EFI ::/EFI/BOOT ::/EFI/ubuntu
mcopy -i "$ISO_DIR/efi.img" "$ISO_DIR/EFI/BOOT/"* ::/EFI/BOOT/
mcopy -i "$ISO_DIR/efi.img" "$SHIM_BIN" ::/EFI/ubuntu/shimx64.efi
mcopy -i "$ISO_DIR/efi.img" "$GCD_BIN" ::/EFI/ubuntu/grubx64.efi
mcopy -i "$ISO_DIR/efi.img" "$ISO_DIR/EFI/ubuntu/grub.cfg" ::/EFI/ubuntu/grub.cfg

xorriso -as mkisofs \
    -iso-level 3 \
    -r -V "WINXP_LINUX" -o "$OUT_ISO" -J -joliet-long \
    -b boot/grub/i386-pc/eltorito.img \
    -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
    --grub2-mbr /usr/lib/grub/i386-pc/boot_hybrid.img \
    -eltorito-alt-boot \
    -e efi.img \
    -no-emul-boot \
    -append_partition 2 0xef "$ISO_DIR/efi.img" \
    -isohybrid-gpt-basdat \
    "$ISO_DIR"

echo "==> Done! ISO built at: $OUT_ISO ($(du -h "$OUT_ISO" | cut -f1))"
