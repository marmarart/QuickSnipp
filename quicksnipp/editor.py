"""Editor window: toolbar, menus, capture/record orchestration."""

import os
import time

from PyQt6.QtCore import QRect, Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QGuiApplication, QImage, QKeySequence
from PyQt6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout,
                             QLabel, QMainWindow, QMessageBox, QPushButton,
                             QScrollArea, QSpinBox, QToolButton, QVBoxLayout,
                             QWidget)

from .capture import CaptureError, capture_full_desktop
from .canvas import (Canvas, ColorPaletteWidget, HorizontalScrollArea,
                     PRESET_COLORS, _snap_point)
from .overlay import SnipSession
from .record import RecordError, RecordingBar, start_region_recording

# Re-export for tests and scripts that import from quicksnipp.editor
__all__ = [
    "EditorWindow",
    "Canvas",
    "ColorPaletteWidget",
    "HorizontalScrollArea",
    "_snap_point",
    "PRESET_COLORS",
]

class EditorWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QuickSnipp")
        self.resize(960, 680)

        self.canvas = Canvas()
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.canvas)
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Top horizontally scrollable bar containing all tools, colors & undo/redo
        top_bar = self._build_top_bar()

        # Bottom Action Bar: Copy/Save on Left, Status in Center, Zoom on Right
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(42)
        bottom_bar.setStyleSheet("""
            QWidget#bottom_bar {
                background: #ffffff;
                border-top: 1px solid #d4d4d4;
            }
            QPushButton {
                background: #ffffff;
                color: #333333;
                border: 1px solid #d4d4d4;
                border-radius: 3px;
                padding: 4px 12px;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #e8e8e8;
                border-color: #b8b8b8;
            }
            QPushButton#copy_btn {
                background: #0e639c;
                color: #ffffff;
                border: 1px solid #0e639c;
                font-weight: 600;
            }
            QPushButton#copy_btn:hover {
                background: #1177bb;
            }
        """)
        bottom_bar.setObjectName("bottom_bar")
        self._build_bottom_bar(bottom_bar)

        main_container = QWidget()
        main_layout = QVBoxLayout(main_container)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(top_bar)
        main_layout.addWidget(self.scroll, stretch=1)
        main_layout.addWidget(bottom_bar)
        self.setCentralWidget(main_container)

        self._build_menu_bar()
        self.setAcceptDrops(True)
        self._session: SnipSession | None = None
        self._rec_session = None
        self._rec_bar: RecordingBar | None = None
        self._wire_canvas()
        self._set_status_text("Ctrl+N new snip · Ctrl+Shift+R video · Ctrl+V paste · Ctrl+Z undo · Ctrl+C copy · Ctrl+S save · Esc discard")

    # --- UI construction ------------------------------------------------------

    def _build_menu_bar(self):
        mb = self.menuBar()

        def _add_action(menu, text, slot, shortcut=None):
            act = QAction(text, self)
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.triggered.connect(slot)
            menu.addAction(act)
            return act

        # File Menu
        menu_file = mb.addMenu("&File")
        _add_action(menu_file, "New Snip", self.start_snip, "Ctrl+N")
        _add_action(menu_file, "Capture Video", self.start_record, "Ctrl+Shift+R")
        _add_action(menu_file, "Paste Image", self.paste_from_clipboard, "Ctrl+V")
        _add_action(menu_file, "Save…", self.save_to_file, "Ctrl+S")
        menu_file.addSeparator()
        _add_action(menu_file, "Discard", self.discard, "Esc")
        menu_file.addSeparator()
        _add_action(menu_file, "Quit", QApplication.quit, "Ctrl+Q")

        # Edit Menu
        menu_edit = mb.addMenu("&Edit")
        _add_action(menu_edit, "Undo", self.canvas.undo, "Ctrl+Z")
        _add_action(menu_edit, "Redo", self.canvas.redo, "Ctrl+Shift+Z")
        menu_edit.addSeparator()
        _add_action(menu_edit, "Copy", self.copy_to_clipboard, "Ctrl+C")

        # Tools Menu
        menu_tools = mb.addMenu("&Tools")
        for k, lbl in (("pen", "Pen"), ("highlighter", "Highlighter"),
                       ("eraser", "Eraser"),
                       ("arrow", "Arrow"), ("line", "Line"),
                       ("rect", "Rectangle"), ("ellipse", "Circle"),
                       ("step", "Step Badge"), ("text", "Text"),
                       ("blur", "Blur / Pixelate"), ("crop", "Crop")):
            _add_action(menu_tools, lbl, lambda checked=False, t=k: self._set_tool_and_check(t))

        # View Menu
        menu_view = mb.addMenu("&View")
        _add_action(menu_view, "Zoom In", self._zoom_in, "Ctrl++")
        _add_action(menu_view, "Zoom Out", self._zoom_out, "Ctrl+-")
        _add_action(menu_view, "Fit to Window", self._zoom_fit, "Ctrl+0")
        _add_action(menu_view, "Actual Size (100%)", self._zoom_100, "Ctrl+1")

    def _build_top_bar(self) -> QWidget:
        # Top toolbar inside a horizontal scroll area (translates vertical mouse wheel to horizontal scroll)
        self.top_scroll = HorizontalScrollArea()
        self.top_scroll.setFixedHeight(48)
        self.top_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.top_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.top_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.top_scroll.setWidgetResizable(True)
        self.top_scroll.setStyleSheet("""
            QScrollArea {
                background: #ffffff;
                border-bottom: 1px solid #d4d4d4;
            }
            QScrollBar:horizontal {
                height: 6px;
                background: #f3f3f3;
            }
            QScrollBar::handle:horizontal {
                background: #c0c0c0;
                border-radius: 3px;
                min-width: 24px;
            }
            QScrollBar::handle:horizontal:hover {
                background: #0e639c;
            }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
                width: 0px;
            }
        """)

        container = QWidget()
        container.setStyleSheet("""
            QToolButton, QPushButton {
                background: #ffffff;
                color: #333333;
                border: 1px solid #d4d4d4;
                border-radius: 3px;
                padding: 4px 10px;
                font-size: 12px;
            }
            QToolButton:hover, QPushButton:hover {
                background: #e8e8e8;
                border-color: #b8b8b8;
            }
            QToolButton:checked {
                background: #e8f2f8;
                color: #0e639c;
                border-color: #0e639c;
                font-weight: 600;
            }
            QToolButton#snip_btn {
                background: #0e639c;
                color: #ffffff;
                border: 1px solid #0e639c;
                font-weight: 600;
                padding: 4px 12px;
            }
            QToolButton#snip_btn:hover {
                background: #1177bb;
            }
            QToolButton#record_btn {
                background: #ffffff;
                color: #a1260d;
                border: 1px solid #d4d4d4;
                font-weight: 600;
                padding: 4px 12px;
            }
            QToolButton#record_btn:hover {
                background: #fde7e9;
                border-color: #a1260d;
            }
        """)
        c_layout = QHBoxLayout(container)
        c_layout.setContentsMargins(8, 6, 8, 6)
        c_layout.setSpacing(4)

        btn_snip = QToolButton()
        btn_snip.setObjectName("snip_btn")
        btn_snip.setText("New Snip")
        btn_snip.setShortcut(QKeySequence("Ctrl+N"))
        btn_snip.setFixedHeight(30)
        btn_snip.clicked.connect(self.start_snip)
        c_layout.addWidget(btn_snip)

        btn_record = QToolButton()
        btn_record.setObjectName("record_btn")
        btn_record.setText("Video")
        btn_record.setToolTip("Capture video of a screen region (Ctrl+Shift+R)")
        btn_record.setShortcut(QKeySequence("Ctrl+Shift+R"))
        btn_record.setFixedHeight(30)
        btn_record.clicked.connect(self.start_record)
        c_layout.addWidget(btn_record)

        sep1 = QFrame()
        sep1.setFrameShape(QFrame.Shape.VLine)
        sep1.setStyleSheet("color: #d4d4d4;")
        c_layout.addWidget(sep1)

        self.tool_actions = {}
        self.tool_buttons = {}

        for key, label in (("pen", "Pen"), ("highlighter", "Highlight"),
                           ("eraser", "Eraser"),
                           ("arrow", "Arrow"), ("line", "Line"),
                           ("rect", "Rect"), ("ellipse", "Circle"),
                           ("step", "Step"), ("text", "Text"),
                           ("blur", "Blur"), ("crop", "Crop")):
            btn = QToolButton()
            btn.setText(label)
            btn.setCheckable(True)
            btn.setFixedHeight(30)
            btn.clicked.connect(lambda checked=False, k=key: self._set_tool(k))
            c_layout.addWidget(btn)
            self.tool_buttons[key] = btn

            act = QAction(label, self)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, k=key: self._set_tool(k))
            self.tool_actions[key] = act

        self.tool_buttons["pen"].setChecked(True)
        self.tool_actions["pen"].setChecked(True)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.VLine)
        sep2.setStyleSheet("color: #d4d4d4;")
        c_layout.addWidget(sep2)

        self.color_palette = ColorPaletteWidget(self.canvas.color)
        self.color_palette.color_selected.connect(self._on_palette_color_selected)
        c_layout.addWidget(self.color_palette)

        c_layout.addWidget(self._make_width_spin())

        sep3 = QFrame()
        sep3.setFrameShape(QFrame.Shape.VLine)
        sep3.setStyleSheet("color: #d4d4d4;")
        c_layout.addWidget(sep3)

        btn_undo = QPushButton("Undo")
        btn_undo.setToolTip("Undo (Ctrl+Z)")
        btn_undo.setFixedHeight(30)
        btn_undo.clicked.connect(self.canvas.undo)
        c_layout.addWidget(btn_undo)

        btn_redo = QPushButton("Redo")
        btn_redo.setToolTip("Redo (Ctrl+Shift+Z)")
        btn_redo.setFixedHeight(30)
        btn_redo.clicked.connect(self.canvas.redo)
        c_layout.addWidget(btn_redo)

        c_layout.addStretch(1)

        self.top_scroll.setWidget(container)
        return self.top_scroll

    def _build_bottom_bar(self, bottom_bar: QWidget):
        b_layout = QHBoxLayout(bottom_bar)
        b_layout.setContentsMargins(12, 6, 12, 6)
        b_layout.setSpacing(8)

        # Bottom Left: Primary Action Buttons
        self.btn_copy = QPushButton("Copy")
        self.btn_copy.setObjectName("copy_btn")
        self.btn_copy.setToolTip("Copy to clipboard (Ctrl+C)")
        self.btn_copy.setFixedHeight(30)
        self.btn_copy.clicked.connect(self.copy_to_clipboard)
        b_layout.addWidget(self.btn_copy)

        self.btn_save = QPushButton("Save")
        self.btn_save.setToolTip("Save PNG (Ctrl+S)")
        self.btn_save.setFixedHeight(30)
        self.btn_save.clicked.connect(self.save_to_file)
        b_layout.addWidget(self.btn_save)

        self.btn_paste = QPushButton("Paste")
        self.btn_paste.setToolTip("Paste image (Ctrl+V)")
        self.btn_paste.setFixedHeight(30)
        self.btn_paste.clicked.connect(self.paste_from_clipboard)
        b_layout.addWidget(self.btn_paste)

        self.btn_discard = QPushButton("Discard")
        self.btn_discard.setToolTip("Discard snip (Esc)")
        self.btn_discard.setFixedHeight(30)
        self.btn_discard.clicked.connect(self.discard)
        b_layout.addWidget(self.btn_discard)

        b_layout.addSpacing(12)

        # Center: Status & Helpful Hints
        self._status_label = QLabel("Ctrl+N new snip · Draw, then copy or save")
        self._status_label.setStyleSheet("color: #6e6e6e; font-size: 12px;")
        b_layout.addWidget(self._status_label, stretch=1)

        # Bottom Right: Zoom Controls
        btn_zoom_out = QPushButton("−")
        btn_zoom_out.setToolTip("Zoom Out (Ctrl+-)")
        btn_zoom_out.setFixedSize(28, 28)
        btn_zoom_out.setStyleSheet("font-size: 14px; padding: 0;")
        btn_zoom_out.clicked.connect(self._zoom_out)
        b_layout.addWidget(btn_zoom_out)

        self._zoom_label = QLabel("100%")
        self._zoom_label.setStyleSheet("color: #6e6e6e; font-size: 12px; padding: 0 6px;")
        b_layout.addWidget(self._zoom_label)

        btn_zoom_in = QPushButton("+")
        btn_zoom_in.setToolTip("Zoom In (Ctrl++)")
        btn_zoom_in.setFixedSize(28, 28)
        btn_zoom_in.setStyleSheet("font-size: 14px; padding: 0;")
        btn_zoom_in.clicked.connect(self._zoom_in)
        b_layout.addWidget(btn_zoom_in)

        btn_zoom_fit = QPushButton("Fit")
        btn_zoom_fit.setToolTip("Fit to Window (Ctrl+0)")
        btn_zoom_fit.setFixedHeight(28)
        btn_zoom_fit.clicked.connect(self._zoom_fit)
        b_layout.addWidget(btn_zoom_fit)

        btn_zoom_100 = QPushButton("1:1")
        btn_zoom_100.setToolTip("Actual Size 100% (Ctrl+1)")
        btn_zoom_100.setFixedHeight(28)
        btn_zoom_100.clicked.connect(self._zoom_100)
        b_layout.addWidget(btn_zoom_100)

    def _make_width_spin(self) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(1, 20)
        spin.setValue(4)
        spin.setPrefix("Width ")
        spin.setFixedHeight(30)
        spin.setStyleSheet("""
            QSpinBox {
                background: #ffffff;
                color: #333333;
                border: 1px solid #d4d4d4;
                border-radius: 3px;
                padding: 2px 6px;
                font-size: 12px;
            }
            QSpinBox:hover, QSpinBox:focus {
                border-color: #0e639c;
            }
        """)
        spin.valueChanged.connect(lambda v: setattr(self.canvas, "pen_width", v))
        return spin

    def _wire_canvas(self):
        self.canvas.copy_requested.connect(self.copy_to_clipboard)
        self.canvas.paste_requested.connect(self.paste_from_clipboard)
        self.canvas.save_requested.connect(self.save_to_file)
        self.canvas.discard_requested.connect(self.discard)
        self.canvas.image_changed.connect(self._on_image_changed)
        self.canvas.zoom_changed.connect(
            lambda z: self._zoom_label.setText(f"{int(round(z * 100))}%"))

    def _zoom_in(self):
        self.canvas.set_zoom(self.canvas.zoom_factor * 1.25)

    def _zoom_out(self):
        self.canvas.set_zoom(self.canvas.zoom_factor / 1.25)

    def _zoom_100(self):
        self.canvas.set_zoom(1.0)

    def _zoom_fit(self):
        img = self.canvas.image()
        if img is None:
            return
        vp = self.scroll.viewport().size()
        vw = max(10, vp.width() - 20)
        vh = max(10, vp.height() - 20)
        scale = min(vw / img.width(), vh / img.height(), 1.0)
        self.canvas.set_zoom(scale)

    def _set_status_text(self, msg: str):
        if hasattr(self, "_status_label"):
            self._status_label.setText(msg)
        self.statusBar().showMessage(msg)

    def _on_image_changed(self):
        has = self.canvas.has_image()
        self._set_status_text(
            "Snip loaded — draw, add text or crop, then click Copy or Ctrl+C"
            if has else
            "Ctrl+N new snip · Ctrl+V paste · Ctrl+Z undo · Ctrl+C copy · Ctrl+S save · Esc discard")

    def _set_tool_and_check(self, tool: str):
        self._set_tool(tool)

    def _set_tool(self, tool: str):
        if tool != "crop" and self.canvas.has_pending_crop():
            self.canvas.cancel_pending()
        self.canvas.tool = tool
        for k, btn in getattr(self, "tool_buttons", {}).items():
            btn.setChecked(k == tool)
        for k, act in getattr(self, "tool_actions", {}).items():
            act.setChecked(k == tool)
        cursors = {"pen": Qt.CursorShape.CrossCursor,
                   "highlighter": Qt.CursorShape.CrossCursor,
                   "eraser": Qt.CursorShape.CrossCursor,
                   "arrow": Qt.CursorShape.CrossCursor,
                   "line": Qt.CursorShape.CrossCursor,
                   "rect": Qt.CursorShape.CrossCursor,
                   "ellipse": Qt.CursorShape.CrossCursor,
                   "step": Qt.CursorShape.PointingHandCursor,
                   "blur": Qt.CursorShape.CrossCursor,
                   "text": Qt.CursorShape.IBeamCursor,
                   "crop": Qt.CursorShape.CrossCursor}
        self.canvas.setCursor(cursors.get(tool, Qt.CursorShape.ArrowCursor))
        if tool == "crop":
            self._set_status_text(
                "Drag a crop area, pull the handles to adjust, then ✓ or Enter to apply")
        elif tool == "blur":
            self._set_status_text(
                "Drag a rectangle over sensitive text or details to pixelate")
        elif tool == "highlighter":
            self._set_status_text(
                "Draw over text to highlight with semi-transparent color")
        elif tool == "eraser":
            self._set_status_text(
                "Brush over pen, shapes, or text to remove them — the snip underneath stays")
        elif tool == "step":
            self._set_status_text(
                "Click anywhere on the snip to place numbered step badges (①, ②, ③...)")

    def _on_palette_color_selected(self, color: QColor):
        self.canvas.color = color

    def _set_preset_color(self, hex_color: str):
        self.canvas.color = QColor(hex_color)
        if hasattr(self, "color_palette"):
            self.color_palette.set_color(self.canvas.color)

    def _pick_color(self):
        if hasattr(self, "color_palette"):
            self.color_palette._pick_custom()

    # --- snip flow ------------------------------------------------------------

    def start_snip(self, copy_to_clipboard: bool = False,
                   output_path: str | None = None,
                   exit_on_cancel: bool = False):
        self._silent_clipboard = copy_to_clipboard
        self._output_path = output_path
        self._exit_on_cancel = exit_on_cancel
        self.hide()
        # Give the compositor a moment to actually remove our window.
        QTimer.singleShot(350, self._do_capture)

    def start_record(self, output_path: str | None = None,
                     exit_on_cancel: bool = False):
        if self._rec_session is not None:
            return
        # QAction.triggered / QToolButton.clicked pass a bool; ignore it.
        if not isinstance(output_path, str):
            output_path = None
        self._silent_clipboard = False
        self._output_path = None
        self._record_output_path = output_path
        self._exit_on_cancel = exit_on_cancel
        self.hide()
        QTimer.singleShot(350, self._do_record_select)

    def capture_fullscreen(self, copy_to_clipboard: bool = False,
                           output_path: str | None = None):
        try:
            image = capture_full_desktop()
        except CaptureError as exc:
            QMessageBox.critical(None, "QuickSnipp", str(exc))
            QApplication.quit()
            return
        if copy_to_clipboard:
            QGuiApplication.clipboard().setImage(image)
        if output_path:
            path = output_path if output_path.lower().endswith(".png") else output_path + ".png"
            image.save(path, "PNG")
        if copy_to_clipboard or output_path:
            QApplication.quit()
        else:
            self.canvas.set_image(image)
            self._restore_window()

    def _do_capture(self):
        try:
            image = capture_full_desktop()
        except CaptureError as exc:
            self.show()
            self.raise_()
            QMessageBox.critical(self, "QuickSnipp", str(exc))
            return
        session = SnipSession(image, parent=self)
        self._session = session
        session.accepted.connect(
            lambda rect: self._on_snip_accepted(image, rect))
        session.canceled.connect(self._on_snip_canceled)
        session.start()

    def _on_snip_accepted(self, image: QImage, rect: QRect):
        self._session = None
        cropped = image.copy(rect)
        if getattr(self, "_silent_clipboard", False):
            QGuiApplication.clipboard().setImage(cropped)
        if getattr(self, "_output_path", None):
            out = self._output_path
            path = out if out.lower().endswith(".png") else out + ".png"
            cropped.save(path, "PNG")
        if getattr(self, "_silent_clipboard", False) or getattr(self, "_output_path", None):
            QApplication.quit()
        else:
            self.canvas.set_image(cropped)
            self._restore_window()

    def _on_snip_canceled(self):
        self._session = None
        if (getattr(self, "_exit_on_cancel", False)
                or getattr(self, "_silent_clipboard", False)
                or getattr(self, "_output_path", None)):
            QApplication.quit()
        else:
            self._restore_window()

    def _restore_window(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _do_record_select(self):
        try:
            image = capture_full_desktop()
        except CaptureError as exc:
            self.show()
            self.raise_()
            QMessageBox.critical(self, "QuickSnipp", str(exc))
            if getattr(self, "_exit_on_cancel", False):
                QApplication.quit()
            return
        session = SnipSession(image, parent=self, confirm_record=True)
        self._session = session
        session.region_confirmed.connect(self._on_record_region)
        session.canceled.connect(self._on_snip_canceled)
        session.start()

    def _on_record_region(self, virt_rect: QRect):
        self._session = None
        QTimer.singleShot(350, lambda: self._begin_recording(QRect(virt_rect)))

    def _begin_recording(self, virt_rect: QRect):
        try:
            self._rec_session = start_region_recording(
                virt_rect, getattr(self, "_record_output_path", None))
        except RecordError as exc:
            self._rec_session = None
            self.show()
            self.raise_()
            QMessageBox.critical(self, "QuickSnipp", str(exc))
            if getattr(self, "_exit_on_cancel", False):
                QApplication.quit()
            return
        bar = RecordingBar()
        bar.stop_requested.connect(self._stop_recording)
        bar.place_outside(virt_rect)
        bar.show()
        bar.raise_()
        bar.activateWindow()
        self._rec_bar = bar

    def _stop_recording(self, notify: bool = True):
        bar = self._rec_bar
        self._rec_bar = None
        if bar is not None:
            try:
                bar.stop_requested.disconnect()
            except TypeError:
                pass
            bar.hide()
            bar.deleteLater()
        path = None
        session = self._rec_session
        self._rec_session = None
        if session is not None:
            try:
                path = session.stop()
            except Exception as exc:  # noqa: BLE001 - surface encoder errors
                if notify:
                    QMessageBox.warning(None, "QuickSnipp",
                                        f"Recording stopped with an error: {exc}")
                if getattr(self, "_exit_on_cancel", False):
                    QApplication.quit()
                elif notify:
                    self._restore_window()
                return
        if getattr(self, "_exit_on_cancel", False):
            if path:
                print(path)
            QApplication.quit()
            return
        if not notify:
            return
        self._restore_window()
        if path:
            self._set_status_text(f"Saved recording to {path}")
            QMessageBox.information(
                self, "QuickSnipp", f"Saved recording to:\n{path}")

    def closeEvent(self, event):
        if self._rec_session is not None:
            self._stop_recording(notify=False)
        super().closeEvent(event)

    # --- actions ----------------------------------------------------------------

    def copy_to_clipboard(self):
        img = self.canvas.image()
        if img is None:
            return
        QGuiApplication.clipboard().setImage(img)
        self.statusBar().showMessage("Copied to clipboard", 3000)

    def paste_from_clipboard(self):
        cb = QGuiApplication.clipboard()
        img = cb.image()
        if img is not None and not img.isNull():
            self.canvas.set_image(img)
            self.statusBar().showMessage("Pasted image from clipboard", 3000)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if event.mimeData().hasImage():
            img = QImage(event.mimeData().imageData())
            if not img.isNull():
                self.canvas.set_image(img)
                self.statusBar().showMessage("Loaded dropped image", 3000)
                event.acceptProposedAction()
                return
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                img = QImage(path)
                if not img.isNull():
                    self.canvas.set_image(img)
                    self.statusBar().showMessage(f"Loaded {os.path.basename(path)}", 3000)
                    event.acceptProposedAction()
                    return

    def save_to_file(self):
        img = self.canvas.image()
        if img is None:
            return
        pictures = os.path.expanduser("~/Pictures")
        os.makedirs(pictures, exist_ok=True)
        default = os.path.join(
            pictures, time.strftime("snipp-%Y%m%d-%H%M%S.png"))
        path, _ = QFileDialog.getSaveFileName(
            self, "Save snip", default, "PNG image (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        if img.save(path, "PNG"):
            self.statusBar().showMessage(f"Saved to {path}", 5000)
        else:
            QMessageBox.warning(self, "QuickSnipp",
                                f"Could not save to {path}")

    def discard(self):
        if self.canvas.cancel_pending():
            return
        self.canvas.set_image(None)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.discard()
            return
        super().keyPressEvent(event)
