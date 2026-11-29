# Snap package (Ubuntu App Center)

QuickSnipp ships as a **strictly confined** snap, the kind the Snap Store
publishes automatically and the Ubuntu App Center lists.

The store does not grant classic confinement to screenshot tools. Its
reviewers send them to the freedesktop portals, so the snap captures and
records through the **XDG ScreenCast portal** (the same API browsers and
OBS use to share the screen) instead of GNOME's private Mutter API. The
native `./install.sh` version keeps using Mutter directly.

## What users see

- **First snip:** the desktop asks *"QuickSnipp wants to share your screen"*.
  Choose **all monitors** (or the one you snip on). QuickSnipp stores a
  restore token, so later snips and recordings start without asking.
- A screen-sharing indicator flashes in the top bar while a frame is taken.
  The native GNOME version does the same.
- **Video** records the monitor that holds the selected area, cropped to the
  area. A selection that spans two monitors is clipped to the one holding
  its centre.
- Save and recordings go to the real `~/Pictures` and `~/Videos` folders,
  localised names included. The Save dialog is the desktop's own file
  chooser.
- To reset the remembered screen choice, delete
  `~/snap/quicksnipp/current/.config/quicksnipp/screencast-restore-token`.

Keyboard shortcut (GNOME): **Settings → Keyboard → View and Customise
Shortcuts → Custom Shortcuts → +**, command `quicksnipp --snip`, key
`Print` or `Super+Shift+S`. (`scripts/setup-hotkey.sh` is for the Git
install; it points at `run.sh`.)

## Try the snap's capture path without building it

From a normal checkout this runs exactly the code the snap uses:

```bash
QUICKSNIPP_SANDBOX=1 ./run.sh --snip      # portal still capture
QUICKSNIPP_SANDBOX=1 ./run.sh --record    # portal region recording
./run.sh --check                          # what this machine supports
```

## Build locally

```bash
sudo snap install snapcraft --classic
sudo snap install lxd && sudo lxd init --auto     # once
snapcraft pack                                    # from the repo root
sudo snap install --dangerous ./quicksnipp_1.3.0_amd64.snap
quicksnipp --check
```

An Intel/AMD PC builds `*_amd64.snap`; a Raspberry Pi 5 or other ARM
machine builds `*_arm64.snap`. They are not interchangeable.

`--dangerous` is only for locally built, unsigned snaps. Store installs
don't need it, and strict snaps never need `--classic`.

## GitHub Actions

`.github/workflows/snap.yml` builds amd64 and arm64 on every push to `main`,
on pull requests that touch the app, and on `v*` tags. Each build installs
the snap on the runner and runs `quicksnipp --check` inside it. That proves
Qt loads, the editor window builds, and every GStreamer element the
capture/record pipelines need is in the snap. Built snaps are attached to
the run as artifacts.

## Publishing to the Snap Store / App Center

One-time setup:

1. Create an account at <https://snapcraft.io> (Ubuntu One).
2. `snapcraft login`, then `snapcraft register quicksnipp`. If the name is
   taken, change `name:` in `snap/snapcraft.yaml`.
3. Let CI upload releases: create a token and save it as the repository
   secret **`SNAPCRAFT_STORE_CREDENTIALS`** (Settings → Secrets and
   variables → Actions):

   ```bash
   snapcraft export-login --snaps=quicksnipp --channels=edge -
   ```

Every release:

1. Bump the version in `pyproject.toml`, `quicksnipp/__init__.py`,
   `snap/snapcraft.yaml` and the metainfo `<releases>`.
2. `git tag v1.3.0 && git push --tags`. CI builds both architectures and
   uploads them to **edge**.
3. Install from edge on a real machine and test snip, video, save and
   copy:
   `sudo snap install quicksnipp --edge`
4. Promote: `snapcraft release quicksnipp <revision> stable` (or use the
   **Releases** page on snapcraft.io). Stable releases appear in the App
   Center.

Store listing (snapcraft.io → your snap → **Listing**): title, summary and
description come from `snapcraft.yaml`. Add these by hand:

- **Screenshots.** Upload `docs/screenshot.png` plus a couple more (the
  editor with annotations, the selection overlay).
- **Category.** *Photo & Video* (primary), *Utilities* (secondary).
- **Banner / featured video** (optional). `docs/demo.mp4` works as a video.
- **License** (MIT) and **website** are already set from the yaml.

QuickSnipp only uses interfaces that connect automatically (`desktop`,
`wayland`, `x11`, `home`, `opengl` and the GNOME extension's content
snaps), so uploads go through the store's automatic review. No forum
request for classic or special interfaces is needed.
