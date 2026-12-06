# Windows XP Linux Edition (WXPLE)

**WXPLE (Windows XP Linux Edition)** is an **Ubuntu 26.04 LTS (Resolute Raccoon)** Linux distribution pre-integrated with **KDE Plasma 6.6**, **SDDM**, **Plymouth**, **Wine**, **Internet Explorer**, **Canonical-signed NVIDIA drivers**, **Epic Games Launcher Preview**, and **XPlasma Plus** for a classic Windows XP experience.

## Key Features

- **Ubuntu 26.04 LTS Base (`amd64`)**: Ships Linux 7.0 (`linux-image-generic`), KDE Plasma 6.6, Qt 6.10, SDDM, Plymouth, Wine (`wine32:i386` + `wine64` + `winetricks` + `q4wine`), Canonical-signed prebuilt NVIDIA kernel modules (`linux-modules-nvidia-580-generic` + `nvidia-driver-580` + `ubuntu-drivers-common`, zero DKMS/MOK required), and the natively compiled `XPlasma-Plus` 1.0.3 runtime (`/opt/wxple/xplasma-runtime`).
- **Preinstalled Desktop App Suite**: Includes **System Settings** (`systemsettings`), **Discover** (+ Flatpak backend) & **Synaptic**, **KWrite** & **Kate**, **KCalc**, **KolourPaint**, **Gwenview**, **Okular**, **Ark** (with `7zip`/`unzip`/`unrar-free`/`cabextract`), **Spectacle**, **KCharSelect**, **KRecorder**, **VLC**, **Elisa**, **LibreOffice** (Writer, Calc, Impress with `libreoffice-kf6`), **Claws Mail**, **KRDC**, **KGet**, **Partition Manager**, **System Monitor**, **Filelight**, and classic games (**KPatience**, **KMines**, **KMahjongg**, **KSudoku**, **Pinball**).
- **Epic Games Launcher, Fortnite (EAC Linux v2) & Secure Boot Support**:
  - Preinstalls the official **Epic Games Launcher Preview** (`epic-games-launcher`), **Lutris**, **Flatpak**, **DXVK**, **GameMode**, **MangoHud**, `winbind`, `libgnutls30t64:i386`, and 32-bit/64-bit Mesa Vulkan/OpenGL drivers (`mesa-vulkan-drivers`, `mesa-vulkan-drivers:i386`, `libvulkan1`, `libvulkan1:i386`, `libgl1-mesa-dri:i386`, `libgl1:i386`).
  - Signs UEFI ISO (`/EFI/ubuntu` + `/EFI/BOOT`) and installed boot paths using Canonical/Microsoft-trusted **`shim-signed`** + **`grub-efi-amd64-signed`** + Canonical-signed **`linux-modules-nvidia-580-generic`** (no local MOK signature needed), uses Ubuntu's built-in **BPF LSM** (`CONFIG_BPF_LSM=y`), enforces `lockdown=integrity module.sig_enforce=1 iommu.passthrough=0 intel_iommu=on`, disables `kexec` (`kernel.kexec_load_disabled = 1`) and raises `vm.max_map_count = 1048576` (`99-winxp-eac-gaming.conf`), and ships `wxple-gaming-check` + `tpm2-tools` / `mokutil`. Note: Fortnite EAC Linux v2 also requires **UEFI Secure Boot**, **TPM 2.0**, and **IOMMU (VT-d / AMD-Vi)** enabled in system firmware.
- **XPlasma Plus Exclusive KDE Theme**: Default KDE/Breeze/Kubuntu look-and-feel, desktop themes, color schemes, and wallpapers are removed and excluded (`99-winxp-no-default-kde-themes`), while `XPlasma` (`libxplasma.so`) and Luna Blue are installed system-wide across both desktop sessions and the OOBE wizard.
- **System-Wide Internet Explorer**: Installs the XPlasma Plus IE6-themed Firefox ESR runtime system-wide under `/opt/wxple/internet-explorer`, renamed to **Internet Explorer** (`/usr/local/bin/internet-explorer`, `internet-explorer.desktop`, `x-www-browser` default) with automatic per-user IE6 profile seeding.
- **Always-Centered Plymouth Bootscreen (`xp-boot`)**: Uses the original `boot.png` (`640×480`) and animated `segment.png` from XPlasma Plus with an updated [xp-boot.script](plymouth/xp-boot/xp-boot.script) that preserves aspect ratio and centers on all resolutions, aspect ratios, multi-monitor layouts, and mid-boot KMS handoffs.
- **Two-Phase Windows XP Style Setup**:
  1. **Text-Mode Setup (`wxple-setup.py`)**: Classic blue-screen TUI on `tty1` with license notice (`F8`), disk/partition manager (`C`/`D`/Guided UEFI+BIOS GPT), yellow progress bar with live `|Copying: <filename>` status, `/etc/fstab` generation, and GRUB installation (`L` for Live Rescue Desktop, `R` for Recovery Shell).
  2. **First-Boot OOBE (`wxple-oobe.py`)**: Windows XP OOBE wizard using the Windows XP logo, XPlasma Plus Qt6 theme, and looping OOBE music (`oobe-music.mp3` via `mpg123`, with Music On/Off toggle) for keyboard layout, Wi-Fi/Ethernet setup, timezone/hostname, user account creation (with XP avatars), and a live `apt-get update && apt-get upgrade` phase.
- **Sleep & Wake to SDDM (`xp-welcome`)**:
  - `wxple-sleep-sddm.service` locks active graphical sessions (`loginctl lock-session`) and switches `Seat0` to the SDDM greeter (`org.freedesktop.DisplayManager.Seat.SwitchToGreeter`) before entering sleep.
  - Wakes directly onto the SDDM `xp-welcome` login screen and unlocks back into the existing running Plasma session (`ReuseSession=true` + `wxple-unlock-reused-session`).

## Building the ISO

Run on any host with Podman:

```bash
./build-iso.sh
```

Outputs `windows-xp-linux-edition-1.0-amd64.iso` (hybrid UEFI + Legacy BIOS).

## Running Tests

```bash
python3 tests/test_plymouth_centering.py -v
python3 tests/test_wxple_components.py -v
```
