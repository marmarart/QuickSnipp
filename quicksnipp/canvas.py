"""Canvas widget and drawing tools for QuickSnipp."""

import math

from PyQt6.QtCore import QPoint, QPointF, QRect, Qt, pyqtSignal
from PyQt6.QtGui import (QColor, QImage, QKeySequence, QPainter, QPainterPath,
                         QPen)
from PyQt6.QtWidgets import (QColorDialog, QLineEdit, QMenu, QPushButton,
                             QScrollArea, QToolButton, QWidget, QHBoxLayout)

from .theme import current as theme_tokens

PEN_WIDTHS = (2, 4, 6, 10)
DEFAULT_COLOR = "#ff4d4d"

PRESET_COLORS = [
    ("#ff4d4d", "Red"),
    ("#ff9933", "Orange"),
    ("#ffea00", "Yellow"),
    ("#4cd964", "Green"),
    ("#4da3ff", "Blue"),
    ("#b366ff", "Purple"),
    ("#ffffff", "White"),
    ("#1b1e23", "Dark"),
]


class HorizontalScrollArea(QScrollArea):
    """Horizontal scroll area that translates vertical mouse wheel events to horizontal scrolling."""

    def wheelEvent(self, event):
        if event.angleDelta().y() != 0:
            delta = event.angleDelta().y()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - delta
            )
            event.accept()
        else:
            super().wheelEvent(event)


class ColorPaletteWidget(QWidget):
    color_selected = pyqtSignal(QColor)

    def __init__(self, current_color: QColor, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(6)
        self._buttons = []
        self._current_hex = current_color.name().lower()

        for hex_col, name in PRESET_COLORS:
            btn = QPushButton()
            btn.setToolTip(f"{name} ({hex_col})")
            btn.setFixedSize(26, 26)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, c=hex_col: self._on_color_clicked(c))
            layout.addWidget(btn)
            self._buttons.append((hex_col.lower(), btn))

        self.custom_btn = QPushButton("…")
        self.custom_btn.setToolTip("Custom color…")
        self.custom_btn.setFixedSize(30, 26)
        self.custom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.custom_btn.clicked.connect(self._pick_custom)
        layout.addWidget(self.custom_btn)

        self.apply_theme(theme_tokens())

    def apply_theme(self, t: dict | None = None):
        t = t or theme_tokens()
        self._theme = t
        self.custom_btn.setStyleSheet(
            f"QPushButton {{ background: {t['panel']}; color: {t['text']}; "
            f"border: 1px solid {t['border']}; border-radius: 3px; "
            f"font-size: 14px; font-weight: bold; }} "
            f"QPushButton:hover {{ background: {t['hover']}; border-color: {t['accent']}; }}"
        )
        self._refresh_styles()

    def _refresh_styles(self):
        t = getattr(self, "_theme", None) or theme_tokens()
        for hex_col, btn in self._buttons:
            is_active = (hex_col == self._current_hex)
            border = (f"2px solid {t['accent']}" if is_active
                      else f"1px solid {t['swatch_ring']}")
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; border-radius: 3px; border: {border}; "
                f"min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; }} "
                f"QPushButton:hover {{ border: 2px solid {t['accent']}; }}"
            )

    def set_color(self, color: QColor):
        self._current_hex = color.name().lower()
        self._refresh_styles()

    def _on_color_clicked(self, hex_col: str):
        self._current_hex = hex_col.lower()
        self._refresh_styles()
        self.color_selected.emit(QColor(hex_col))

    def _pick_custom(self):
        col = QColorDialog.getColor(QColor(self._current_hex), self, "Select Color")
        if col.isValid():
            self.set_color(col)
            self.color_selected.emit(col)


def _snap_point(start: QPoint, pos: QPoint, tool: str, shift_held: bool) -> QPoint:
    if not shift_held or start is None or pos is None:
        return pos
    dx = pos.x() - start.x()
    dy = pos.y() - start.y()
    if tool in ("line", "arrow"):
        dist = math.hypot(dx, dy)
        angle = math.atan2(dy, dx)
        step = math.pi / 4  # 45 degrees
        snapped = round(angle / step) * step
        return QPoint(int(start.x() + dist * math.cos(snapped)),
                      int(start.y() + dist * math.sin(snapped)))
    elif tool in ("rect", "ellipse", "blur"):
        side = max(abs(dx), abs(dy))
        sx = 1 if dx >= 0 else -1
        sy = 1 if dy >= 0 else -1
        return QPoint(start.x() + sx * side, start.y() + sy * side)
    return pos


class Canvas(QWidget):
    """1:1 image canvas with pen / line / arrow / rect / text / crop / eraser tools."""

    MAX_HISTORY = 15
    # Each step keeps two full images; a dual-4K snip is ~66 MB per copy.
    MAX_HISTORY_BYTES = 512 * 1024 * 1024

    image_changed = pyqtSignal()
    zoom_changed = pyqtSignal(float)
    modified = pyqtSignal()
    copy_requested = pyqtSignal()
    paste_requested = pyqtSignal()
    save_requested = pyqtSignal()
    discard_requested = pyqtSignal()

    FREEHAND_TOOLS = ("pen", "highlighter")
    SHAPE_TOOLS = ("line", "arrow", "rect", "ellipse", "blur")

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image: QImage | None = None
        # Background without pen/shapes/text — eraser restores from here.
        # Blur/crop commit into _base so those changes stay when erasing.
        self._base: QImage | None = None
        self.tool = "pen"
        self.color = QColor(DEFAULT_COLOR)
        self.pen_width = 4
        self.step_counter = 1
        self.zoom_factor: float = 1.0
        self._stroke: list[QPoint] | None = None
        self._erasing = False
        self._erase_last: QPoint | None = None
        self._shape_start: QPoint | None = None
        self._shape_end: QPoint | None = None
        self._text_editor: QLineEdit | None = None
        self._text_pos: QPoint | None = None
        # crop state: _crop_rect persists after the drag so it can be
        # adjusted; _crop_mode is None (idle) / "draw" / "move" / a handle id
        self._crop_rect: QRect | None = None
        self._crop_mode: str | None = None
        self._crop_anchor: QPoint | None = None
        self._crop_orig: QRect | None = None
        self._move_offset: QPoint | None = None
        # (base, image, step_counter) snapshots
        self._undo: list[tuple[QImage, QImage, int]] = []
        self._redo: list[tuple[QImage, QImage, int]] = []
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._crop_ok = QToolButton(self)
        self._crop_ok.setText("✓")
        self._crop_ok.setToolTip("Apply crop (Enter)")
        self._crop_ok.clicked.connect(self._apply_crop)
        self._crop_cancel = QToolButton(self)
        self._crop_cancel.setText("✕")
        self._crop_cancel.setToolTip("Cancel crop (Esc)")
        self._crop_cancel.clicked.connect(self._clear_crop)
        for btn in (self._crop_ok, self._crop_cancel):
            btn.setFixedSize(30, 30)
            btn.hide()

        self._refresh_size()

    def apply_theme(self, t: dict | None = None):
        self._theme = dict(t) if t is not None else theme_tokens()
        self.update()

    def _accent(self) -> QColor:
        t = getattr(self, "_theme", None) or theme_tokens()
        return QColor(t["accent"])

    # --- image state ----------------------------------------------------

    def has_image(self) -> bool:
        return self._image is not None

    def image(self) -> QImage | None:
        return self._image

    def set_image(self, img: QImage | None, clear_history: bool = True):
        self._image = img.convertToFormat(
            QImage.Format.Format_ARGB32_Premultiplied) if img is not None else None
        self._base = self._image.copy() if self._image is not None else None
        self._stroke = None
        self._erasing = False
        self._erase_last = None
        self._shape_start = None
        self._shape_end = None
        self._clear_crop()
        if getattr(self, "_text_editor", None) is not None:
            self._text_editor.deleteLater()
            self._text_editor = None
        if clear_history:
            self._undo.clear()
            self._redo.clear()
            self.step_counter = 1
            self.zoom_factor = 1.0
            self.zoom_changed.emit(self.zoom_factor)
        self._refresh_size()
        self.update()
        self.image_changed.emit()

    def set_zoom(self, factor: float):
        factor = max(0.2, min(5.0, factor))
        if abs(factor - self.zoom_factor) < 0.005:
            return
        self.zoom_factor = factor
        self._refresh_size()
        if self._crop_rect is not None:
            self._show_crop_buttons()
        self.update()
        self.zoom_changed.emit(self.zoom_factor)

    def _to_image_point(self, pt: QPoint) -> QPoint:
        if abs(self.zoom_factor - 1.0) < 0.001:
            return pt
        return QPoint(int(pt.x() / self.zoom_factor), int(pt.y() / self.zoom_factor))

    def _refresh_size(self):
        if self._image is None:
            self.setFixedSize(720, 420)
        else:
            w = max(1, int(self._image.width() * self.zoom_factor))
            h = max(1, int(self._image.height() * self.zoom_factor))
            self.setFixedSize(w, h)

    # --- undo / redo ----------------------------------------------------

    def _snapshot(self) -> tuple[QImage, QImage, int]:
        return (self._base.copy(), self._image.copy(), self.step_counter)

    def _restore(self, snap: tuple[QImage, QImage, int]):
        self._base, self._image, self.step_counter = snap
        self._refresh_size()
        self.update()
        self.image_changed.emit()

    def _trim_history(self, stack: list):
        while len(stack) > self.MAX_HISTORY:
            stack.pop(0)
        while len(stack) > 1 and self.history_bytes(stack) > self.MAX_HISTORY_BYTES:
            stack.pop(0)

    @staticmethod
    def history_bytes(stack: list) -> int:
        return sum(base.sizeInBytes() + img.sizeInBytes()
                   for base, img, _ in stack)

    def _push_undo(self):
        if self._image is None or self._base is None:
            return
        self._undo.append(self._snapshot())
        self._trim_history(self._undo)
        self._redo.clear()

    def undo(self):
        if not self._undo or self._image is None:
            return
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())

    def redo(self):
        if not self._redo or self._image is None:
            return
        self._undo.append(self._snapshot())
        self._trim_history(self._undo)
        self._restore(self._redo.pop())

    # --- painting -----------------------------------------------------------

    def paintEvent(self, event):
        t = getattr(self, "_theme", None) or theme_tokens()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(t["panel_alt"]))
        if self._image is None:
            p.setPen(QColor(t["text_muted"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "No snip yet — click  New Snip  to capture a region")
            p.end()
            return

        p.save()
        if abs(self.zoom_factor - 1.0) > 0.001:
            p.scale(self.zoom_factor, self.zoom_factor)

        p.drawImage(0, 0, self._image)

        if self._stroke and len(self._stroke) > 1 and self.tool != "eraser":
            p.setPen(self._pen())
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath(QPointF(self._stroke[0]))
            for pt in self._stroke[1:]:
                path.lineTo(QPointF(pt))
            p.drawPath(path)

        if self._shape_start is not None and self._shape_end is not None:
            p.setPen(self._pen())
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._draw_shape(p, self.tool, self._shape_start, self._shape_end)

        if self._crop_rect is not None:
            bounds = self._image.rect()
            r = self._crop_rect.intersected(bounds)
            # dim everything outside the crop rect
            shade = QColor(0, 0, 0, 130)
            p.fillRect(QRect(0, 0, bounds.width(), r.top()), shade)
            p.fillRect(QRect(0, r.bottom() + 1, bounds.width(),
                             bounds.height() - r.bottom() - 1), shade)
            p.fillRect(QRect(0, r.top(), r.left(), r.height() + 1), shade)
            p.fillRect(QRect(r.right() + 1, r.top(),
                             bounds.width() - r.right() - 1, r.height() + 1), shade)
            accent = self._accent()
            pen = QPen(accent, 1.0 / self.zoom_factor, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawRect(r)
            p.setPen(accent)
            p.drawText(r.left(), max(14, r.top() - 6),
                       f"{r.width()} × {r.height()}")
            # resize handles (only when not mid-drag)
            if self._crop_mode is None:
                p.setPen(QPen(accent, 1.0 / self.zoom_factor))
                p.setBrush(QColor(t["panel"]))
                h_size = max(6, int(8 / self.zoom_factor))
                h_half = h_size // 2
                for c in self._handle_points(r).values():
                    p.drawRect(QRect(c.x() - h_half, c.y() - h_half, h_size, h_size))

        p.restore()
        p.end()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self.set_zoom(self.zoom_factor * 1.15)
            elif delta < 0:
                self.set_zoom(self.zoom_factor / 1.15)
            event.accept()
        else:
            super().wheelEvent(event)

    def _pen(self) -> QPen:
        if self.tool == "highlighter":
            c = QColor(self.color)
            c.setAlpha(110)
            return QPen(c, max(14, self.pen_width * 3), Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        pen = QPen(self.color, self.pen_width, Qt.PenStyle.SolidLine,
                   Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        return pen

    @staticmethod
    def _draw_shape(p: QPainter, tool: str, start: QPoint, end: QPoint):
        if tool == "rect":
            p.drawRect(QRect(start, end).normalized())
            return
        if tool == "ellipse":
            p.drawEllipse(QRect(start, end).normalized())
            return
        if tool == "blur":
            r = QRect(start, end).normalized()
            p.setPen(QPen(QColor(theme_tokens()["accent"]), 1, Qt.PenStyle.DashLine))
            p.drawRect(r)
            p.fillRect(r, QColor(0, 0, 0, 80))
            return
        p.drawLine(start, end)
        if tool == "arrow":
            angle = math.atan2(end.y() - start.y(), end.x() - start.x())
            head = 10 + p.pen().width() * 3
            for offset in (math.radians(155), math.radians(-155)):
                tip = QPointF(end)
                wing = QPointF(end.x() + head * math.cos(angle + offset),
                               end.y() + head * math.sin(angle + offset))
                p.drawLine(tip, wing)

    def _commit_base_rect(self, rect: QRect):
        """Bake a region of the working image into the eraser background."""
        if self._image is None or self._base is None:
            return
        r = rect.intersected(self._image.rect()).intersected(self._base.rect())
        if r.isEmpty():
            return
        p = QPainter(self._base)
        p.drawImage(r.topLeft(), self._image, r)
        p.end()

    def _eraser_radius(self) -> int:
        return max(8, int(self.pen_width * 3.5))

    def _erase_dab(self, pos: QPoint):
        """Restore the screenshot under annotations in a circular brush dab."""
        if self._image is None or self._base is None:
            return
        r = self._eraser_radius()
        p = QPainter(self._image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addEllipse(QPointF(pos), float(r), float(r))
        p.setClipPath(path)
        p.drawImage(0, 0, self._base)
        p.end()

    def _erase_line(self, start: QPoint, end: QPoint):
        dist = math.hypot(end.x() - start.x(), end.y() - start.y())
        step = max(1.0, self._eraser_radius() / 2.5)
        if dist < 0.5:
            self._erase_dab(end)
            return
        n = max(1, int(dist / step))
        for i in range(n + 1):
            t = i / n
            self._erase_dab(QPoint(
                int(start.x() + (end.x() - start.x()) * t),
                int(start.y() + (end.y() - start.y()) * t),
            ))

    def _apply_blur(self, rect: QRect):
        if self._image is None:
            return
        r = rect.intersected(self._image.rect())
        if r.width() < 4 or r.height() < 4:
            return
        self._push_undo()
        sub = self._image.copy(r)
        block_size = max(6, self.pen_width * 2)
        small_w = max(1, r.width() // block_size)
        small_h = max(1, r.height() // block_size)
        pixelated = sub.scaled(small_w, small_h,
                               Qt.AspectRatioMode.IgnoreAspectRatio,
                               Qt.TransformationMode.FastTransformation)
        pixelated = pixelated.scaled(r.width(), r.height(),
                                     Qt.AspectRatioMode.IgnoreAspectRatio,
                                     Qt.TransformationMode.FastTransformation)
        p = QPainter(self._image)
        p.drawImage(r.topLeft(), pixelated)
        p.end()
        # Blur is intentional screenshot editing — keep it under the eraser.
        self._commit_base_rect(r)
        self.modified.emit()

    def _place_step_badge(self, pos: QPoint):
        if self._image is None:
            return
        self._push_undo()
        p = QPainter(self._image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = max(13, 10 + self.pen_width)
        circle_rect = QRect(pos.x() - radius, pos.y() - radius, radius * 2, radius * 2)

        # Draw circle badge with border
        p.setPen(QPen(QColor(255, 255, 255, 220), 1.5))
        p.setBrush(self.color)
        p.drawEllipse(circle_rect)

        # Text color based on luminance
        lum = 0.299 * self.color.red() + 0.587 * self.color.green() + 0.114 * self.color.blue()
        text_color = QColor("#101318") if lum > 150 else QColor("#ffffff")
        p.setPen(text_color)
        font = p.font()
        font.setPixelSize(max(10, int(radius * 1.1)))
        font.setBold(True)
        p.setFont(font)
        p.drawText(circle_rect, Qt.AlignmentFlag.AlignCenter, str(self.step_counter))
        p.end()

        self.step_counter += 1
        self.modified.emit()
        self.update()

    # --- mouse handling -------------------------------------------------------

    def mousePressEvent(self, event):
        if self._image is None or event.button() != Qt.MouseButton.LeftButton:
            return
        if getattr(self, "_text_editor", None) is not None:
            self._commit_text()
        pos = self._to_image_point(event.position().toPoint())
        if self.tool == "eraser":
            self._push_undo()
            self._erasing = True
            self._erase_last = pos
            self._erase_dab(pos)
            self.update()
        elif self.tool in self.FREEHAND_TOOLS:
            self._stroke = [pos]
            self.update()
        elif self.tool in self.SHAPE_TOOLS:
            self._shape_start = pos
            self._shape_end = pos
            self.update()
        elif self.tool == "step":
            self._place_step_badge(pos)
        elif self.tool == "crop":
            self._crop_press(pos)
        elif self.tool == "text":
            self._place_text(pos)

    def mouseMoveEvent(self, event):
        pos = self._to_image_point(event.position().toPoint())
        if self._erasing and self._erase_last is not None:
            self._erase_line(self._erase_last, pos)
            self._erase_last = pos
            self.update()
        elif self._stroke is not None:
            self._stroke.append(pos)
            self.update()
        elif self._shape_start is not None:
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._shape_end = _snap_point(self._shape_start, pos, self.tool, shift)
            self.update()
        elif self._crop_mode is not None:
            self._crop_drag(pos)
        elif self.tool == "crop" and self._crop_rect is not None:
            self._update_crop_cursor(pos)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = self._to_image_point(event.position().toPoint())
        if self._erasing:
            if self._erase_last is not None:
                self._erase_line(self._erase_last, pos)
            self._erasing = False
            self._erase_last = None
            self.modified.emit()
            self.update()
        elif self._stroke is not None:
            self._stroke.append(pos)
            if len(self._stroke) > 1:
                self._push_undo()
                p = QPainter(self._image)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(self._pen())
                path = QPainterPath(QPointF(self._stroke[0]))
                for pt in self._stroke[1:]:
                    path.lineTo(QPointF(pt))
                p.drawPath(path)
                p.end()
                self.modified.emit()
            self._stroke = None
            self.update()
        elif self._shape_start is not None:
            start = self._shape_start
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            end_pos = _snap_point(start, pos, self.tool, shift)
            self._shape_start = None
            self._shape_end = None
            if start is not None and start != end_pos:
                if self.tool == "blur":
                    self._apply_blur(QRect(start, end_pos).normalized())
                else:
                    self._push_undo()
                    p = QPainter(self._image)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing)
                    p.setPen(self._pen())
                    self._draw_shape(p, self.tool, start, end_pos)
                    p.end()
                    self.modified.emit()
            self.update()
        elif self._crop_mode is not None:
            self._crop_release(pos)

    # --- crop tool --------------------------------------------------------------

    MIN_CROP = 4
    HANDLE_HIT = 10

    def _crop_press(self, pos: QPoint):
        if self._crop_rect is not None:
            handle = self._hit_handle(pos)
            if handle is not None:
                self._crop_mode = handle
                self._crop_orig = QRect(self._crop_rect)
                return
            if self._crop_rect.contains(pos):
                self._crop_mode = "move"
                self._crop_orig = QRect(self._crop_rect)
                self._move_offset = pos - self._crop_rect.topLeft()
                return
        # start a new rectangle
        self._crop_mode = "draw"
        self._crop_anchor = pos
        self._crop_rect = QRect(pos, pos)
        self._hide_crop_buttons()
        self.update()

    def _crop_drag(self, pos: QPoint):
        bounds = self._image.rect() if self._image else self.rect()
        if self._crop_mode == "draw":
            r = QRect(self._crop_anchor, pos).normalized()
        elif self._crop_mode == "move":
            top_left = pos - self._move_offset
            r = QRect(top_left, self._crop_orig.size())
            # keep the rect fully inside the image
            x = min(max(r.left(), 0), max(0, bounds.right() - r.width() + 1))
            y = min(max(r.top(), 0), max(0, bounds.bottom() - r.height() + 1))
            r.moveTo(x, y)
        else:  # a resize handle
            o = self._crop_orig
            left, top, right, bottom = o.left(), o.top(), o.right(), o.bottom()
            if "l" in self._crop_mode:
                left = pos.x()
            if "r" in self._crop_mode:
                right = pos.x()
            if "t" in self._crop_mode:
                top = pos.y()
            if "b" in self._crop_mode:
                bottom = pos.y()
            r = QRect(QPoint(left, top), QPoint(right, bottom)).normalized()
        self._crop_rect = r.intersected(bounds)
        self.update()

    def _crop_release(self, pos: QPoint):
        mode = self._crop_mode
        self._crop_mode = None
        if mode == "draw":
            self._crop_rect = QRect(self._crop_anchor, pos).normalized()
        if (self._crop_rect is None or self._crop_rect.width() < self.MIN_CROP
                or self._crop_rect.height() < self.MIN_CROP):
            self._clear_crop()
            return
        self._show_crop_buttons()
        self.update()

    def _handle_points(self, r: QRect) -> dict:
        cx, cy = r.center().x(), r.center().y()
        return {
            "tl": r.topLeft(), "t": QPoint(cx, r.top()), "tr": r.topRight(),
            "l": QPoint(r.left(), cy), "r": QPoint(r.right(), cy),
            "bl": r.bottomLeft(), "b": QPoint(cx, r.bottom()),
            "br": r.bottomRight(),
        }

    def _hit_handle(self, pos: QPoint) -> str | None:
        if self._crop_rect is None:
            return None
        hit_dist = max(self.HANDLE_HIT, int(self.HANDLE_HIT / self.zoom_factor))
        for name, center in self._handle_points(self._crop_rect).items():
            if abs(pos.x() - center.x()) <= hit_dist \
                    and abs(pos.y() - center.y()) <= hit_dist:
                return name
        return None

    def _update_crop_cursor(self, pos: QPoint):
        handle = self._hit_handle(pos)
        cursors = {
            "tl": Qt.CursorShape.SizeFDiagCursor,
            "br": Qt.CursorShape.SizeFDiagCursor,
            "tr": Qt.CursorShape.SizeBDiagCursor,
            "bl": Qt.CursorShape.SizeBDiagCursor,
            "t": Qt.CursorShape.SizeVerCursor,
            "b": Qt.CursorShape.SizeVerCursor,
            "l": Qt.CursorShape.SizeHorCursor,
            "r": Qt.CursorShape.SizeHorCursor,
        }
        if handle is not None:
            self.setCursor(cursors[handle])
        elif self._crop_rect.contains(pos):
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def _apply_crop(self):
        r = self._crop_rect
        if (r is None or self._image is None or r.width() < self.MIN_CROP
                or r.height() < self.MIN_CROP):
            self._clear_crop()
            return
        r = r.intersected(self._image.rect())
        self._push_undo()
        # Crop the clean background too, so the eraser can still remove
        # annotations drawn before the crop.
        base = self._base.copy(r) if self._base is not None else None
        self.set_image(self._image.copy(r), clear_history=False)
        if base is not None:
            self._base = base
        self.modified.emit()

    def _clear_crop(self):
        had = self._crop_rect is not None or self._crop_mode is not None
        self._crop_rect = None
        self._crop_mode = None
        self._crop_anchor = None
        self._crop_orig = None
        self._move_offset = None
        self._hide_crop_buttons()
        if had:
            self.update()

    def _show_crop_buttons(self):
        if self._crop_rect is None or self._image is None:
            return
        r = self._crop_rect
        img_w = self._image.width()
        img_h = self._image.height()
        y = r.bottom() + 8
        if y + 34 > img_h:
            y = r.top() - 38
        y = max(4, y)
        x = min(r.right() - 64, img_w - 68)
        x = max(4, x)
        self._crop_cancel.move(int(x * self.zoom_factor), int(y * self.zoom_factor))
        self._crop_ok.move(int((x + 34) * self.zoom_factor), int(y * self.zoom_factor))
        self._crop_cancel.show()
        self._crop_ok.show()
        self._crop_ok.raise_()
        self._crop_cancel.raise_()

    def _hide_crop_buttons(self):
        self._crop_ok.hide()
        self._crop_cancel.hide()

    def keyPressEvent(self, event):
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and self._crop_rect is not None):
            self._apply_crop()
            return
        super().keyPressEvent(event)

    def _place_text(self, pos: QPoint):
        self._commit_text()
        editor = QLineEdit(self)
        t = getattr(self, "_theme", None) or theme_tokens()
        editor.setStyleSheet(
            f"background: {t['panel']}; color: {self.color.name()}; "
            f"border: 1px dashed {t['accent']}; border-radius: 3px; padding: 2px 4px;"
        )
        font = editor.font()
        font_pixel = max(14, int((16 + self.pen_width * 2) * self.zoom_factor))
        font.setPixelSize(font_pixel)
        font.setBold(True)
        editor.setFont(font)
        editor.setMinimumWidth(120)

        screen_pos = QPoint(int(pos.x() * self.zoom_factor), int(pos.y() * self.zoom_factor))
        editor.move(screen_pos)
        editor.show()
        editor.setFocus()

        self._text_pos = pos
        self._text_editor = editor
        editor.returnPressed.connect(self._commit_text)

    def _commit_text(self):
        if getattr(self, "_text_editor", None) is None or self._image is None:
            return
        editor = self._text_editor
        text = editor.text().strip()
        pos = getattr(self, "_text_pos", None)
        self._text_editor = None
        editor.deleteLater()
        if not text or pos is None:
            self.update()
            return
        self._push_undo()
        p = QPainter(self._image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = p.font()
        font.setPixelSize(16 + self.pen_width * 2)
        font.setBold(True)
        p.setFont(font)
        p.setPen(self.color)
        metrics = p.fontMetrics()
        p.drawText(pos.x(), pos.y() + metrics.ascent(), text)
        p.end()
        self.modified.emit()
        self.update()

    def cancel_pending(self) -> bool:
        """Abort any in-progress drag, pending crop, or active text editing. True if one existed."""
        had = False
        if getattr(self, "_text_editor", None) is not None:
            self._text_editor.deleteLater()
            self._text_editor = None
            had = True
        if self._erasing:
            # Undo the in-progress erase stroke (undo was pushed on press).
            self._erasing = False
            self._erase_last = None
            if self._undo:
                self.undo()
                # undo() moves state to redo; drop the aborted stroke from redo.
                if self._redo:
                    self._redo.pop()
            had = True
        if (self._stroke is not None or self._shape_start is not None
                or self._crop_rect is not None or self._crop_mode is not None):
            self._stroke = None
            self._shape_start = None
            self._shape_end = None
            self._clear_crop()
            had = True
        if had:
            self.update()
            return True
        return False

    def has_pending_crop(self) -> bool:
        return self._crop_rect is not None or self._crop_mode is not None

    # --- context menu ---------------------------------------------------------

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        if self._image is not None:
            menu.addAction("Copy", QKeySequence("Ctrl+C"), self.copy_requested.emit)
            menu.addAction("Save…", QKeySequence("Ctrl+S"), self.save_requested.emit)
            menu.addSeparator()
        menu.addAction("Paste", QKeySequence("Ctrl+V"), self.paste_requested.emit)
        if self._image is not None:
            menu.addSeparator()
            menu.addAction("Discard", self.discard_requested.emit)
        menu.exec(event.globalPos())

