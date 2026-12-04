# QuickSnipp

A fast snipping tool for Linux (Wayland and X11). Capture any part of the
screen, annotate it, and copy it to the clipboard — nothing is saved unless
you hit **Save**. **⏺ Video** records a selected region to `~/Videos`.

**Free for everyone** (MIT). Install from GitHub on any PC or Raspberry Pi —  
no store account required → **[INSTALL.md](INSTALL.md)**

```bash
git clone https://github.com/marmarart/QuickSnipp.git
cd QuickSnipp
./install.sh
```

## Features

- **＋ New Snip** freezes the screen and lets you click-drag a selection —
  the drag can cross monitors freely.
- **⏺ Video** records a region: drag a box, click **Record**, then **Stop**.
  Saved as WebM under `~/Videos` on GNOME (Mutter + GStreamer). Fallbacks:
  the ScreenCast portal (KDE, snap), `wf-recorder` on wlroots, `ffmpeg` or
  GStreamer on X11.
- Edit before you share:
  - **✏ Pen** & **🖍 Highlighter** (semi-transparent marker).
  - **⌫ Eraser** (removes drawings / text / shapes only — snip underneath stays).
  - **➶ Arrow**, **╱ Line**, **▭ Rect**, **⬭ Circle**.
  - **① Step** numbers (auto-incrementing ①, ②, ③... badges for tutorials & bug reports).
  - **🅣 Text** (click to type directly on the canvas).
  - **░ Blur / Pixelate** (obfuscate passwords, emails, tokens, and sensitive details).
  - **⬚ Crop** with drag handles and floating confirmation buttons.
- **Angle & shape snapping**: Hold `Shift` while drawing lines/arrows for 45° snapping, or rectangles/circles for 1:1 squares and circles.
- **Quick color palette**: 8 preset swatches + custom color picker and line width selector.
- **Zoom & Pan**: `Ctrl + Scroll` or toolbar buttons to zoom in/out, **Fit to Window** (`Ctrl+0`), and **100% Actual Size** (`Ctrl+1`).
- **Drag & drop and paste**: Paste images from clipboard (`Ctrl+V`) or drop image files onto the editor.
- **Undo/redo** for edits (`Ctrl+Z` / `Ctrl+Shift+Z` or `Ctrl+Y`).
- **Ctrl+C** (or right-click → Copy) copies straight to the clipboard.
- **Ctrl+S** / Save button writes a PNG to `~/Pictures` — only when you ask.
- **Esc** cancels an in-progress drag, resets selection, or discards the snip.
- Dark, minimal UI.

## Requirements

- Python 3.10+ with `venv`
- **GNOME (Ubuntu default):** `gst-launch-1.0` plus PipeWire/VP8/PNG GStreamer
  plugins (usually already installed). Still frames and video both use the
  Mutter ScreenCast API — GNOME 47+ blocks the old silent screenshot API.
- Optional: `grim` (wlroots), `spectacle` (KDE), `wf-recorder`, `ffmpeg` (X11).

## Install / update / uninstall

Full guide for **you, friends, and any other Linux user** (PC + Raspberry Pi,
hotkeys, troubleshooting):

→ **[INSTALL.md](INSTALL.md)**

Quick version:

```bash
git clone https://github.com/marmarart/QuickSnipp.git
cd QuickSnipp
./install.sh          # app menu + `quicksnipp` command
./run.sh              # or open QuickSnipp from the app grid
```

Update later: `git pull` then `./install.sh`.  
Remove launcher only: `./uninstall.sh`.

**Snap / Ubuntu App Center:** `sudo snap install quicksnipp` once it is
published. It is a strictly confined snap that captures through the desktop's
screen-sharing portal. Details and publishing steps: [SNAP.md](SNAP.md).

---

## Beginner's tutorial: how to use QuickSnipp

### 1. Capture a Snip
- Click **＋ New Snip** (or press `Ctrl+N` or your custom hotkey).
- The screen dims. **Click and drag** a box over whatever you want to capture.
  - *Made a mistake?* Press `Esc` or right-click to cancel the drag and try again.
  - *Want 1:1 square?* Hold `Shift` while dragging.
- Release the mouse — your snip opens in the editor!

### 2. Capture a Video
- Click **⏺ Video** (or press `Ctrl+Shift+R`).
- Drag a box over the area you want. The overlay stays up — recording does **not** start yet.
- Click **Record** (or press `Enter`). Drag again to reselect, or **Cancel** / `Esc` to abort.
- A small **REC** bar appears with a timer. Click **Stop** (or `Esc`) when you are done.
- The file is saved to `~/Videos` (timestamped `snipp-…webm` or `.mp4`).

> On Ubuntu GNOME, recording uses Mutter ScreenCast (the same path as the
> desktop’s built-in recorder). Other Wayland: install `wf-recorder`. X11: `ffmpeg`.
> There is no microphone or system-audio in this version.

### 3. Annotate & Edit
- **✏ Pen & 🖍 Highlighter:** Draw freehand or highlight text with translucent color.
- **⌫ Eraser:** Brush over annotations to remove them; the original snip stays.
- **➶ Arrow & ╱ Line:** Point to things (hold `Shift` for straight 45° angles).
- **▭ Rect & ⬭ Circle:** Draw boxes or circles around items.
- **① Step Badges:** Click anywhere to drop auto-incrementing numbered pins (①, ②, ③...).
- **░ Blur / Pixelate:** Drag a box over passwords, emails, or sensitive info to hide them.
- **🅣 Text:** Click on the image and type directly. Press `Enter` to place.
- **⬚ Crop:** Drag to adjust the crop box and click **✓** (or press `Enter`) to apply.
- **Colors & Width:** Click any of the quick color swatches or change the line width.
- **Zoom:** Use `Ctrl + MouseWheel`, **＋ / －**, **Fit** (`Ctrl+0`), or **1:1** (`Ctrl+1`).

### 4. Share or Save
- **Ctrl+C** (or click **⧉ Copy**): Copies directly to your clipboard so you can paste (`Ctrl+V`) into Discord, Slack, Telegram, WhatsApp, Email, or Docs.
- **Ctrl+S** (or click **💾 Save**): Saves a PNG image file to your `~/Pictures` folder.
- **Paste existing images:** Press `Ctrl+V` or drag-and-drop any image file into QuickSnipp to annotate it.
- **Esc** (or **✕ Discard**): Throws the current snip away. Nothing is ever saved to disk unless you hit Save!

---

## 🛠️ Command-Line Options

| Command | What it does |
|---|---|
| `./run.sh` | Launch the editor window |
| `./run.sh -s` | Start snip selection overlay immediately |
| `./run.sh -r` | Start region video capture (select, then Record) |
| `./run.sh -f` | Capture fullscreen immediately |
| `./run.sh -c` | Capture snip & copy directly to clipboard (silent mode) |
| `./run.sh -d 3 -s` | Wait 3 seconds before capturing (great for tooltips & menus) |
| `./run.sh -o shot.png` | Capture and save directly to `shot.png` |
| `./run.sh -r -o clip.webm` | Record a region and save to `clip.webm` |
| `./run.sh --check` | Show which capture/record tools work on this machine |

---

## ⌨️ Full Shortcut Cheat Sheet

| Shortcut | Action |
|---|---|
| `Ctrl+N` | New snip |
| `Ctrl+Shift+R` | Capture video of a region |
| `Ctrl+V` | Paste image from clipboard |
| `Ctrl+Z` | Undo |
| `Ctrl+Shift+Z` / `Ctrl+Y` | Redo |
| `Ctrl+C` | Copy to clipboard |
| `Ctrl+S` | Save as PNG |
| `Ctrl + Scroll` | Zoom in / Zoom out |
| `Ctrl++` / `Ctrl+=` | Zoom in |
| `Ctrl+-` | Zoom out |
| `Ctrl+0` | Fit to window |
| `Ctrl+1` | Actual size (100%) |
| `Shift` (hold) | Snap angles to 45° / constrain 1:1 squares & circles |
| `Esc` | Cancel current action / discard |

---

## Running Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

---

## Privacy & safety

QuickSnipp is a **local** desktop app (MIT). It does not open a network
connection, does not upload snips or videos, and has no telemetry or accounts.

| What | Where it goes |
|---|---|
| Snip / screenshot | RAM only, until you **Copy** or **Save** (`~/Pictures`) |
| Region video | Written to `~/Videos` only after you click **Stop** |
| Launch errors | `~/.cache/quicksnipp/last-launch.log` (local) |

Screen capture uses your session’s D-Bus APIs (XDG portal, GNOME Mutter
ScreenCast). The compositor can still show a permission prompt. Nothing is
sent off the machine.

**Install:** clone from GitHub and run `./install.sh` (see
[INSTALL.md](INSTALL.md)), or use the sandboxed snap ([SNAP.md](SNAP.md)). The
snap reaches the screen only through the desktop's screen-sharing portal, so
the desktop asks once which screen to share.

## 💡 Notes

- On GNOME 47+, silent `org.gnome.Shell.Screenshot` is blocked. QuickSnipp
  takes a still frame through Mutter ScreenCast instead (same family of API
  as **Video**). A recording indicator may flash for a moment.
- The first capture or recording on GNOME Wayland may show a system prompt.
- Snips live only in memory until you press **Save**.
