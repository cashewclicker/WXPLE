#!/usr/bin/env python3
"""Verify that WXPLE's Plymouth boot script centers and scales across all resolutions, aspect ratios, and multi-monitor layouts."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "plymouth/xp-boot/xp-boot.script"


class PlymouthCenteringTests(unittest.TestCase):
    def run_js_harness(self, harness: str) -> None:
        script_src = SCRIPT_PATH.read_text().replace("fun ", "function ")
        code = harness.replace("__SCRIPT__", json.dumps(script_src))
        runner = (
            "from PySide6.QtCore import QCoreApplication\n"
            "from PySide6.QtQml import QJSEngine\n"
            "import sys\n"
            "app = QCoreApplication([])\n"
            "engine = QJSEngine()\n"
            "res = engine.evaluate(sys.stdin.read())\n"
            "if res.isError(): raise RuntimeError(res.toString())\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", runner],
            input=code,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)

    def test_single_display_all_resolutions_and_aspect_ratios(self):
        harness = r"""
function assert(ok, msg) { if (!ok) throw new Error(msg || "assertion failed"); }
const cases = [
  [320, 240],
  [640, 480],
  [800, 480],
  [800, 600],
  [1024, 600],
  [1024, 768],
  [1280, 720],
  [1280, 800],
  [1280, 1024],
  [1366, 768],
  [1440, 900],
  [1600, 900],
  [1680, 1050],
  [1920, 1080],
  [1920, 1200],
  [2560, 1080],
  [2560, 1440],
  [3440, 1440],
  [3840, 2160],
  [5120, 1440],
  [768, 1024],
  [1080, 1920],
  [1440, 2560]
];
for (const mode of ["indexed", "zero-arg"]) {
  for (const [w, h] of cases) {
    Math.Int = Math.floor;
    const NULL = null;
    const sprites = [];
    const Window = {
      SetBackgroundTopColor() {},
      SetBackgroundBottomColor() {},
      GetX(i) { return mode === "indexed" ? (i === 0 ? 0 : null) : 0; },
      GetY(i) { return mode === "indexed" ? (i === 0 ? 0 : null) : 0; },
      GetWidth(i) { return mode === "indexed" ? (i === 0 ? w : null) : (i === undefined ? w : null); },
      GetHeight(i) { return mode === "indexed" ? (i === 0 ? h : null) : (i === undefined ? h : null); }
    };
    function image(iw, ih) {
      return {
        w: iw, h: ih,
        Scale(nw, nh) { return image(Math.floor(nw), Math.floor(nh)); },
        Crop(cx, cy, cw, ch) {
          assert(cx >= 0 && cy >= 0 && cx + cw <= this.w && cy + ch <= this.h, "invalid crop");
          return image(cw, ch);
        },
        GetWidth() { return this.w; },
        GetHeight() { return this.h; }
      };
    }
    const Image = name => image(name === "boot.png" ? 640 : 22, name === "boot.png" ? 480 : 9);
    Image.Text = (t) => image(Math.max(10, t.length * 8), 16);
    const Sprite = function(img) {
      const s = {
        image: img || null, x: 0, y: 0, z: 0, opacity: 1,
        SetImage(im) { this.image = im; },
        SetX(v) { this.x = v; },
        SetY(v) { this.y = v; },
        SetZ(v) { this.z = v; },
        SetPosition(x, y, z) { this.x = x; this.y = y; this.z = z; },
        SetOpacity(v) { this.opacity = v; }
      };
      sprites.push(s);
      return s;
    };
    const Plymouth = {
      SetRefreshFunction(f) { this.refresh = f; },
      SetDisplayPasswordFunction() {},
      SetDisplayQuestionFunction() {},
      SetDisplayNormalFunction() {},
      SetMessageFunction() {}
    };
    const fn = new Function("Window", "Image", "Sprite", "Plymouth", "Math", "NULL",
      __SCRIPT__ + "\nreturn {displays: displays, display_count: display_count};");
    const out = fn(Window, Image, Sprite, Plymouth, Math, NULL);
    assert(out.display_count === 1, "expected 1 display for " + w + "x" + h);
    const d = out.displays[0];
    assert(d.canvas.w <= w && d.canvas.h <= h, "canvas overflow on " + w + "x" + h);
    assert(Math.abs(d.canvas.w - w) <= 1 || Math.abs(d.canvas.h - h) <= 1, "canvas underfills " + w + "x" + h);
    // Exact centering check: left/right and top/bottom margins differ by at most 1px
    const leftMargin = d.ox;
    const rightMargin = w - (d.ox + d.canvas.w);
    const topMargin = d.oy;
    const bottomMargin = h - (d.oy + d.canvas.h);
    assert(Math.abs(leftMargin - rightMargin) <= 1, "horizontal centering off on " + w + "x" + h);
    assert(Math.abs(topMargin - bottomMargin) <= 1, "vertical centering off on " + w + "x" + h);
    // Aspect ratio preserved (4:3 within 1px rounding)
    assert(Math.abs(d.canvas.w * 3 - d.canvas.h * 4) <= 4, "aspect ratio distorted on " + w + "x" + h);

    // Run refresh ticks and verify wrapped progress blocks stay centered inside track
    for (let t = 0; t < 160; t++) {
      Plymouth.refresh();
      let segW = 0;
      for (const s of [d.seg, d.wseg]) {
        if (!s.opacity) continue;
        assert(s.x >= d.track_left && s.x + s.image.w <= d.track_right, "segment outside track");
        assert(s.y === d.track_y, "segment y misaligned");
        segW += s.image.w;
      }
      assert(segW === d.seg_img.w, "segment width lost during wrap on " + w + "x" + h);
    }
  }
}
"""
        self.run_js_harness(harness)

    def test_multi_display_and_dynamic_resize(self):
        harness = r"""
function assert(ok, msg) { if (!ok) throw new Error(msg || "assertion failed"); }
Math.Int = Math.floor;
const NULL = null;
let monitors = [
  {x: 0, y: 0, w: 1920, h: 1080},
  {x: 1920, y: 120, w: 1280, h: 720},
  {x: 3200, y: 0, w: 1080, h: 1920}
];
const Window = {
  SetBackgroundTopColor() {},
  SetBackgroundBottomColor() {},
  GetX(i) { return i === undefined ? monitors[0].x : (monitors[i] ? monitors[i].x : null); },
  GetY(i) { return i === undefined ? monitors[0].y : (monitors[i] ? monitors[i].y : null); },
  GetWidth(i) { return i === undefined ? monitors[0].w : (monitors[i] ? monitors[i].w : null); },
  GetHeight(i) { return i === undefined ? monitors[0].h : (monitors[i] ? monitors[i].h : null); }
};
function image(iw, ih) {
  return {
    w: iw, h: ih,
    Scale(nw, nh) { return image(Math.floor(nw), Math.floor(nh)); },
    Crop(cx, cy, cw, ch) { return image(cw, ch); },
    GetWidth() { return this.w; },
    GetHeight() { return this.h; }
  };
}
const Image = name => image(name === "boot.png" ? 640 : 22, name === "boot.png" ? 480 : 9);
Image.Text = (t) => image(Math.max(10, t.length * 8), 16);
const Sprite = function(img) {
  return {
    image: img || null, x: 0, y: 0, z: 0, opacity: 1,
    SetImage(im) { this.image = im; },
    SetX(v) { this.x = v; },
    SetY(v) { this.y = v; },
    SetZ(v) { this.z = v; },
    SetPosition(x, y, z) { this.x = x; this.y = y; this.z = z; },
    SetOpacity(v) { this.opacity = v; }
  };
};
const Plymouth = {
  SetRefreshFunction(f) { this.refresh = f; },
  SetDisplayPasswordFunction() {},
  SetDisplayQuestionFunction() {},
  SetDisplayNormalFunction() {},
  SetMessageFunction() {}
};
const fn = new Function("Window", "Image", "Sprite", "Plymouth", "Math", "NULL",
  __SCRIPT__ + "\nreturn {getDisplays: () => displays, getCount: () => display_count};");
const out = fn(Window, Image, Sprite, Plymouth, Math, NULL);
assert(out.getCount() === 3, "expected 3 displays");
for (let i = 0; i < 3; i++) {
  const m = monitors[i];
  const d = out.getDisplays()[i];
  const left = d.ox - m.x;
  const right = (m.x + m.w) - (d.ox + d.canvas.w);
  const top = d.oy - m.y;
  const bottom = (m.y + m.h) - (d.oy + d.canvas.h);
  assert(Math.abs(left - right) <= 1, "monitor " + i + " X not centered");
  assert(Math.abs(top - bottom) <= 1, "monitor " + i + " Y not centered");
}
// Simulate KMS handoff changing monitor 0 from 1024x768 to 3440x1440
monitors = [{x: 0, y: 0, w: 3440, h: 1440}];
Plymouth.refresh();
assert(out.getCount() === 1, "expected 1 display after KMS handoff");
const d0 = out.getDisplays()[0];
assert(d0.canvas.w === 1920 && d0.canvas.h === 1440, "expected 1920x1440 on 3440x1440 ultrawide, got " + d0.canvas.w + "x" + d0.canvas.h);
assert(d0.ox === 760 && d0.oy === 0, "expected centered ox=760, oy=0, got " + d0.ox + "," + d0.oy);
"""
        self.run_js_harness(harness)

    def test_shutdown_and_reboot_screen(self):
        for mode in ("shutdown", "reboot"):
            harness = r"""
function assert(ok, msg) { if (!ok) throw new Error(msg || "assertion failed"); }
Math.Int = Math.floor;
const NULL = null;
const sprites = [];
let bgTop = null, bgBot = null;
const Window = {
  SetBackgroundTopColor(r, g, b) { bgTop = [r, g, b]; },
  SetBackgroundBottomColor(r, g, b) { bgBot = [r, g, b]; },
  GetX(i) { return i === undefined ? 0 : null; },
  GetY(i) { return i === undefined ? 0 : null; },
  GetWidth(i) { return i === undefined ? 1280 : null; },
  GetHeight(i) { return i === undefined ? 800 : null; }
};
function image(iw, ih) {
  return {
    w: iw, h: ih,
    Scale(nw, nh) { return image(Math.floor(nw), Math.floor(nh)); },
    Crop(cx, cy, cw, ch) {
      assert(cx >= 0 && cy >= 0 && cx + cw <= this.w && cy + ch <= this.h, "invalid crop");
      return image(cw, ch);
    },
    GetWidth() { return this.w; },
    GetHeight() { return this.h; }
  };
}
const sizes = {
  "shutdown-bar.png": [313, 198],
  "shutdown-top-line.png": [800, 2],
  "shutdown-bottom-line.png": [800, 3],
  "shutdown-glow.png": [219, 207],
  "shutdown-logo.png": [137, 86]
};
const Image = name => {
  const s = sizes[name];
  assert(s, "unexpected image in shutdown mode: " + name);
  return image(s[0], s[1]);
};
let shownText = "";
Image.Text = (t) => { shownText = t; return image(Math.max(10, t.length * 8), 18); };
const Sprite = function(img) {
  const s = {
    image: img || null, x: 0, y: 0, z: 0, opacity: 1,
    SetImage(im) { this.image = im; },
    SetX(v) { this.x = v; },
    SetY(v) { this.y = v; },
    SetZ(v) { this.z = v; },
    SetPosition(x, y, z) { this.x = x; this.y = y; this.z = z; },
    SetOpacity(v) { this.opacity = v; }
  };
  sprites.push(s);
  return s;
};
const Plymouth = {
  GetMode() { return "__MODE__"; },
  SetRefreshFunction(f) { this.refresh = f; },
  SetDisplayPasswordFunction() {},
  SetDisplayQuestionFunction() {},
  SetDisplayNormalFunction() {},
  SetMessageFunction() {}
};
const fn = new Function("Window", "Image", "Sprite", "Plymouth", "Math", "NULL",
  __SCRIPT__ + "\nreturn {is_shutdown: is_shutdown, count: display_count};");
const out = fn(Window, Image, Sprite, Plymouth, Math, NULL);
assert(out.is_shutdown === true && out.count === 1, "shutdown screen not built");
assert(shownText === "Windows is shutting down...", "expected XP shutdown text, got: " + shownText);
assert(bgTop[2] > 0.8 && bgBot[2] > 0.8, "expected XP blue background");
Plymouth.refresh();
""".replace("__MODE__", mode)
            self.run_js_harness(harness)


if __name__ == "__main__":
    unittest.main()
