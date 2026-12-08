#!/usr/bin/env python3
"""Unit tests for WXPLE setup planner, sleep/SDDM configuration, Ubuntu Secure Boot, and scripts."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class WxpleComponentTests(unittest.TestCase):
    def test_setup_partition_planning(self):
        setup = load_module("wxple_setup", ROOT / "installer-tui/wxple-setup.py")
        self.assertEqual(setup.partition_path("/dev/sda", 3), "/dev/sda3")
        self.assertEqual(setup.partition_path("/dev/nvme0n1", 2), "/dev/nvme0n1p2")
        plan = setup.plan_guided_gpt("/dev/vda")
        self.assertEqual([r for r, _, _ in plan], ["bios_grub", "efi", "root"])
        self.assertIn("GB", setup.format_size(32 * 1024**3))
        self.assertIn("MB", setup.format_size(512 * 1024**2))

    def test_sddm_and_sleep_configs(self):
        sddm_conf = (ROOT / "system/etc/sddm.conf.d/90-xp-welcome.conf").read_text()
        self.assertIn("Current=xp-welcome", sddm_conf)
        self.assertIn("ReuseSession=true", sddm_conf)
        self.assertIn("QML_XHR_ALLOW_FILE_READ=1", sddm_conf)

        sleep_svc = (ROOT / "systemd/wxple-sleep-sddm.service").read_text()
        self.assertIn("Before=sleep.target", sleep_svc)
        self.assertIn("/usr/local/libexec/wxple-prepare-sleep", sleep_svc)

        prep_sleep = (ROOT / "system/wxple-prepare-sleep").read_text()
        self.assertIn("SwitchToGreeter", prep_sleep)
        self.assertIn("loginctl lock-session", prep_sleep)

        unlock_script = (ROOT / "system/wxple-unlock-reused-session").read_text()
        self.assertIn("loginctl unlock-session", unlock_script)

    def test_oobe_service_ordering(self):
        oobe_svc = (ROOT / "systemd/wxple-oobe.service").read_text()
        self.assertIn("Before=sddm.service display-manager.service", oobe_svc)
        self.assertIn("ConditionPathExists=/etc/wxple-oobe-pending", oobe_svc)

    def test_internet_explorer_and_wine_configs(self):
        ie_launch = (ROOT / "system/internet-explorer-launch").read_text()
        self.assertIn("/opt/wxple/internet-explorer/firefox/firefox", ie_launch)
        self.assertIn("profile-template", ie_launch)

        ie_brand = (ROOT / "system/ie-title-branding.js").read_text()
        self.assertIn("Microsoft Internet Explorer", ie_brand)

        apply_user = (ROOT / "system/wxple-apply-user-theme").read_text()
        self.assertIn("internet-explorer.desktop", apply_user)
        self.assertIn("widgetStyle", apply_user)
        self.assertIn("NORMALBLUE_INI", apply_user)
        self.assertIn("local.xp.session.desktop", apply_user)
        self.assertIn("LookAndFeelPackage", apply_user)

        first_login = (ROOT / "system/wxple-first-login").read_text()
        self.assertIn('p.addWidget("org.kde.plasma.quicklaunch", g.x + g.width - 1', first_login)

        build_sh = (ROOT / "scripts/build-wxple-iso.sh").read_text()
        self.assertIn("resolute", build_sh)
        self.assertIn("linux-modules-nvidia-580-generic", build_sh)
        self.assertIn("nvidia-driver-580", build_sh)
        self.assertIn("wine32:i386", build_sh)
        self.assertIn("wine64", build_sh)
        self.assertIn("internet-explorer.desktop", build_sh)
        self.assertIn("Windows XP Linux Edition", build_sh)
        self.assertIn("oobe-music.mp3", build_sh)
        self.assertIn("xp-logo.png", build_sh)
        self.assertIn("99-winxp-no-default-kde-themes", build_sh)
        for app_pkg in (
            "systemsettings",
            "plasma-session-wayland",
            "plasma-session-x11",
            "kwin-style-aurorae",
            "ksystemstats",
            "kolourpaint",
            "gwenview",
            "okular",
            "kcalc",
            "kwrite",
            "kate",
            "ark",
            "kde-spectacle",
            "vlc",
            "elisa",
            "libreoffice-writer",
            "claws-mail",
            "kpat",
            "kmines",
            "pinball",
            "plasma-discover",
            "synaptic",
            "q4wine",
            "shim-signed",
            "grub-efi-amd64-signed",
            "EpicGamesLauncher-x86_64.deb",
            "mesa-vulkan-drivers:i386",
            "libgl1:i386",
            "dxvk",
            "lutris",
            "gamemode",
            "mangohud",
            "flatpak",
            "shutdown-logo.png",
            "back.png",
            "forward.png",
            "tpm2-tools",
            "lockdown=integrity",
            "module.sig_enforce=1",
            "/EFI/ubuntu",
        ):
            self.assertIn(app_pkg, build_sh)
        self.assertIn("for extra in mmx64.efi mmx64.efi.signed;", build_sh)
        self.assertIn('if [ "$grub_platform" = "pc" ]; then', build_sh)

        sysctl_conf = (ROOT / "system/etc/sysctl.d/99-winxp-eac-gaming.conf").read_text()
        self.assertIn("kernel.kexec_load_disabled = 1", sysctl_conf)
        self.assertIn("vm.max_map_count = 1048576", sysctl_conf)
        gaming_check = (ROOT / "system/wxple-gaming-check").read_text()
        self.assertIn("mokutil --sb-state", gaming_check)
        self.assertIn("/sys/kernel/security/lockdown", gaming_check)

    def test_oobe_assets_and_music(self):
        self.assertTrue((ROOT / "oobe/xp-logo.png").is_file())
        self.assertTrue((ROOT / "oobe/oobe-music.mp3").is_file())
        oobe_py = (ROOT / "oobe/wxple-oobe.py").read_text()
        self.assertIn("Windows XP Linux Edition", oobe_py)
        self.assertIn("OobeMusicPlayer", oobe_py)
        self.assertIn("xp-logo.png", oobe_py)
        self.assertIn("back.png", oobe_py)
        self.assertIn("forward.png", oobe_py)
        self.assertIn("XPlasma", oobe_py)
        oobe_sh = (ROOT / "oobe/wxple-oobe-launch.sh").read_text()
        self.assertIn('QT_STYLE_OVERRIDE="xplasma"', oobe_sh)


if __name__ == "__main__":
    unittest.main()
