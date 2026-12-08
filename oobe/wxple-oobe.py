#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows XP Linux Edition First-Boot OOBE — Network, Timezone, User Creation, and Update Wizard."""

import atexit
import os
import pwd
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    from PyQt6.QtCore import QSize, Qt, QThread, pyqtSignal
    from PyQt6.QtGui import QColor, QFont, QIcon, QPalette, QPixmap
    from PyQt6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMessageBox,
        QPlainTextEdit,
        QProgressBar,
        QPushButton,
        QStackedWidget,
        QStyleFactory,
        QVBoxLayout,
        QWidget,
    )
except ImportError:
    from PySide6.QtCore import QSize, Qt, QThread, Signal as pyqtSignal
    from PySide6.QtGui import QColor, QFont, QIcon, QPalette, QPixmap
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMessageBox,
        QPlainTextEdit,
        QProgressBar,
        QPushButton,
        QStackedWidget,
        QStyleFactory,
        QVBoxLayout,
        QWidget,
    )

AVATAR_DIR = Path("/opt/wxple/xplasma-plus/payload/assets/user-pictures")
OOBE_ASSET_DIR = Path("/opt/wxple/oobe")
OOBE_PENDING = Path("/etc/wxple-oobe-pending")


def asset_path(name: str) -> Path:
    installed = OOBE_ASSET_DIR / name
    if installed.is_file():
        return installed
    return Path(__file__).resolve().parent / name


def run_quiet(cmd: list[str], input_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        input=input_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


XPLASMA_ICON_DIR = Path("/opt/wxple/xplasma-plus/payload/firefox/chrome/ie6-icons")


def nav_icon_path(name: str) -> Path:
    """Resolve OOBE navigation icon purely from XPlasma Plus assets."""
    for cand in (OOBE_ASSET_DIR / name, XPLASMA_ICON_DIR / name):
        if cand.is_file():
            return cand
    return Path(__file__).resolve().parent / name


def make_orb_widget(label_text: str, arrow: str, icon_name: str) -> tuple[QPushButton, QLabel]:
    """Create an XP OOBE navigation button using XPlasma Plus Back/Forward icons."""
    orb = QPushButton()
    orb.setFixedSize(38, 38)
    orb.setCursor(Qt.CursorShape.PointingHandCursor)
    icon_file = nav_icon_path(icon_name)
    if icon_file.is_file():
        pix = QPixmap(str(icon_file)).scaled(
            34,
            34,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        orb.setIcon(QIcon(pix))
        orb.setIconSize(QSize(34, 34))
        orb.setFlat(True)
        orb.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 19px;
                padding: 0px;
            }
            QPushButton:hover {
                background: rgba(255, 228, 120, 55);
            }
            """
        )
    else:
        orb.setText(arrow)
        orb.setStyleSheet(
            """
            QPushButton {
                background: qradialgradient(cx:0.35, cy:0.3, radius:0.7, fx:0.35, fy:0.3,
                    stop:0 #9ce87c, stop:0.55 #42aa2c, stop:1 #1e6e11);
                color: #ffffff;
                border: 2px solid #d7f5cb;
                border-radius: 17px;
                font-size: 16px;
                font-weight: bold;
                padding: 0px;
            }
            QPushButton:hover {
                border: 2px solid #ffe478;
            }
            QPushButton:disabled {
                background: #3d5b9e;
                color: #8aa2d8;
                border: 2px solid #6b88c9;
            }
            """
        )
    lbl = QLabel(label_text)
    lbl.setStyleSheet("color: #ffffff; font-size: 14px; font-weight: bold;")
    return orb, lbl


class OobeMusicPlayer:
    """Loops the Windows XP OOBE music in the background while OOBE is active."""

    def __init__(self, track: Path):
        self.track = track
        self.proc: subprocess.Popen | None = None
        self.muted = False
        atexit.register(self.stop)

    def start(self) -> None:
        if self.muted or not self.track.is_file():
            return
        if self.proc and self.proc.poll() is None:
            return
        candidates = [
            ["mpg123", "-q", "--loop", "-1", str(self.track)],
            ["ffplay", "-nodisp", "-loglevel", "quiet", "-loop", "0", str(self.track)],
            ["cvlc", "--intf", "dummy", "--loop", "--quiet", str(self.track)],
        ]
        for cmd in candidates:
            if shutil.which(cmd[0]):
                try:
                    self.proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    return
                except OSError:
                    self.proc = None

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def toggle(self) -> bool:
        self.muted = not self.muted
        if self.muted:
            self.stop()
        else:
            self.start()
        return not self.muted


class AptUpdateWorker(QThread):
    progress = pyqtSignal(int, str)
    log_line = pyqtSignal(str)
    finished_ok = pyqtSignal(bool, str)

    def __init__(self):
        super().__init__()
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        self.progress.emit(5, "Checking package lists (apt-get update)...")
        proc = subprocess.Popen(
            ["apt-get", "update"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            if self._cancelled:
                proc.terminate()
                self.finished_ok.emit(False, "Update cancelled by user.")
                return
            self.log_line.emit(line.rstrip())
        if proc.wait() != 0:
            self.finished_ok.emit(False, "Could not reach WXPLE/Ubuntu repositories. Check your network or click Skip.")
            return

        self.progress.emit(25, "Downloading and installing Windows XP Linux Edition updates...")
        proc = subprocess.Popen(
            [
                "apt-get",
                "upgrade",
                "-y",
                "-o",
                "Dpkg::Options::=--force-confdef",
                "-o",
                "Dpkg::Options::=--force-confold",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        pct = 25
        assert proc.stdout is not None
        for line in proc.stdout:
            if self._cancelled:
                proc.terminate()
                self.finished_ok.emit(False, "Update cancelled by user.")
                return
            line = line.rstrip()
            self.log_line.emit(line)
            if line.startswith(("Get:", "Fetched ")):
                pct = min(55, pct + 2)
            elif line.startswith(("Unpacking ", "Preparing ")):
                pct = min(78, pct + 2)
            elif line.startswith(("Setting up ", "Processing triggers")):
                pct = min(96, pct + 2)
            self.progress.emit(pct, "Installing WXPLE & KDE Plasma updates...")
        if proc.wait() != 0:
            self.finished_ok.emit(False, "Package upgrade returned an error. You can retry or click Skip.")
            return
        self.progress.emit(100, "Windows XP Linux Edition is up to date.")
        self.finished_ok.emit(True, "All available system updates have been installed.")


class WinXpOobe(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Welcome to Windows XP Linux Edition")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.worker: AptUpdateWorker | None = None
        self.user_created = False
        self.selected_avatar = ""
        self.music = OobeMusicPlayer(asset_path("oobe-music.mp3"))
        self._build_ui()
        self._load_initial_data()
        self.music.start()

    def closeEvent(self, event):
        self.music.stop()
        super().closeEvent(event)

    def _build_ui(self):
        # Keep controls unstyled by QSS so XPlasma Plus (xplasma Qt6 style) paints widgets natively;
        # apply XP OOBE colors only to the outer shell frames and headings.
        self.setStyleSheet(
            """
            QWidget#Root {
                background-color: #00309c;
                color: #ffffff;
                font-family: "Tahoma OS", "Tahoma", "Arial", sans-serif;
                font-size: 13px;
            }
            QFrame#TopBar {
                background-color: #00309c;
                border-bottom: 2px solid #7697e6;
            }
            QFrame#BodyArea {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #5a7edc, stop:0.45 #4b72d4, stop:1 #2f59c4);
            }
            QFrame#BottomBar {
                background-color: #00309c;
                border-top: 2px solid #ee9f3b;
            }
            QLabel#Heading {
                font-family: "Arial", "Tahoma OS", sans-serif;
                font-size: 28px;
                font-weight: bold;
                color: #ffffff;
            }
            QLabel#SubHeading {
                font-size: 13px;
                color: #eef4ff;
            }
            QLabel#FieldLabel {
                color: #ffffff;
                font-size: 13px;
            }
            QPushButton#LinkBtn {
                background: transparent;
                color: #dce8ff;
                border: none;
                font-size: 13px;
                font-weight: bold;
                text-decoration: underline;
                padding: 4px 10px;
            }
            QPushButton#LinkBtn:hover {
                color: #ffe478;
            }
            """
        )
        self.setObjectName("Root")

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(78)
        top_l = QHBoxLayout(top_bar)
        top_l.setContentsMargins(30, 10, 30, 10)
        top_l.setSpacing(14)

        logo_lbl = QLabel()
        logo_file = asset_path("xp-logo.png")
        if logo_file.is_file():
            pix = QPixmap(str(logo_file)).scaledToHeight(56, Qt.TransformationMode.SmoothTransformation)
            logo_lbl.setPixmap(pix)
        else:
            logo_lbl.setText("Windows XP")
            logo_lbl.setFont(QFont("Arial", 22, QFont.Weight.Bold))
            logo_lbl.setStyleSheet("color: #ffffff;")
        top_l.addWidget(logo_lbl)

        edition_lbl = QLabel("Linux Edition")
        edition_lbl.setStyleSheet("color: #c8dcff; font-family: 'Tahoma OS', 'Tahoma', sans-serif; font-size: 13px; font-weight: bold; margin-top: 24px;")
        top_l.addWidget(edition_lbl)

        top_l.addStretch()
        self.step_label = QLabel("")
        self.step_label.setStyleSheet("color: #b7cffc; font-size: 12px;")
        top_l.addWidget(self.step_label)
        root_layout.addWidget(top_bar)

        body = QFrame()
        body.setObjectName("BodyArea")
        body_l = QVBoxLayout(body)
        body_l.setContentsMargins(110, 38, 110, 26)
        self.stack = QStackedWidget()
        body_l.addWidget(self.stack)
        root_layout.addWidget(body, 1)

        bottom_bar = QFrame()
        bottom_bar.setObjectName("BottomBar")
        bottom_bar.setFixedHeight(70)
        bot_l = QHBoxLayout(bottom_bar)
        bot_l.setContentsMargins(34, 12, 34, 12)

        self.btn_back, self.lbl_back = make_orb_widget("Back", "\u2190", "back.png")
        self.btn_back.clicked.connect(self._go_back)
        bot_l.addWidget(self.btn_back)
        bot_l.addSpacing(8)
        bot_l.addWidget(self.lbl_back)

        bot_l.addStretch()

        self.btn_music = QPushButton("Music: On")
        self.btn_music.setObjectName("LinkBtn")
        self.btn_music.clicked.connect(self._toggle_music)
        bot_l.addWidget(self.btn_music)
        bot_l.addSpacing(12)

        self.btn_skip = QPushButton("Skip")
        self.btn_skip.setObjectName("LinkBtn")
        self.btn_skip.clicked.connect(self._go_skip)
        bot_l.addWidget(self.btn_skip)
        bot_l.addSpacing(18)

        self.btn_next, self.lbl_next = make_orb_widget("Next", "\u2192", "forward.png")
        self.btn_next.clicked.connect(self._go_next)
        bot_l.addWidget(self.lbl_next)
        bot_l.addSpacing(8)
        bot_l.addWidget(self.btn_next)
        root_layout.addWidget(bottom_bar)

        self._build_welcome_page()
        self._build_network_page()
        self._build_timezone_page()
        self._build_user_page()
        self._build_update_page()
        self._update_nav()

    def _toggle_music(self):
        playing = self.music.toggle()
        self.btn_music.setText("Music: On" if playing else "Music: Off")

    def _field_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("FieldLabel")
        return lbl

    def _build_welcome_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setSpacing(14)
        h = QLabel("Welcome to Windows XP Linux Edition!")
        h.setObjectName("Heading")
        s = QLabel(
            "Thank you for installing Windows XP Linux Edition.\n\n"
            "Before you begin using your computer, this setup will guide you through\n"
            "configuring your internet connection, time zone, user account, and system updates."
        )
        s.setObjectName("SubHeading")
        l.addWidget(h)
        l.addWidget(s)
        l.addSpacing(18)
        form = QGridLayout()
        form.setHorizontalSpacing(18)
        form.addWidget(self._field_label("Keyboard layout:"), 0, 0)
        self.kbd_combo = QComboBox()
        for code, desc in [
            ("us", "US English (us)"),
            ("gb", "UK English (gb)"),
            ("de", "German (de)"),
            ("fr", "French (fr)"),
            ("es", "Spanish (es)"),
            ("in", "Indian English (in)"),
        ]:
            self.kbd_combo.addItem(desc, code)
        self.kbd_combo.setFixedWidth(300)
        form.addWidget(self.kbd_combo, 0, 1)
        form.setColumnStretch(2, 1)
        l.addLayout(form)
        l.addStretch()
        self.stack.addWidget(w)

    def _build_network_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setSpacing(10)
        h = QLabel("Will this computer connect to the Internet?")
        h.setObjectName("Heading")
        s = QLabel("Select a Wi-Fi network or verify your Ethernet link so Windows XP Linux Edition can download updates, or click Skip.")
        s.setObjectName("SubHeading")
        l.addWidget(h)
        l.addWidget(s)

        self.net_status = QLabel("Checking network interfaces...")
        self.net_status.setStyleSheet("font-weight: bold; color: #ffe98a;")
        l.addWidget(self.net_status)

        row = QHBoxLayout()
        btn_scan = QPushButton("Refresh / Scan Wi-Fi")
        btn_scan.clicked.connect(self._refresh_network)
        row.addWidget(btn_scan)
        row.addStretch()
        l.addLayout(row)

        self.wifi_list = QListWidget()
        self.wifi_list.setMaximumHeight(200)
        l.addWidget(self.wifi_list)

        pw_row = QHBoxLayout()
        pw_row.addWidget(self._field_label("Network key:"))
        self.wifi_pw = QLineEdit()
        self.wifi_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.wifi_pw.setFixedWidth(260)
        btn_conn = QPushButton("Connect")
        btn_conn.clicked.connect(self._connect_wifi)
        pw_row.addWidget(self.wifi_pw)
        pw_row.addWidget(btn_conn)
        pw_row.addStretch()
        l.addLayout(pw_row)
        l.addStretch()
        self.stack.addWidget(w)

    def _build_timezone_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setSpacing(10)
        h = QLabel("What is your time zone and computer name?")
        h.setObjectName("Heading")
        s = QLabel("Choose your local time zone and computer name on the network.")
        s.setObjectName("SubHeading")
        l.addWidget(h)
        l.addWidget(s)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        grid.addWidget(self._field_label("Computer name:"), 0, 0)
        self.hostname_edit = QLineEdit("winxp-linux")
        self.hostname_edit.setFixedWidth(280)
        grid.addWidget(self.hostname_edit, 0, 1)

        grid.addWidget(self._field_label("Search time zone:"), 1, 0)
        self.tz_filter = QLineEdit()
        self.tz_filter.setPlaceholderText("e.g. America/New_York, Asia/Kolkata, Europe/London")
        self.tz_filter.setFixedWidth(360)
        self.tz_filter.textChanged.connect(self._filter_timezones)
        grid.addWidget(self.tz_filter, 1, 1)
        grid.setColumnStretch(2, 1)
        l.addLayout(grid)

        self.tz_list = QListWidget()
        self.tz_list.setMaximumHeight(200)
        l.addWidget(self.tz_list)
        l.addStretch()
        self.stack.addWidget(w)

    def _build_user_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setSpacing(12)
        h = QLabel("Who will use this computer?")
        h.setObjectName("Heading")
        s = QLabel(
            "Type your name and choose a password below. Windows XP Linux Edition will create\n"
            "your personal account and configure the XPlasma Plus desktop and Internet Explorer."
        )
        s.setObjectName("SubHeading")
        l.addWidget(h)
        l.addWidget(s)

        body_row = QHBoxLayout()
        body_row.setSpacing(36)
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(10)

        self.full_name = QLineEdit()
        self.full_name.setFixedWidth(260)
        self.full_name.textChanged.connect(self._autofill_username)

        self.username = QLineEdit()
        self.username.setFixedWidth(260)

        self.pw1 = QLineEdit()
        self.pw1.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw1.setFixedWidth(260)

        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw2.setFixedWidth(260)

        grid.addWidget(self._field_label("Your name:"), 0, 0)
        grid.addWidget(self.full_name, 0, 1)
        grid.addWidget(self._field_label("Username:"), 1, 0)
        grid.addWidget(self.username, 1, 1)
        grid.addWidget(self._field_label("Password:"), 2, 0)
        grid.addWidget(self.pw1, 2, 1)
        grid.addWidget(self._field_label("Confirm password:"), 3, 0)
        grid.addWidget(self.pw2, 3, 1)

        self.is_admin = QCheckBox("Computer administrator (sudo access)")
        self.is_admin.setObjectName("XpCheck")
        self.is_admin.setChecked(True)
        # Keep checkbox unstyled by QSS so XPlasma's luna.msstyles renders the XP checkmark natively,
        # while setting WindowText white via QPalette for readability on the blue OOBE body.
        pal = self.is_admin.palette()
        pal.setColor(QPalette.ColorRole.WindowText, QColor("#ffffff"))
        self.is_admin.setPalette(pal)
        grid.addWidget(self.is_admin, 4, 1)

        body_row.addLayout(grid)

        avatar_col = QVBoxLayout()
        avatar_col.addWidget(self._field_label("Account picture:"))
        self.avatar_list = QListWidget()
        self.avatar_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.avatar_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.avatar_list.setMovement(QListWidget.Movement.Static)
        self.avatar_list.setSpacing(6)
        self.avatar_list.setMaximumHeight(200)
        self.avatar_list.currentItemChanged.connect(self._on_avatar_selected)
        avatar_col.addWidget(self.avatar_list)
        body_row.addLayout(avatar_col, 1)

        l.addLayout(body_row)
        l.addStretch()
        self.stack.addWidget(w)

    def _build_update_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setSpacing(12)
        h = QLabel("Updating Windows XP Linux Edition")
        h.setObjectName("Heading")
        s = QLabel("Checking Ubuntu 26.04 LTS repositories for available system and security updates...")
        s.setObjectName("SubHeading")
        l.addWidget(h)
        l.addWidget(s)

        self.update_status = QLabel("Ready to check for updates.")
        self.update_status.setStyleSheet("font-weight: bold; color: #ffe98a;")
        l.addWidget(self.update_status)

        self.update_bar = QProgressBar()
        self.update_bar.setRange(0, 100)
        l.addWidget(self.update_bar)

        self.update_log = QPlainTextEdit()
        self.update_log.setReadOnly(True)
        self.update_log.setMaximumHeight(210)
        l.addWidget(self.update_log)

        btn_row = QHBoxLayout()
        self.btn_retry_update = QPushButton("Retry Updates")
        self.btn_retry_update.clicked.connect(self._start_updates)
        self.btn_retry_update.setVisible(False)
        btn_row.addWidget(self.btn_retry_update)
        btn_row.addStretch()
        l.addLayout(btn_row)
        l.addStretch()
        self.stack.addWidget(w)

    def _load_initial_data(self):
        tz_res = run_quiet(["timedatectl", "list-timezones"])
        self.all_timezones = [t for t in tz_res.stdout.splitlines() if t] or ["UTC"]
        self._filter_timezones("")
        if AVATAR_DIR.is_dir():
            for img in sorted(AVATAR_DIR.iterdir()):
                if img.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp"}:
                    item = QListWidgetItem(
                        QIcon(QPixmap(str(img)).scaled(48, 48, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)),
                        img.stem,
                    )
                    item.setData(Qt.ItemDataRole.UserRole, str(img))
                    self.avatar_list.addItem(item)
            if self.avatar_list.count() > 0:
                self.avatar_list.setCurrentRow(0)
        self._refresh_network()

    def _on_avatar_selected(self, current, _prev):
        if current:
            self.selected_avatar = current.data(Qt.ItemDataRole.UserRole) or ""

    def _autofill_username(self, text: str):
        if self.user_created:
            return
        slug = re.sub(r"[^a-z0-9_-]", "", text.lower().split()[0]) if text.strip() else ""
        if slug and slug[0].isdigit():
            slug = "u" + slug
        self.username.setText(slug[:24])

    def _filter_timezones(self, needle: str):
        self.tz_list.clear()
        q = needle.strip().lower()
        matches = [t for t in self.all_timezones if q in t.lower()][:250]
        self.tz_list.addItems(matches)
        if matches:
            self.tz_list.setCurrentRow(0)

    def _refresh_network(self):
        dev = run_quiet(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev"])
        connected = [line for line in dev.stdout.splitlines() if ":connected:" in line]
        if connected:
            self.net_status.setText("Connected: " + " | ".join(connected))
        else:
            self.net_status.setText("Not connected. Select a Wi-Fi network below or click Skip.")

        self.wifi_list.clear()
        wifi = run_quiet(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "yes"])
        seen = set()
        for line in wifi.stdout.splitlines():
            parts = line.split(":")
            if len(parts) < 4:
                continue
            in_use, ssid, sig, sec = parts[0], parts[1], parts[2], parts[3]
            if not ssid or ssid in seen:
                continue
            seen.add(ssid)
            mark = "* " if in_use.strip() == "*" else ""
            item = QListWidgetItem(f"{mark}{ssid}  ({sig}%  {sec or 'Open'})")
            item.setData(Qt.ItemDataRole.UserRole, ssid)
            self.wifi_list.addItem(item)

    def _connect_wifi(self):
        item = self.wifi_list.currentItem()
        if not item:
            QMessageBox.warning(self, "Wi-Fi", "Please select a Wi-Fi network first.")
            return
        ssid = item.data(Qt.ItemDataRole.UserRole)
        pw = self.wifi_pw.text()
        self.net_status.setText(f"Connecting to {ssid}...")
        QApplication.processEvents()
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]
        if pw:
            cmd += ["password", pw]
        res = run_quiet(cmd)
        if res.returncode == 0:
            self._refresh_network()
        else:
            QMessageBox.warning(self, "Connection Failed", res.stderr or res.stdout or "Unable to connect.")
            self._refresh_network()

    def _apply_timezone_and_hostname(self) -> bool:
        host = self.hostname_edit.text().strip() or "winxp-linux"
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,62}", host):
            QMessageBox.warning(self, "Hostname", "Use letters, numbers, and hyphens only for the computer name.")
            return False
        run_quiet(["hostnamectl", "set-hostname", host])
        Path("/etc/hosts").write_text(f"127.0.0.1 localhost\n127.0.1.1 {host}\n::1 localhost ip6-localhost ip6-loopback\n")
        item = self.tz_list.currentItem()
        if item:
            run_quiet(["timedatectl", "set-timezone", item.text()])
        return True

    def _create_user_account(self) -> bool:
        if self.user_created:
            return True
        uname = self.username.text().strip()
        fname = self.full_name.text().strip() or uname
        p1, p2 = self.pw1.text(), self.pw2.text()
        if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", uname):
            QMessageBox.warning(self, "Username", "Username must start with a lowercase letter and use only a-z, 0-9, _ or -.")
            return False
        if not p1:
            QMessageBox.warning(self, "Password", "Please enter a password for your account.")
            return False
        if p1 != p2:
            QMessageBox.warning(self, "Password", "The passwords you entered do not match.")
            return False

        try:
            pwd.getpwnam(uname)
            exists = True
        except KeyError:
            exists = False

        if not exists:
            groups = "sudo,adm,netdev,video,audio,plugdev" if self.is_admin.isChecked() else "netdev,video,audio,plugdev"
            res = run_quiet(["useradd", "-m", "-s", "/bin/bash", "-c", fname, "-G", groups, uname])
            if res.returncode != 0:
                QMessageBox.critical(self, "User Creation Failed", res.stderr or "useradd failed")
                return False

        pw_res = run_quiet(["chpasswd"], input_text=f"{uname}:{p1}\n")
        if pw_res.returncode != 0:
            QMessageBox.critical(self, "Password Error", pw_res.stderr or "chpasswd failed")
            return False

        if self.selected_avatar and Path(self.selected_avatar).is_file():
            home = Path(pwd.getpwnam(uname).pw_dir)
            shutil.copy2(self.selected_avatar, home / ".face")
            (home / ".face").chmod(0o644)
            icon_dir = Path("/var/lib/AccountsService/icons")
            icon_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.selected_avatar, icon_dir / uname)
            user_cfg = Path("/var/lib/AccountsService/users")
            user_cfg.mkdir(parents=True, exist_ok=True)
            (user_cfg / uname).write_text(f"[User]\nIcon=/var/lib/AccountsService/icons/{uname}\nSystemAccount=false\n")

        run_quiet(["/usr/local/bin/wxple-apply-user-theme", uname])
        self.user_created = True
        return True

    def _start_updates(self):
        if self.worker and self.worker.isRunning():
            return
        self.btn_retry_update.setVisible(False)
        self.btn_next.setEnabled(False)
        self.update_bar.setValue(0)
        self.update_log.clear()
        self.worker = AptUpdateWorker()
        self.worker.progress.connect(lambda p, msg: (self.update_bar.setValue(p), self.update_status.setText(msg)))
        self.worker.log_line.connect(self.update_log.appendPlainText)
        self.worker.finished_ok.connect(self._on_updates_done)
        self.worker.start()

    def _on_updates_done(self, ok: bool, msg: str):
        self.update_status.setText(msg)
        self.btn_next.setEnabled(True)
        self.lbl_next.setText("Finish")
        self.btn_retry_update.setVisible(not ok)

    def _finish_oobe(self):
        self.music.stop()
        if OOBE_PENDING.exists():
            OOBE_PENDING.unlink()
        run_quiet(["systemctl", "disable", "wxple-oobe.service"])
        QApplication.quit()

    def _update_nav(self):
        idx = self.stack.currentIndex()
        total = self.stack.count()
        self.step_label.setText(f"Step {idx + 1} of {total}")
        can_back = idx > 0 and idx < 4
        self.btn_back.setVisible(can_back)
        self.lbl_back.setVisible(can_back)
        self.btn_skip.setVisible(idx in (1, 4))
        self.btn_skip.setText("Skip Updates" if idx == 4 else "Skip")
        self.lbl_next.setText("Finish" if idx == 4 else "Next")
        self.btn_next.setEnabled(True)

    def _go_back(self):
        idx = self.stack.currentIndex()
        if idx > 0:
            self.stack.setCurrentIndex(idx - 1)
            self._update_nav()

    def _go_skip(self):
        idx = self.stack.currentIndex()
        if idx == 1:
            self.stack.setCurrentIndex(2)
            self._update_nav()
        elif idx == 4:
            if self.worker and self.worker.isRunning():
                self.worker.cancel()
                self.worker.wait(3000)
            self._finish_oobe()

    def _go_next(self):
        idx = self.stack.currentIndex()
        if idx == 0:
            code = self.kbd_combo.currentData()
            if code:
                run_quiet(["localectl", "set-x11-keymap", code])
            self.stack.setCurrentIndex(1)
        elif idx == 1:
            self.stack.setCurrentIndex(2)
        elif idx == 2:
            if not self._apply_timezone_and_hostname():
                return
            self.stack.setCurrentIndex(3)
        elif idx == 3:
            if not self._create_user_account():
                return
            self.stack.setCurrentIndex(4)
            self._update_nav()
            self._start_updates()
            return
        elif idx == 4:
            self._finish_oobe()
            return
        self._update_nav()


def main() -> int:
    app = QApplication(sys.argv)
    if "xplasma" in [s.lower() for s in QStyleFactory.keys()]:
        app.setStyle("xplasma")
    win = WinXpOobe()
    win.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
