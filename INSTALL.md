# Install QuickSnipp (any Linux PC or Raspberry Pi)

QuickSnipp is free and open source ([MIT](LICENSE)).  
Anyone can install it from GitHub — **no Flathub / Snap Store required**.

> **Ubuntu App Center / Snap:** once published, `sudo snap install quicksnipp`
> (or search *QuickSnipp* in App Center). The snap is sandboxed and asks
> once which screen to share. See [SNAP.md](SNAP.md). The Git install below
> needs no prompt on GNOME.

It runs from a folder on your machine. Screen capture uses your desktop’s normal
permission prompt the first time (same idea as the built-in screenshot tool).

---

## What you need

| | |
|---|---|
| OS | Linux (Ubuntu / Fedora / Debian / Raspberry Pi OS, …) |
| Desktop | GNOME, KDE, Sway, Hyprland, labwc (Pi), … |
| Tools | `git`, `python3` (3.10+), `python3-venv` |

On **Ubuntu / Debian** (one-time):

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip curl
```

On **GNOME Ubuntu**, video/snip also use GStreamer (usually already there):

```bash
sudo apt install -y gstreamer1.0-tools gstreamer1.0-plugins-good gstreamer1.0-pipewire
```

---

## Install on a PC (Intel / AMD) — 3 steps

```bash
git clone https://github.com/marmarart/QuickSnipp.git
cd QuickSnipp
./install.sh
```

That’s it.

- **App menu:** search for **QuickSnipp**
- **Terminal:** `quicksnipp` or `./run.sh`
- **Instant snip:** `quicksnipp -s`

First run creates a local `.venv` and installs PyQt6 automatically.

### Second PC / laptop / work machine

Repeat the same three commands on each device.  
Each machine gets its **own** copy of the folder — that is normal and recommended.

```bash
git clone https://github.com/marmarart/QuickSnipp.git
cd QuickSnipp
./install.sh
```

---

## Install on Raspberry Pi 5 (64-bit)

Same project — not a separate app. Pi uses `grim` / `wf-recorder` under labwc.

```bash
git clone https://github.com/marmarart/QuickSnipp.git
cd QuickSnipp
chmod +x scripts/setup-pi.sh
./scripts/setup-pi.sh
```

(`setup-pi.sh` installs packages with `sudo`, then runs `./install.sh` for you.)

---

## Update (any device)

```bash
cd QuickSnipp          # your clone folder
git pull
./install.sh           # refreshes launcher paths if needed
```

Or just `git pull` and keep using `./run.sh` — code updates apply immediately.

---

## Uninstall (keeps or removes the folder)

Remove app menu + `quicksnipp` command only:

```bash
cd QuickSnipp
./uninstall.sh
```

Also delete the project folder if you want it gone completely:

```bash
rm -rf ~/QuickSnipp    # use your real path
```

Nothing is left as a system service.

---

## Global hotkey (Print Screen — like Windows)

On **Ubuntu GNOME**, bind **both** PrintScreen and Super+Shift+S:

```bash
./scripts/setup-hotkey.sh
```

The app does **not** need to be running or minimized. GNOME starts
`run.sh -s` when you press the key (same idea as a desktop shortcut).

`./install.sh` asks whether to set this. Answering **y** is enough — you do
not need an extra step after that.

Remove / give Print back to GNOME’s built-in tool:

```bash
./scripts/remove-hotkey.sh
```

(Only run that if you want to undo the hotkeys.)

### Manual (any desktop)

### GNOME (Ubuntu default)

1. **Settings → Keyboard → View and Customize Shortcuts → Custom Shortcuts → +**
2. Fill in:
   - **Name:** `QuickSnipp`
   - **Command:** `/full/path/to/QuickSnipp/run.sh -s`  
     (`./install.sh` prints this path — copy it from the terminal)
   - **Shortcut:** `Print` or `Super+Shift+S`
3. Optional silent clipboard snip (no editor): use `…/run.sh -c` instead of `-s`.

### KDE Plasma

**System Settings → Shortcuts → Custom Shortcuts → Edit → New → Global Shortcut → Command/URL**  
Command: `/full/path/to/QuickSnipp/run.sh -s`

---

## Useful commands

| Command | What it does |
|---|---|
| `./run.sh` | Open the editor |
| `./run.sh -s` | Start snip selection now |
| `./run.sh -c` | Snip → clipboard → exit |
| `./run.sh -r` | Region video (select → Record → Stop) |
| `./run.sh -f` | Fullscreen capture |
| `./run.sh -d 3 -s` | Wait 3 seconds, then snip |

More detail: [README.md](README.md).

---

## Sharing with friends / co-workers

Send them this page or the repo link:

**https://github.com/marmarart/QuickSnipp**

They only need the **Install on a PC** (or Pi) section above.  
No accounts, no store approval, no payment.

---

## Privacy

Local app only: no network, no accounts, no telemetry.  
Snips stay in memory until **Copy** or **Save**. Videos go to `~/Videos` when you stop recording.

---

## If something fails

| Problem | Fix |
|---|---|
| `python3: command not found` | Install `python3` / `python3-venv` (see above) |
| First snip blocked on GNOME | Click **Allow** on the system screenshot/recording prompt |
| App menu entry missing | Run `./install.sh` again; log out/in once |
| `quicksnipp: command not found` | Add `export PATH="$HOME/.local/bin:$PATH"` to `~/.bashrc`, new terminal |
| Pi video missing | `sudo apt install grim wf-recorder` |
| Crash with no window | Check `~/.cache/quicksnipp/last-launch.log` |

Still stuck? Open an issue: https://github.com/marmarart/QuickSnipp/issues
