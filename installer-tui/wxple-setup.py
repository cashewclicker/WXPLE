#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows XP Linux Edition Setup — Classic Windows XP text-mode (TUI) disk partitioner and installer."""

import curses
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

SQUASHFS_CANDIDATES = [
    Path("/run/live/medium/live/filesystem.squashfs"),
    Path("/lib/live/mount/medium/live/filesystem.squashfs"),
    Path("/cdrom/live/filesystem.squashfs"),
]
TARGET_MNT = Path("/mnt/wxple-target")


@dataclass
class PartitionInfo:
    name: str
    path: str
    size_bytes: int
    fstype: str
    label: str
    mountpoint: str
    parttype: str = ""


@dataclass
class DiskInfo:
    name: str
    path: str
    size_bytes: int
    model: str
    tran: str
    pttype: str
    partitions: List[PartitionInfo] = field(default_factory=list)


def format_size(size_bytes: int) -> str:
    mb = size_bytes / (1024 * 1024)
    if mb >= 1024:
        return f"{mb / 1024:7.1f} GB"
    return f"{mb:7.0f} MB"


def find_squashfs() -> Optional[Path]:
    for candidate in SQUASHFS_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def live_backing_devices() -> set[str]:
    """Identify block devices backing the live medium so Setup never offers to wipe itself."""
    backed = set()
    try:
        out = subprocess.check_output(
            ["findmnt", "-no", "SOURCE", "/run/live/medium"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if out.startswith("/dev/"):
            backed.add(out)
            pk = subprocess.check_output(
                ["lsblk", "-no", "PKNAME", out], text=True, stderr=subprocess.DEVNULL
            ).strip()
            if pk:
                backed.add("/dev/" + pk)
    except (OSError, subprocess.SubprocessError):
        pass
    return backed


def probe_disks() -> List[DiskInfo]:
    """Enumerate installable physical disks and their partitions via lsblk."""
    excluded = live_backing_devices()
    raw = subprocess.check_output(
        [
            "lsblk",
            "-J",
            "-b",
            "-o",
            "NAME,PATH,SIZE,MODEL,TYPE,PTTYPE,FSTYPE,LABEL,MOUNTPOINT,TRAN,PARTTYPE",
        ],
        text=True,
    )
    data = json.loads(raw)
    disks: List[DiskInfo] = []
    for dev in data.get("blockdevices", []):
        if dev.get("type") != "disk":
            continue
        path = dev.get("path") or f"/dev/{dev['name']}"
        if path in excluded or dev["name"].startswith(("loop", "zram", "sr", "fd")):
            continue
        if int(dev.get("size") or 0) < 4 * 1024**3:
            continue
        parts: List[PartitionInfo] = []
        for child in dev.get("children", []) or []:
            cpath = child.get("path") or f"/dev/{child['name']}"
            parts.append(
                PartitionInfo(
                    name=child["name"],
                    path=cpath,
                    size_bytes=int(child.get("size") or 0),
                    fstype=child.get("fstype") or "unformatted",
                    label=child.get("label") or "",
                    mountpoint=child.get("mountpoint") or "",
                    parttype=(child.get("parttype") or "").lower(),
                )
            )
        disks.append(
            DiskInfo(
                name=dev["name"],
                path=path,
                size_bytes=int(dev.get("size") or 0),
                model=(dev.get("model") or "Disk").strip(),
                tran=(dev.get("tran") or "").upper(),
                pttype=dev.get("pttype") or "none",
                partitions=parts,
            )
        )
    return disks


def partition_path(disk_path: str, index: int) -> str:
    if disk_path[-1].isdigit():
        return f"{disk_path}p{index}"
    return f"{disk_path}{index}"


def plan_guided_gpt(disk_path: str) -> List[Tuple[str, str, str]]:
    """Return parted commands for a hybrid BIOS+UEFI GPT layout on disk_path."""
    return [
        ("bios_grub", "1MiB", "2MiB"),
        ("efi", "2MiB", "514MiB"),
        ("root", "514MiB", "100%"),
    ]


class SetupScreen:
    """Curses renderer emulating the classic Windows XP text-mode blue Setup UI."""

    def __init__(self, stdscr):
        self.stdscr = stdscr
        curses.curs_set(0)
        curses.start_color()
        curses.init_pair(1, curses.COLOR_WHITE, curses.COLOR_BLUE)    # Body text
        curses.init_pair(2, curses.COLOR_CYAN, curses.COLOR_BLUE)     # Header / highlights
        curses.init_pair(3, curses.COLOR_BLACK, curses.COLOR_WHITE)   # Bottom keybar / selected item
        curses.init_pair(4, curses.COLOR_YELLOW, curses.COLOR_BLUE)   # Warnings / highlights
        curses.init_pair(5, curses.COLOR_WHITE, curses.COLOR_RED)     # Caution / error banner
        curses.init_pair(6, curses.COLOR_YELLOW, curses.COLOR_YELLOW) # Solid XP yellow progress fill
        self.stdscr.bkgd(" ", curses.color_pair(1))

    def dims(self) -> Tuple[int, int]:
        return self.stdscr.getmaxyx()

    def draw_chrome(self, title: str, footer: str, right_status: str = "") -> None:
        h, w = self.dims()
        self.stdscr.erase()
        self.stdscr.bkgd(" ", curses.color_pair(1))
        self.stdscr.attron(curses.color_pair(1))
        self.stdscr.addnstr(1, 1, title, w - 3)
        self.stdscr.attroff(curses.color_pair(1))
        rule_w = max(10, min(len(title) + 4, w - 3))
        self.stdscr.hline(2, 1, curses.ACS_HLINE, rule_w)

        self.stdscr.attron(curses.color_pair(3))
        if right_status:
            tag = f"|{right_status}"
            tag_w = min(len(tag), max(16, w // 3))
            left_w = max(0, w - 1 - tag_w)
            bar_text = ("  " + footer).ljust(left_w)[:left_w] + tag[:tag_w].ljust(tag_w)
        else:
            bar_text = ("  " + footer).ljust(w - 1)
        self.stdscr.addnstr(h - 1, 0, bar_text, w - 1)
        self.stdscr.attroff(curses.color_pair(3))

    def draw_box(self, top: int, left: int, height: int, width: int, attr: int = 0) -> None:
        h, w = self.dims()
        if top + height >= h - 1 or left + width >= w or height < 3 or width < 4:
            return
        style = attr or curses.color_pair(1)
        self.stdscr.attron(style)
        self.stdscr.addch(top, left, curses.ACS_ULCORNER)
        self.stdscr.hline(top, left + 1, curses.ACS_HLINE, width - 2)
        self.stdscr.addch(top, left + width - 1, curses.ACS_URCORNER)
        self.stdscr.vline(top + 1, left, curses.ACS_VLINE, height - 2)
        self.stdscr.vline(top + 1, left + width - 1, curses.ACS_VLINE, height - 2)
        self.stdscr.addch(top + height - 1, left, curses.ACS_LLCORNER)
        self.stdscr.hline(top + height - 1, left + 1, curses.ACS_HLINE, width - 2)
        self.stdscr.addch(top + height - 1, left + width - 1, curses.ACS_LRCORNER)
        self.stdscr.attroff(style)

    def welcome_screen(self) -> str:
        while True:
            self.draw_chrome("Windows XP Linux Edition Setup", "ENTER=Continue   L=Live Desktop   R=Recovery Shell   F3=Quit")
            h, w = self.dims()
            lines = [
                "Welcome to Setup.",
                "",
                "This portion of the Setup program prepares Windows XP Linux Edition",
                "(Ubuntu 26.04 LTS + XPlasma Plus) to run on your computer.",
                "",
                "  *  To set up Windows XP Linux Edition now, press ENTER.",
                "",
                "  *  To start a Live Rescue Desktop instead, press L.",
                "",
                "  *  To open a root Recovery Console shell, press R.",
                "",
                "  *  To quit Setup without installing Windows XP Linux Edition, press F3.",
                "",
                "Note: After disk installation completes, your computer will restart into",
                "the Windows XP configuration wizard for network, timezone, user setup, and updates.",
            ]
            for i, line in enumerate(lines):
                if 4 + i < h - 2:
                    attr = curses.A_BOLD if i == 0 else 0
                    self.stdscr.addnstr(4 + i, 4, line, w - 8, curses.color_pair(1) | attr)
            self.stdscr.refresh()
            ch = self.stdscr.getch()
            if ch in (10, 13, curses.KEY_ENTER):
                return "install"
            if ch in (ord("l"), ord("L")):
                return "live"
            if ch in (ord("r"), ord("R")):
                return "shell"
            if ch == curses.KEY_F3:
                if self.confirm_quit():
                    return "quit"

    def confirm_quit(self) -> bool:
        self.draw_chrome("Windows XP Linux Edition Setup", "F3=Quit   ENTER=Return to Setup")
        h, w = self.dims()
        bw = min(68, w - 6)
        bh = 9
        top = max(4, (h - bh) // 2)
        left = max(2, (w - bw) // 2)
        self.draw_box(top, left, bh, bw, curses.color_pair(5) | curses.A_BOLD)
        msgs = [
            "Windows XP Linux Edition is not completely set up on your computer.",
            "If you quit Setup now, you will need to run Setup",
            "again to install Windows XP Linux Edition.",
            "",
            "  * Press ENTER to continue Setup.",
            "  * Press F3 to quit Setup and reboot.",
        ]
        for i, m in enumerate(msgs):
            self.stdscr.addnstr(top + 2 + i, left + 3, m, bw - 6, curses.color_pair(1) | curses.A_BOLD)
        self.stdscr.refresh()
        while True:
            ch = self.stdscr.getch()
            if ch == curses.KEY_F3:
                return True
            if ch in (10, 13, curses.KEY_ENTER, 27):
                return False

    def license_screen(self) -> bool:
        text = [
            "WINDOWS XP LINUX EDITION - SOFTWARE NOTICE",
            "",
            "Windows XP Linux Edition (WXPLE) is an unofficial Ubuntu 26.04 LTS distribution",
            "pre-configured with KDE Plasma, SDDM, Plymouth, Wine, and XPlasma Plus.",
            "",
            "1. Open-Source Components: Ubuntu/Debian packages, Linux kernel, KDE Plasma,",
            "   SDDM, Plymouth, Wine, XPlasma Plus code, and setup scripts are",
            "   distributed under their respective open-source licenses (GPL/LGPL/MIT).",
            "",
            "2. Windows XP Visual Assets: Classic icons, cursors, sounds, fonts, and",
            "   boot/login artwork bundled from XPlasma Plus remain the intellectual",
            "   property of Microsoft Corporation and their respective creators.",
            "",
            "3. Warranty Disclaimer: This software is provided AS IS without warranty.",
            "   Back up important data before modifying disk partitions.",
        ]
        while True:
            self.draw_chrome("Windows XP Linux Edition Licensing", "F8=I Agree   ESC=I Do Not Agree")
            h, w = self.dims()
            for i, line in enumerate(text):
                if 4 + i < h - 3:
                    attr = curses.A_BOLD if i == 0 else 0
                    self.stdscr.addnstr(4 + i, 4, line, w - 8, curses.color_pair(1) | attr)
            self.stdscr.refresh()
            ch = self.stdscr.getch()
            if ch == curses.KEY_F8:
                return True
            if ch == 27:
                return False

    def disk_screen(self) -> Optional[Tuple[str, str, Optional[str]]]:
        """Let the user choose guided whole-disk install or a specific root/EFI partition."""
        selected = 0
        status_msg = ""
        while True:
            disks = probe_disks()
            rows: List[Tuple[str, object]] = []
            for d in disks:
                rows.append(("disk", d))
                if not d.partitions:
                    rows.append(("unpart", d))
                for p in d.partitions:
                    rows.append(("part", (d, p)))

            if selected >= len(rows):
                selected = max(0, len(rows) - 1)

            self.draw_chrome(
                "Windows XP Linux Edition Setup",
                "UP/DOWN=Select   ENTER=Install   C=Create Root Part   D=Delete Part   R=Refresh   ESC=Back",
            )
            h, w = self.dims()
            intro = [
                "The following list shows the existing partitions and unpartitioned space",
                "on this computer. Use the UP and DOWN ARROW keys to select an item:",
                "  * Select a DISK to wipe & use Guided Partitioning (UEFI + BIOS GPT).",
                "  * Or select an existing Linux PARTITION (>= 12 GB) to format as /.",
            ]
            for i, line in enumerate(intro):
                self.stdscr.addnstr(4 + i, 4, line, w - 8)

            box_top = 9
            box_h = max(8, h - box_top - 4)
            box_w = w - 6
            self.draw_box(box_top, 3, box_h, box_w)

            if not rows:
                self.stdscr.addnstr(box_top + 2, 6, "No suitable hard disks (>= 4 GB) detected.", box_w - 8, curses.color_pair(5))
            else:
                visible = box_h - 2
                offset = max(0, selected - visible + 1)
                for idx in range(offset, min(len(rows), offset + visible)):
                    kind, obj = rows[idx]
                    row_y = box_top + 1 + (idx - offset)
                    if kind == "disk":
                        d: DiskInfo = obj
                        label = f"Disk {d.path}  ({format_size(d.size_bytes).strip()}, {d.model}, {d.pttype}) [Guided Wipe]"
                    elif kind == "unpart":
                        label = "    Unpartitioned space (select disk above for guided setup or press C)"
                    else:
                        d, p = obj
                        fs = p.fstype or "raw"
                        lbl = f" [{p.label}]" if p.label else ""
                        label = f"    {p.path:<14} {fs:<12} {format_size(p.size_bytes)}{lbl}"
                    attr = curses.color_pair(3) if idx == selected else curses.color_pair(1)
                    if kind == "disk" and idx != selected:
                        attr |= curses.A_BOLD
                    self.stdscr.addnstr(row_y, 5, label.ljust(box_w - 4), box_w - 4, attr)

            if status_msg:
                self.stdscr.addnstr(h - 3, 4, status_msg, w - 8, curses.color_pair(4) | curses.A_BOLD)
            self.stdscr.refresh()

            ch = self.stdscr.getch()
            status_msg = ""
            if ch == 27:
                return None
            if ch in (ord("r"), ord("R")):
                continue
            if ch == curses.KEY_UP and rows:
                selected = (selected - 1) % len(rows)
            elif ch == curses.KEY_DOWN and rows:
                selected = (selected + 1) % len(rows)
            elif ch in (ord("d"), ord("D")) and rows:
                kind, obj = rows[selected]
                if kind != "part":
                    status_msg = "Select a specific partition to delete."
                    continue
                d, p = obj
                if self.confirm_action(
                    f"Delete partition {p.path} ({format_size(p.size_bytes).strip()})?",
                    "Press L to delete this partition, or ESC to cancel.",
                    ord("l"),
                ):
                    num = re.search(r"(\d+)$", p.name)
                    if num:
                        subprocess.run(["parted", "-s", d.path, "rm", num.group(1)], check=False)
                        status_msg = f"Deleted {p.path}."
            elif ch in (ord("c"), ord("C")) and rows:
                kind, obj = rows[selected]
                d = obj[0] if kind == "part" else obj
                if d.pttype in ("none", ""):
                    subprocess.run(["parted", "-s", d.path, "mklabel", "gpt"], check=False)
                subprocess.run(["parted", "-s", d.path, "mkpart", "primary", "ext4", "514MiB", "100%"], check=False)
                subprocess.run(["partprobe", d.path], check=False)
                time.sleep(0.5)
                status_msg = f"Created partition on {d.path}."
            elif ch in (10, 13, curses.KEY_ENTER) and rows:
                kind, obj = rows[selected]
                if kind == "disk":
                    d = obj
                    if d.size_bytes < 10 * 1024**3:
                        status_msg = "Disk must be at least 10 GB for Windows XP Linux Edition."
                        continue
                    if self.confirm_action(
                        f"ERASE ALL DATA on {d.path} ({d.model}, {format_size(d.size_bytes).strip()}) and install Windows XP Linux Edition?",
                        "Press F to format and begin installation, or ESC to go back.",
                        ord("f"),
                    ):
                        return ("guided", d.path, None)
                elif kind == "part":
                    d, p = obj
                    if p.size_bytes < 10 * 1024**3:
                        status_msg = "Selected root partition must be at least 10 GB."
                        continue
                    efi = next((ep.path for ep in d.partitions if ep.fstype in ("vfat", "fat32") and ep.size_bytes <= 2 * 1024**3), None)
                    if self.confirm_action(
                        f"FORMAT partition {p.path} as ext4 and install Windows XP Linux Edition?",
                        "Press F to format and begin installation, or ESC to go back.",
                        ord("f"),
                    ):
                        return ("partition", p.path, efi)

    def confirm_action(self, question: str, prompt: str, confirm_key: int) -> bool:
        self.draw_chrome("Windows XP Linux Edition Setup - Caution", "Confirm or Cancel")
        h, w = self.dims()
        bw = min(74, w - 6)
        bh = 8
        top = max(4, (h - bh) // 2)
        left = max(2, (w - bw) // 2)
        self.draw_box(top, left, bh, bw, curses.color_pair(5) | curses.A_BOLD)
        self.stdscr.addnstr(top + 2, left + 3, question, bw - 6, curses.color_pair(4) | curses.A_BOLD)
        self.stdscr.addnstr(top + 4, left + 3, prompt, bw - 6, curses.color_pair(1) | curses.A_BOLD)
        self.stdscr.refresh()
        while True:
            ch = self.stdscr.getch()
            if ch in (confirm_key, confirm_key - 32 if 97 <= confirm_key <= 122 else confirm_key):
                return True
            if ch == 27:
                return False

    def draw_progress(self, stage_title: str, detail: str, percent: int, copying_file: str = "") -> None:
        right = f"Copying: {copying_file}" if copying_file else ""
        self.draw_chrome("Windows XP Linux Edition Setup", "", right_status=right)
        h, w = self.dims()
        percent = max(0, min(100, percent))

        intro_lines = [
            "Please wait while Setup copies files",
            "to the Windows XP Linux Edition installation folders.",
            "This might take several minutes to complete.",
        ]
        intro_y = max(4, h // 2 - 7)
        for idx, line in enumerate(intro_lines):
            x = max(2, (w - len(line)) // 2)
            self.stdscr.addnstr(intro_y + idx, x, line, w - 4, curses.color_pair(1) | curses.A_BOLD)

        bw = max(40, min(int(w * 0.82), w - 6))
        bh = 8
        top = max(intro_y + 5, (h - bh) // 2 + 1)
        left = max(2, (w - bw) // 2)
        self.draw_box(top, left, bh, bw, curses.color_pair(1) | curses.A_BOLD)

        self.stdscr.addnstr(top + 1, left + 2, stage_title, bw - 4, curses.color_pair(1) | curses.A_BOLD)
        pct_text = f"{percent}%"
        self.stdscr.addnstr(top + 2, left + (bw - len(pct_text)) // 2, pct_text, len(pct_text), curses.color_pair(1) | curses.A_BOLD)

        # Inner bordered progress bar with solid yellow fill matching XP Setup
        inner_left = left + 5
        inner_w = max(20, bw - 10)
        inner_top = top + 3
        self.draw_box(inner_top, inner_left, 3, inner_w, curses.color_pair(1) | curses.A_BOLD)
        fill_max = inner_w - 2
        filled = int(fill_max * percent / 100)
        if filled > 0:
            self.stdscr.addnstr(inner_top + 1, inner_left + 1, " " * filled, filled, curses.color_pair(6))
        if detail and top + 6 < h - 2:
            self.stdscr.addnstr(top + 6, left + 2, detail, bw - 4, curses.color_pair(1))
        self.stdscr.refresh()

    def reboot_screen(self) -> None:
        for sec in range(15, 0, -1):
            self.draw_chrome("Windows XP Linux Edition Setup", "ENTER=Restart Now")
            h, w = self.dims()
            bw = min(68, w - 6)
            bh = 9
            top = max(5, (h - bh) // 2)
            left = max(2, (w - bw) // 2)
            self.draw_box(top, left, bh, bw)
            self.stdscr.addnstr(top + 2, left + 3, "This portion of Setup has completed successfully.", bw - 6, curses.A_BOLD)
            self.stdscr.addnstr(top + 3, left + 3, "Remove any installation USB/CD if needed before booting from disk.", bw - 6)
            self.stdscr.addnstr(top + 5, left + 3, f"Your computer will restart in {sec} seconds (press ENTER now)...", bw - 6, curses.color_pair(4) | curses.A_BOLD)
            self.stdscr.refresh()
            self.stdscr.timeout(1000)
            ch = self.stdscr.getch()
            if ch in (10, 13, curses.KEY_ENTER):
                break
        self.stdscr.timeout(-1)


def run_cmd(cmd: List[str]) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


def install_system(ui: SetupScreen, mode: str, target: str, efi_part: Optional[str]) -> None:
    squashfs = find_squashfs()
    if not squashfs:
        raise RuntimeError("Live filesystem.squashfs not found on installation media.")

    ui.draw_progress("Preparing disk partitions...", target, 3)
    if mode == "guided":
        disk = target
        run_cmd(["wipefs", "-af", disk])
        run_cmd(["parted", "-s", disk, "mklabel", "gpt"])
        for role, start, end in plan_guided_gpt(disk):
            if role == "bios_grub":
                run_cmd(["parted", "-s", disk, "mkpart", "bios_grub", start, end])
                run_cmd(["parted", "-s", disk, "set", "1", "bios_grub", "on"])
            elif role == "efi":
                run_cmd(["parted", "-s", disk, "mkpart", "EFI", "fat32", start, end])
                run_cmd(["parted", "-s", disk, "set", "2", "esp", "on"])
            else:
                run_cmd(["parted", "-s", disk, "mkpart", "WINXP_LINUX", "ext4", start, end])
        run_cmd(["partprobe", disk])
        time.sleep(1.5)
        efi_dev = partition_path(disk, 2)
        root_dev = partition_path(disk, 3)
        ui.draw_progress("Setup is formatting the EFI partition...", efi_dev, 8)
        run_cmd(["mkfs.fat", "-F32", "-n", "WINXP_EFI", efi_dev])
    else:
        disk = "/dev/" + subprocess.check_output(["lsblk", "-no", "PKNAME", target], text=True).strip()
        root_dev = target
        efi_dev = efi_part

    ui.draw_progress("Setup is formatting the system partition...", root_dev, 14)
    run_cmd(["mkfs.ext4", "-F", "-L", "WinXPLinux", root_dev])

    if TARGET_MNT.exists():
        subprocess.run(["umount", "-R", str(TARGET_MNT)], check=False, stderr=subprocess.DEVNULL)
    TARGET_MNT.mkdir(parents=True, exist_ok=True)
    run_cmd(["mount", root_dev, str(TARGET_MNT)])
    if efi_dev:
        (TARGET_MNT / "boot/efi").mkdir(parents=True, exist_ok=True)
        run_cmd(["mount", efi_dev, str(TARGET_MNT / "boot/efi")])

    try:
        ui.draw_progress("Setup is copying files...", "", 20, "filesystem.squashfs")
        proc = subprocess.Popen(
            ["unsquashfs", "-f", "-n", "-i", "-no-progress", "-d", str(TARGET_MNT), str(squashfs)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        # Stream extracted filenames for the classic bottom-right "|Copying: <file>" status
        expected_bytes = max(squashfs.stat().st_size * 3, 2 * 1024**3)
        last_update = 0.0
        current_file = "filesystem.squashfs"
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            name = os.path.basename(raw_line.strip())
            if name:
                current_file = name[:24]
            now = time.monotonic()
            if now - last_update >= 0.25:
                try:
                    used = shutil.disk_usage(TARGET_MNT).used
                    pct = 20 + min(60, int(60 * used / expected_bytes))
                except OSError:
                    pct = 45
                ui.draw_progress("Setup is copying files...", "", pct, current_file)
                last_update = now
        if proc.wait() != 0:
            raise RuntimeError((proc.stderr.read() if proc.stderr else "") or "unsquashfs failed")

        ui.draw_progress("Setup is configuring system files and fstab...", "/etc/fstab", 83)
        root_uuid = subprocess.check_output(["blkid", "-s", "UUID", "-o", "value", root_dev], text=True).strip()
        fstab = f"# Generated by Windows XP Linux Edition Setup\nUUID={root_uuid} / ext4 errors=remount-ro 0 1\n"
        if efi_dev:
            efi_uuid = subprocess.check_output(["blkid", "-s", "UUID", "-o", "value", efi_dev], text=True).strip()
            fstab += f"UUID={efi_uuid} /boot/efi vfat umask=0077 0 2\n"
        (TARGET_MNT / "etc/fstab").write_text(fstab)

        # Mark installed system for Phase 2 (First-Boot OOBE) and remove live-only state
        (TARGET_MNT / "etc/wxple-oobe-pending").write_text("pending\n")
        for live_only in (
            TARGET_MNT / "etc/systemd/system/wxple-setup.service",
            TARGET_MNT / "etc/systemd/system/multi-user.target.wants/wxple-setup.service",
            TARGET_MNT / "etc/systemd/system/sddm.service.d/wxple-live.conf",
        ):
            if live_only.is_symlink() or live_only.exists():
                live_only.unlink()

        for bind in ("dev", "dev/pts", "proc", "sys"):
            (TARGET_MNT / bind).mkdir(parents=True, exist_ok=True)
            subprocess.run(["mount", "--bind", "/" + bind, str(TARGET_MNT / bind)], check=True)
        if Path("/sys/firmware/efi/efivars").is_dir():
            (TARGET_MNT / "sys/firmware/efi/efivars").mkdir(parents=True, exist_ok=True)
            subprocess.run(["mount", "--bind", "/sys/firmware/efi/efivars", str(TARGET_MNT / "sys/firmware/efi/efivars")], check=False)

        ui.draw_progress("Setup is installing the bootloader and initramfs...", disk, 90)
        chroot_script = [
            "set -e",
            "id live >/dev/null 2>&1 && userdel -r -f live || true",
            "systemctl enable sddm.service || true",
            "systemctl enable wxple-oobe.service || true",
            "systemctl enable wxple-sleep-sddm.service || true",
            "systemctl enable NetworkManager.service || true",
            "update-initramfs -u -k all",
        ]
        if mode == "guided":
            chroot_script.append(f"grub-install --target=i386-pc --recheck {disk} || true")
            if Path("/sys/firmware/efi").is_dir() and efi_dev:
                chroot_script.append("grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=WindowsXPLinux --recheck")
            elif efi_dev:
                chroot_script.append("grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=WindowsXPLinux --no-nvram --removable --recheck || true")
        elif Path("/sys/firmware/efi").is_dir() and efi_dev:
            chroot_script.append("grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=WindowsXPLinux --recheck")
        else:
            chroot_script.append(f"grub-install --target=i386-pc --recheck {disk}")
        # Ubuntu's Secure-Boot-signed grubx64.efi looks for /EFI/ubuntu/grub.cfg
        if efi_dev:
            chroot_script.append(
                "mkdir -p /boot/efi/EFI/ubuntu && "
                "([ -f /boot/efi/EFI/WindowsXPLinux/grub.cfg ] && cp -f /boot/efi/EFI/WindowsXPLinux/grub.cfg /boot/efi/EFI/ubuntu/grub.cfg || "
                "[ -f /boot/efi/EFI/BOOT/grub.cfg ] && cp -f /boot/efi/EFI/BOOT/grub.cfg /boot/efi/EFI/ubuntu/grub.cfg || true)"
            )
        chroot_script.append("update-grub")
        run_cmd(["chroot", str(TARGET_MNT), "bash", "-c", "; ".join(chroot_script)])

        ui.draw_progress("Setup is saving configuration...", "Complete", 100)
        time.sleep(0.6)
    finally:
        subprocess.run(["umount", "-R", str(TARGET_MNT)], check=False, stderr=subprocess.DEVNULL)


def run_tui(stdscr) -> str:
    ui = SetupScreen(stdscr)
    while True:
        action = ui.welcome_screen()
        if action in ("live", "shell", "quit"):
            return action
        if not ui.license_screen():
            continue
        choice = ui.disk_screen()
        if not choice:
            continue
        mode, target, efi = choice
        try:
            install_system(ui, mode, target, efi)
        except Exception as exc:
            ui.draw_chrome("Windows XP Linux Edition Setup — Error", "ENTER=Return to Menu")
            h, w = ui.dims()
            ui.draw_box(5, 3, 9, w - 6, curses.color_pair(5) | curses.A_BOLD)
            ui.stdscr.addnstr(7, 6, "Setup encountered an error during installation:", w - 12, curses.A_BOLD)
            ui.stdscr.addnstr(9, 6, str(exc), w - 12, curses.color_pair(4))
            ui.stdscr.refresh()
            ui.stdscr.getch()
            continue
        ui.reboot_screen()
        return "reboot"


def main() -> int:
    action = curses.wrapper(run_tui)
    if action == "shell":
        os.execv("/bin/bash", ["/bin/bash", "-l"])
    elif action == "live":
        Path("/etc/systemd/system/sddm.service.d/wxple-live.conf").unlink(missing_ok=True)
        subprocess.run(["systemctl", "daemon-reload"], check=False)
        subprocess.run(["systemctl", "start", "sddm.service"], check=False)
        return 0
    elif action in ("reboot", "quit"):
        subprocess.run(["systemctl", "reboot"], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
