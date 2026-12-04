"""Unit and GUI tests for QuickSnipp."""

import os
import tempfile
import unittest
from unittest import mock

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtDBus import QDBusVariant
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

# Ensure offscreen Qt platform for testing in headless/CI environments
os.environ["QT_QPA_PLATFORM"] = "offscreen"

app = QApplication.instance() or QApplication([])

from quicksnipp.canvas import Canvas, _snap_point
from quicksnipp.editor import Canvas as EditorCanvas, EditorWindow, _snap_point as editor_snap
from quicksnipp.main import main
from quicksnipp.overlay import SnipSession
from quicksnipp import capture as capture_mod
from quicksnipp import record as record_mod
from quicksnipp.capture import stitch_frames
from quicksnipp.mutter import (PortalError, PortalStream, crop_in_stream,
                               mutter_record_area_options, parse_streams,
                               pick_stream, request_path)
from quicksnipp.record import even_rect, RecordError
from quicksnipp.session_env import (desktop_file_id, desktop_id, is_gnome,
                                    on_wayland, prefer_grim, user_dir,
                                    virtual_desktop)
from quicksnipp.theme import system_prefers_dark, tokens_for_system
from quicksnipp.icons import icon_for


class TestQuickSnipp(unittest.TestCase):
    def setUp(self):
        self.canvas = Canvas()
        # Create a 200x200 solid test image
        img = QImage(200, 200, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#ffffff"))
        self.canvas.set_image(img)

    def test_initial_state(self):
        self.assertTrue(self.canvas.has_image())
        self.assertEqual(self.canvas.tool, "pen")
        self.assertEqual(self.canvas.pen_width, 4)
        self.assertEqual(self.canvas.step_counter, 1)
        self.assertEqual(self.canvas.zoom_factor, 1.0)

    def test_zoom_functionality(self):
        self.canvas.set_zoom(2.0)
        self.assertEqual(self.canvas.zoom_factor, 2.0)
        self.assertEqual(self.canvas.width(), 400)
        self.assertEqual(self.canvas.height(), 400)

        # Coordinate conversion under zoom
        screen_pt = QPoint(100, 100)
        img_pt = self.canvas._to_image_point(screen_pt)
        self.assertEqual(img_pt, QPoint(50, 50))

        # Reset zoom
        self.canvas.set_zoom(1.0)
        self.assertEqual(self.canvas.zoom_factor, 1.0)
        self.assertEqual(self.canvas.width(), 200)

    def test_step_badge_tool(self):
        self.assertEqual(self.canvas.step_counter, 1)
        self.canvas.tool = "step"
        self.canvas._place_step_badge(QPoint(50, 50))
        self.assertEqual(self.canvas.step_counter, 2)
        self.canvas._place_step_badge(QPoint(80, 80))
        self.assertEqual(self.canvas.step_counter, 3)

        # Test Undo
        self.canvas.undo()
        self.assertEqual(len(self.canvas._undo), 1)

    def test_blur_pixelate_tool(self):
        # Draw a black square at center
        img = self.canvas.image()
        for x in range(80, 120):
            for y in range(80, 120):
                img.setPixelColor(x, y, QColor("#000000"))

        # Apply blur on the area
        self.canvas._apply_blur(QRect(70, 70, 60, 60))
        self.assertTrue(self.canvas.has_image())
        self.assertEqual(len(self.canvas._undo), 1)

    def test_snap_point_helper(self):
        start = QPoint(100, 100)

        # Line snapping to 45 deg
        pos = QPoint(150, 148)  # close to 45 deg
        snapped = _snap_point(start, pos, "line", shift_held=True)
        self.assertAlmostEqual(snapped.x() - 100, snapped.y() - 100, delta=2)

        # Rect snapping to 1:1 square
        rect_pos = QPoint(180, 130)
        snapped_rect = _snap_point(start, rect_pos, "rect", shift_held=True)
        dx = abs(snapped_rect.x() - 100)
        dy = abs(snapped_rect.y() - 100)
        self.assertEqual(dx, dy)

    def test_crop_tool(self):
        self.canvas._crop_rect = QRect(20, 20, 100, 100)
        self.canvas._apply_crop()
        self.assertEqual(self.canvas.image().width(), 100)
        self.assertEqual(self.canvas.image().height(), 100)

        # Test undo restores original size
        self.canvas.undo()
        self.assertEqual(self.canvas.image().width(), 200)
        self.assertEqual(self.canvas.image().height(), 200)

    def test_annotation_eraser(self):
        # Base is white; paint a red blob on the working image (like a pen mark).
        img = self.canvas.image()
        for x in range(40, 80):
            for y in range(40, 80):
                img.setPixelColor(x, y, QColor("#ff0000"))
        self.assertEqual(self.canvas.image().pixelColor(60, 60).name(), "#ff0000")
        self.assertEqual(self.canvas._base.pixelColor(60, 60).name(), "#ffffff")

        self.canvas.tool = "eraser"
        self.canvas.pen_width = 10
        self.canvas._push_undo()
        self.canvas._erase_dab(QPoint(60, 60))
        # Eraser restores the screenshot, not a blank hole.
        self.assertEqual(self.canvas.image().pixelColor(60, 60).name(), "#ffffff")
        self.assertEqual(len(self.canvas._undo), 1)

    def test_blur_stays_under_eraser(self):
        img = self.canvas.image()
        for x in range(80, 120):
            for y in range(80, 120):
                img.setPixelColor(x, y, QColor("#000000"))
        self.canvas._apply_blur(QRect(70, 70, 60, 60))
        blurred = self.canvas.image().pixelColor(100, 100)
        self.canvas._erase_dab(QPoint(100, 100))
        # Blur is committed to the base, so eraser keeps the pixelated area.
        self.assertEqual(
            self.canvas.image().pixelColor(100, 100).name(),
            blurred.name(),
        )

    def test_editor_window_tools(self):
        win = EditorWindow()
        win.canvas.set_image(self.canvas.image())
        self.assertIn("pen", win.tool_actions)
        self.assertIn("highlighter", win.tool_actions)
        self.assertIn("eraser", win.tool_actions)
        self.assertIn("blur", win.tool_actions)
        self.assertIn("step", win.tool_actions)
        self.assertIn("ellipse", win.tool_actions)

        # Test color change
        win._set_preset_color("#ffea00")
        self.assertEqual(win.canvas.color.name(), "#ffea00")

        # Test tool switch
        win._set_tool("highlighter")
        self.assertEqual(win.canvas.tool, "highlighter")
        win._set_tool("eraser")
        self.assertEqual(win.canvas.tool, "eraser")

    def test_even_rect(self):
        r = even_rect(QRect(10, 20, 101, 51))
        self.assertEqual(r.width() % 2, 0)
        self.assertEqual(r.height() % 2, 0)
        self.assertEqual(r, QRect(10, 20, 100, 50))
        with self.assertRaises(RecordError):
            even_rect(QRect(0, 0, 1, 1))

    def test_editor_reexports_canvas(self):
        self.assertIs(EditorCanvas, Canvas)
        self.assertIs(editor_snap, _snap_point)

    def test_session_env_helpers(self):
        self.assertIsInstance(desktop_id(), str)
        self.assertIsInstance(is_gnome(), bool)
        self.assertIsInstance(on_wayland(), bool)
        # Offscreen Qt may or may not expose screens; just ensure no crash.
        _ = virtual_desktop()

    def test_system_theme_tokens(self):
        self.assertIsInstance(system_prefers_dark(), bool)
        tokens = tokens_for_system()
        self.assertIn("bg", tokens)
        self.assertIn("accent", tokens)
        win = EditorWindow()
        win.apply_chrome_theme()
        self.assertEqual(win.canvas._theme["bg"], tokens["bg"])

    def test_toolbar_icons(self):
        icon = icon_for("pen", "#333333", prefer_theme=False)
        self.assertFalse(icon.isNull())
        win = EditorWindow()
        win.apply_chrome_theme()
        self.assertFalse(win.tool_buttons["eraser"].icon().isNull())
        self.assertFalse(win._btn_undo.icon().isNull())
        # Undo/Redo are placed immediately after Video in the toolbar.
        host = win._toolbar_host
        layout = host.layout()
        widgets = [layout.itemAt(i).widget() for i in range(layout.count())
                   if layout.itemAt(i).widget() is not None]
        self.assertEqual(widgets[0], win._btn_snip)
        self.assertEqual(widgets[1], win._btn_record)
        self.assertEqual(widgets[2], win._btn_undo)
        self.assertEqual(widgets[3], win._btn_redo)

    def test_snip_mode_accepts_on_release(self):
        img = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#ffffff"))
        session = SnipSession(img)
        accepted = []
        confirmed = []
        session.accepted.connect(accepted.append)
        session.region_confirmed.connect(confirmed.append)
        session.begin(QPoint(10, 10))
        session.finish(QPoint(200, 150))
        self.assertEqual(len(accepted), 1)
        self.assertEqual(confirmed, [])
        self.assertTrue(session._finished)

    def test_record_mode_waits_for_confirm(self):
        img = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#ffffff"))
        session = SnipSession(img, confirm_record=True)
        accepted = []
        confirmed = []
        session.accepted.connect(accepted.append)
        session.region_confirmed.connect(confirmed.append)
        session.begin(QPoint(10, 10))
        session.finish(QPoint(200, 150))
        self.assertEqual(accepted, [])
        self.assertEqual(confirmed, [])
        self.assertFalse(session._finished)
        self.assertTrue(session._awaiting_confirm)
        sel = session.selection_virtual()
        self.assertIsNotNone(sel)
        self.assertGreaterEqual(sel.width(), 4)
        self.assertGreaterEqual(sel.height(), 4)
        session.confirm()
        self.assertEqual(accepted, [])
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(confirmed[0], sel.intersected(session.virtual))
        self.assertTrue(session._finished)


class TestFixes(unittest.TestCase):
    """Regression tests for bugs fixed in 1.3.0."""

    def setUp(self):
        self.canvas = Canvas()
        img = QImage(200, 200, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#ffffff"))
        self.canvas.set_image(img)

    def test_record_module_imports_qdbus(self):
        # _start_gnome_shell used QDBus without importing it (NameError).
        self.assertTrue(hasattr(record_mod, "QDBus"))

    def test_undo_restores_step_counter(self):
        self.canvas._place_step_badge(QPoint(50, 50))
        self.assertEqual(self.canvas.step_counter, 2)
        self.canvas.undo()
        self.assertEqual(self.canvas.step_counter, 1)
        self.canvas.redo()
        self.assertEqual(self.canvas.step_counter, 2)

    def test_eraser_still_removes_marks_after_crop(self):
        img = self.canvas.image()
        for x in range(40, 80):
            for y in range(40, 80):
                img.setPixelColor(x, y, QColor("#ff0000"))
        self.canvas._crop_rect = QRect(0, 0, 150, 150)
        self.canvas._apply_crop()
        self.canvas.pen_width = 10
        self.canvas._erase_dab(QPoint(60, 60))
        self.assertEqual(self.canvas.image().pixelColor(60, 60).name(), "#ffffff")
        self.assertEqual(self.canvas._base.size(), self.canvas.image().size())

    def test_crop_with_offset_keeps_base_aligned(self):
        img = self.canvas.image()
        img.setPixelColor(120, 120, QColor("#ff0000"))
        self.canvas._crop_rect = QRect(100, 100, 50, 50)
        self.canvas._apply_crop()
        self.canvas.pen_width = 2
        self.canvas._erase_dab(QPoint(20, 20))
        self.assertEqual(self.canvas.image().pixelColor(20, 20).name(), "#ffffff")

    def test_undo_history_has_a_memory_budget(self):
        per_step = Canvas.history_bytes([(self.canvas._base, self.canvas.image(), 1)])
        self.canvas.MAX_HISTORY_BYTES = per_step * 3
        for i in range(10):
            self.canvas._place_step_badge(QPoint(10 + i * 5, 10))
        self.assertEqual(len(self.canvas._undo), 3)

    def test_redo_has_ctrl_y(self):
        win = EditorWindow()
        keys = [k.toString() for k in win._act_redo.shortcuts()]
        self.assertIn("Ctrl+Y", keys)
        self.assertIn("Ctrl+Shift+Z", keys)

    def test_dbus_options_are_not_double_wrapped(self):
        opts = mutter_record_area_options(cursor_mode=1, is_recording=True)
        self.assertIs(opts["is-recording"], True)
        self.assertNotIsInstance(opts["cursor-mode"], QDBusVariant)
        # QDBusVariant inside an a{sv} dict sends variant-in-variant, which
        # Mutter/portals ignore. Keep it out of option dicts entirely.
        pkg = os.path.join(os.path.dirname(__file__), "..", "quicksnipp")
        for name in os.listdir(pkg):
            if name.endswith(".py"):
                with open(os.path.join(pkg, name), encoding="utf-8") as fh:
                    self.assertNotIn("QDBusVariant(", fh.read(), name)


class TestPortalHelpers(unittest.TestCase):
    def test_request_path(self):
        self.assertEqual(
            request_path(":1.456", "tok"),
            "/org/freedesktop/portal/desktop/request/1_456/tok")

    def test_parse_streams(self):
        streams = parse_streams([
            (42, {"position": (0, 0), "size": (1920, 1080), "source_type": 1}),
            ("bad",),
            (43, {}),
        ])
        self.assertEqual([s.node for s in streams], [42, 43])
        self.assertEqual(streams[0].rect(), QRect(0, 0, 1920, 1080))
        self.assertIsNone(streams[1].rect())

    def test_pick_stream(self):
        left = PortalStream(1, (0, 0), (1920, 1080))
        right = PortalStream(2, (1920, 0), (2560, 1440))
        self.assertIs(pick_stream([left, right], QRect(2000, 100, 300, 200)), right)
        self.assertIs(pick_stream([left, right], QRect(10, 10, 300, 200)), left)
        self.assertIsNone(pick_stream([left], QRect(3000, 100, 50, 50)))
        lone = PortalStream(3)
        self.assertIs(pick_stream([lone], QRect(0, 0, 50, 50)), lone)

    def test_crop_in_stream_fractional_scale(self):
        geo = crop_in_stream(QRect(1920, 0, 2048, 1152),
                             QRect(2000, 100, 801, 401), 1.25)
        self.assertEqual(geo, (2560, 1440, 100, 125, 1460, 815, 1000, 500))
        with self.assertRaises(PortalError):
            crop_in_stream(QRect(0, 0, 100, 100), QRect(10, 10, 1, 1), 1.0)

    def test_stitch_frames_places_monitors(self):
        red = QImage(200, 100, QImage.Format.Format_ARGB32_Premultiplied)
        red.fill(QColor("#ff0000"))
        blue = QImage(200, 100, QImage.Format.Format_ARGB32_Premultiplied)
        blue.fill(QColor("#0000ff"))
        # Two 100×50 logical monitors at 2× scale.
        out = stitch_frames([(QRect(0, 0, 100, 50), red),
                             (QRect(100, 0, 100, 50), blue)],
                            QRect(0, 0, 200, 50))
        self.assertEqual((out.width(), out.height()), (400, 100))
        self.assertEqual(out.pixelColor(100, 50).name(), "#ff0000")
        self.assertEqual(out.pixelColor(300, 50).name(), "#0000ff")
        self.assertIs(stitch_frames([(None, red)], QRect(0, 0, 100, 50)), red)


class TestSandboxEnvironment(unittest.TestCase):
    def _env(self, **values):
        env = {k: v for k, v in os.environ.items()
               if k not in ("SNAP_NAME", "SNAP_REAL_HOME", "QUICKSNIPP_SANDBOX",
                            "XDG_PICTURES_DIR", "XDG_VIDEOS_DIR")}
        env.update(values)
        return mock.patch.dict(os.environ, env, clear=True)

    def test_user_dir_uses_real_home_inside_snap(self):
        with tempfile.TemporaryDirectory() as home:
            private = os.path.join(home, "snap", "quicksnipp", "12")
            os.makedirs(os.path.join(home, ".config"))
            with open(os.path.join(home, ".config", "user-dirs.dirs"), "w") as fh:
                fh.write('XDG_PICTURES_DIR="$HOME/Bilder"\n')
            with self._env(SNAP_NAME="quicksnipp", SNAP_REAL_HOME=home,
                           HOME=private,
                           XDG_PICTURES_DIR=os.path.join(private, "Pictures")):
                self.assertEqual(user_dir("PICTURES"), os.path.join(home, "Bilder"))
                self.assertEqual(user_dir("VIDEOS"), os.path.join(home, "Videos"))
                self.assertEqual(desktop_file_id(), "quicksnipp_quicksnipp")

    def test_user_dir_falls_back_to_existing_localised_folder(self):
        # user-dirs.dirs unreadable (strict `home` plug hides dotfiles).
        with tempfile.TemporaryDirectory() as home:
            private = os.path.join(home, "snap", "quicksnipp", "12")
            os.makedirs(os.path.join(home, "Bilder"))
            with self._env(SNAP_NAME="quicksnipp", SNAP_REAL_HOME=home,
                           HOME=private,
                           XDG_VIDEOS_DIR=os.path.join(private, "Videos")):
                self.assertEqual(user_dir("PICTURES"),
                                 os.path.join(home, "Bilder"))
                # Nothing localised exists: English name in the real home,
                # never the snap's private HOME.
                self.assertEqual(user_dir("VIDEOS"),
                                 os.path.join(home, "Videos"))

    def test_staged_grim_does_not_beat_portal_in_sandbox(self):
        with self._env(QUICKSNIPP_SANDBOX="1", WAYLAND_DISPLAY="wayland-0",
                       XDG_CURRENT_DESKTOP="KDE"):
            with mock.patch("shutil.which", return_value="/snap/bin/grim"):
                self.assertFalse(prefer_grim())
                self.assertIs(capture_mod.capture_backends()[0],
                              capture_mod._capture_portal_screencast)
                self.assertIs(record_mod.record_backends()[0],
                              record_mod._start_portal_gst)

    def test_wlroots_desktop_still_uses_grim_in_sandbox(self):
        with self._env(QUICKSNIPP_SANDBOX="1", WAYLAND_DISPLAY="wayland-0",
                       XDG_CURRENT_DESKTOP="labwc:wlroots"):
            self.assertTrue(prefer_grim())
            self.assertIs(capture_mod.capture_backends()[0],
                          capture_mod._capture_grim)

    def test_native_desktop_file_id(self):
        with self._env():
            self.assertEqual(desktop_file_id(), "quicksnipp")

    def test_sandbox_prefers_portal_backends(self):
        with self._env(QUICKSNIPP_SANDBOX="1", WAYLAND_DISPLAY="wayland-0",
                       XDG_CURRENT_DESKTOP="ubuntu:GNOME"):
            self.assertIs(capture_mod.capture_backends()[0],
                          capture_mod._capture_portal_screencast)
            self.assertNotIn(capture_mod._capture_mutter,
                             capture_mod.capture_backends())
            self.assertIs(record_mod.record_backends()[0],
                          record_mod._start_portal_gst)

    def test_native_gnome_keeps_mutter(self):
        if os.path.exists("/.flatpak-info"):
            self.skipTest("running inside Flatpak")
        with self._env(WAYLAND_DISPLAY="wayland-0",
                       XDG_CURRENT_DESKTOP="ubuntu:GNOME"):
            self.assertIn(capture_mod._capture_mutter,
                          capture_mod.capture_backends())
            self.assertIs(record_mod.record_backends()[0],
                          record_mod._start_mutter_gst)

    def test_encoder_stderr_goes_to_a_log_file(self):
        with tempfile.TemporaryDirectory() as cache, self._env(XDG_CACHE_HOME=cache):
            proc, log = record_mod._spawn(
                ["sh", "-c", "echo boom >&2; exit 3"], "test")
            self.assertTrue(log.startswith(cache))
            self.assertEqual(record_mod._startup_error(proc, log, 5), "boom")


if __name__ == "__main__":
    unittest.main()
