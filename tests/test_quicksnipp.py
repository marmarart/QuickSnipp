"""Unit and GUI tests for QuickSnipp."""

import os
import unittest

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

# Ensure offscreen Qt platform for testing in headless/CI environments
os.environ["QT_QPA_PLATFORM"] = "offscreen"

app = QApplication.instance() or QApplication([])

from quicksnipp.canvas import Canvas, _snap_point
from quicksnipp.editor import Canvas as EditorCanvas, EditorWindow, _snap_point as editor_snap
from quicksnipp.main import main
from quicksnipp.overlay import SnipSession
from quicksnipp.record import even_rect, RecordError
from quicksnipp.session_env import desktop_id, is_gnome, on_wayland, virtual_desktop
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


if __name__ == "__main__":
    unittest.main()
