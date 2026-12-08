# -*- coding: utf-8 -*-
#
# Copyright (C) 2026 GNS3 Technologies Inc.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""
Base class for the drawings that can be resized from their edges and corners.
"""

import math

from ..qt import QtCore, QtGui, QtWidgets, qslot
from .drawing_item import DrawingItem


class ResizableItem(DrawingItem):

    """
    Resizes a selected drawing with the mouse, SHIFT keeps the aspect ratio
    and CTRL rotates the drawing from its corners instead.
    """

    # Dimensions accepted when resizing
    MIN_SIZE = 1
    MAX_SIZE = 1000000

    # Distance (in screen pixels) from an edge where resizing starts
    RESIZE_MARGIN = 7

    # Class attributes because Qt can call the methods below before __init__ is done
    _resize_edge = None
    _resize_data = None
    _resize_dimensions = None
    _resize_start = None
    _resize_pointer = None
    _resize_keep_aspect_ratio = False
    _resize_rotate = False
    _resize_deselect = False
    _rotate_cursor = None
    _resize_cancelled = False

    def _resizeRect(self):
        """
        Returns the rectangle to resize, in item coordinates.
        """

        raise NotImplementedError()

    def _previewDimensions(self, width, height):
        """
        Shows a new size during the resize.

        :param width: width in scene units
        :param height: height in scene units
        """

        raise NotImplementedError()

    def _applyPreview(self, width, height):
        """
        Sets the size once the resize is done.

        :param width: width in scene units
        :param height: height in scene units
        :returns: False if the drawing cannot be resized
        """

        raise NotImplementedError()

    def _cancelPreview(self):
        """
        Goes back to the size from before the resize.
        """

        raise NotImplementedError()

    def _paintResizeHandles(self, painter, option):
        """
        Paints the handles of a selected drawing.

        :param painter: QPainter instance
        :param option: QStyleOptionGraphicsItem instance
        """

        if self.isSelected() and not self.locked():
            # Resize handles keep the same on-screen size at any zoom level
            size = 6 / self._viewScale()
            rect = self._resizeRect().adjusted(size / 2, size / 2, -size / 2, -size / 2)
            painter.save()
            # colors from the current style, like the rest of the selection
            painter.setPen(QtGui.QPen(option.palette.color(QtGui.QPalette.ColorRole.Highlight), 0))
            painter.setBrush(option.palette.color(QtGui.QPalette.ColorRole.Base))
            for point in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
                painter.drawRect(QtCore.QRectF(point.x() - size / 2, point.y() - size / 2, size, size))
            painter.restore()

    def _resizeMargin(self):
        """
        Returns the distance from an edge where resizing starts, in item coordinates.
        """

        rect = self._resizeRect()
        # Leave the middle of a small drawing free so it can still be moved
        return min(self.RESIZE_MARGIN / self._viewScale(), rect.width() / 4, rect.height() / 4)

    def resizeEdgeAt(self, point):
        """
        Returns which edge or corner is under a point.

        :param point: position in item coordinates
        :returns: "t", "b", "l", "r", a corner ("tl", "tr", "bl", "br") or None
        """

        # Only a selected drawing shows its handles and can be resized
        if self.locked() or not self.isSelected():
            return None
        rect = self._resizeRect()
        margin = self._resizeMargin()
        horizontal = "l" if abs(point.x() - rect.left()) <= margin else "r" if abs(point.x() - rect.right()) <= margin else ""
        vertical = "t" if abs(point.y() - rect.top()) <= margin else "b" if abs(point.y() - rect.bottom()) <= margin else ""
        return vertical + horizontal or None

    def isRotating(self, edge, modifiers):
        """
        Returns either a drag rotates the drawing instead of resizing it.

        :param edge: edge or corner that is dragged
        :param modifiers: keyboard modifiers
        """

        return edge is not None and len(edge) == 2 and bool(modifiers & QtCore.Qt.KeyboardModifier.ControlModifier)

    @classmethod
    def _rotateCursor(cls):
        """
        Returns the cursor to rotate a drawing, Qt does not have one.
        """

        if ResizableItem._rotate_cursor is None:
            pixmap = QtGui.QPixmap(24, 24)
            pixmap.fill(QtCore.Qt.GlobalColor.transparent)
            painter = QtGui.QPainter(pixmap)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            arc = QtGui.QPainterPath()
            arc.arcMoveTo(5, 5, 14, 14, 60)
            arc.arcTo(5, 5, 14, 14, 60, 285)
            head = QtGui.QPolygonF([QtCore.QPointF(14, 1.5), QtCore.QPointF(20.5, 6.5), QtCore.QPointF(12.5, 9.5)])
            # a white outline to be visible on any background
            for color, width in ((QtCore.Qt.GlobalColor.white, 5), (QtCore.Qt.GlobalColor.black, 2)):
                painter.setPen(QtGui.QPen(color, width))
                painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                painter.drawPath(arc)
                painter.setPen(QtGui.QPen(color, width - 2) if width > 2 else QtGui.QPen(QtCore.Qt.PenStyle.NoPen))
                painter.setBrush(QtGui.QBrush(color))
                painter.drawPolygon(head)
            painter.end()
            ResizableItem._rotate_cursor = QtGui.QCursor(pixmap, 12, 12)
        return ResizableItem._rotate_cursor

    def updateResizeCursor(self, point, modifiers):
        """
        Shows what a drag from a point does.

        :param point: position in item coordinates
        :param modifiers: keyboard modifiers
        """

        edge = self._resize_edge or self.resizeEdgeAt(point)
        if edge is None:
            # Show the cursor of the current view mode again
            self.unsetCursor()
            return
        if self.isRotating(edge, modifiers):
            cursor = self._rotateCursor()
        else:
            # The direction on the screen depends on the rotation
            angle = {"r": 0, "l": 0, "br": 45, "tl": 45, "b": 90, "t": 90, "bl": 135, "tr": 135}[edge] + self.rotation()
            cursor = QtGui.QCursor((QtCore.Qt.CursorShape.SizeHorCursor, QtCore.Qt.CursorShape.SizeFDiagCursor,
                                    QtCore.Qt.CursorShape.SizeVerCursor, QtCore.Qt.CursorShape.SizeBDiagCursor)[round(angle / 45) % 4])
        self.setCursor(cursor)
        if self._resize_edge and self.scene():
            # Qt ignores the cursor of an item that is not under the mouse
            for view in self.scene().views():
                view.viewport().setCursor(cursor)

    def hoverMoveEvent(self, event):
        """
        Handles all hover move events.

        :param event: QGraphicsSceneHoverEvent instance
        """

        self.updateResizeCursor(event.pos(), event.modifiers())
        QtWidgets.QGraphicsItem.hoverMoveEvent(self, event)

    def hoverLeaveEvent(self, event):
        """
        Handles all hover leave events.

        :param event: QGraphicsSceneHoverEvent instance
        """

        self.unsetCursor()
        QtWidgets.QGraphicsItem.hoverLeaveEvent(self, event)

    def mousePressEvent(self, event):
        """
        Handles all mouse press events.

        :param event: QGraphicsSceneMouseEvent instance
        """

        if self._resize_edge or self._resize_cancelled:
            # Another button during a resize
            event.accept()
            return

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._resize_edge = self.resizeEdgeAt(event.pos())
        if self._resize_edge:
            self._resize_data = (self.scenePos(), self.rotation())
            self._resize_dimensions = None
            self._resize_pointer = event.scenePos()
            self._resize_keep_aspect_ratio = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
            self._resize_rotate = self.isRotating(self._resize_edge, event.modifiers())
            # A CTRL click without moving the mouse deselects, like everywhere else on the drawing
            self._resize_deselect = self._resize_rotate
            self._startResize()
            self.updateResizeCursor(event.pos(), event.modifiers())
            event.accept()
            return
        QtWidgets.QGraphicsItem.mousePressEvent(self, event)

    def mouseMoveEvent(self, event):
        """
        Handles all mouse move events.

        :param event: QGraphicsSceneMouseEvent instance
        """

        if self._resize_cancelled:
            # Escape cancelled the resize: ignore the rest of this drag
            event.accept()
            return
        if not self._resize_edge:
            QtWidgets.QGraphicsItem.mouseMoveEvent(self, event)
            return

        keep_aspect_ratio = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
        rotate = self.isRotating(self._resize_edge, event.modifiers())
        if (keep_aspect_ratio, rotate) != (self._resize_keep_aspect_ratio, self._resize_rotate):
            # A key changed: continue from the current state, so the drawing does not jump
            self._resize_keep_aspect_ratio = keep_aspect_ratio
            self._resize_rotate = rotate
            self._startResize()
            self.updateResizeCursor(event.pos(), event.modifiers())
        self._resize_pointer = event.scenePos()
        if rotate:
            self._previewRotation()
        else:
            self._previewResize()
        event.accept()

    def _startResize(self):
        """
        Measures the rest of the drag from the current size, position, rotation and mouse position.
        """

        rect = self._resizeRect()
        width, height = self._resize_dimensions or (rect.width(), rect.height())
        self._resize_start = (width, height, self.scenePos(), self.rotation(), self._resize_pointer)

    def _previewRotation(self):
        """
        Rotates the drawing around its center for the current mouse position.
        """

        width, height, start_position, start_rotation, start_pointer = self._resize_start
        middle = QtCore.QPointF(width / 2, height / 2)
        center = start_position + QtGui.QTransform().rotate(start_rotation).map(middle)
        start, pointer = start_pointer - center, self._resize_pointer - center
        if start.isNull() or pointer.isNull():
            return
        angle = math.degrees(math.atan2(pointer.y(), pointer.x()) - math.atan2(start.y(), start.x()))
        # Whole degrees, like the rotation saved by the server
        rotation = round(start_rotation + angle) % 360
        if rotation == start_rotation % 360:
            rotation = start_rotation
        self.setRotation(rotation)
        self._setScenePosition(center - QtGui.QTransform().rotate(rotation).map(middle))
        if self._resize_dimensions is not None:
            # The preview of the size can depend on the rotation
            self._previewDimensions(*self._resize_dimensions)

    def _previewResize(self):
        """
        Shows the size for the current mouse position.
        """

        start_width, start_height, start_position, rotation, start_pointer = self._resize_start
        rotation_transform = QtGui.QTransform().rotate(rotation)
        edge = self._resize_edge
        # Measured along the drawing's own axes, so rotation is handled
        delta = rotation_transform.inverted()[0].map(self._resize_pointer - start_pointer)
        width = start_width + (-delta.x() if "l" in edge else delta.x() if "r" in edge else 0)
        height = start_height + (-delta.y() if "t" in edge else delta.y() if "b" in edge else 0)
        width = max(self.MIN_SIZE, min(self.MAX_SIZE, width))
        height = max(self.MIN_SIZE, min(self.MAX_SIZE, height))
        if self._resize_keep_aspect_ratio:
            if len(edge) == 2:
                # Project the pointer onto the diagonal, so the size does not
                # jump when the dominant axis changes
                scale = (start_width * width + start_height * height) / (start_width ** 2 + start_height ** 2)
            elif edge in ("t", "b"):
                scale = height / start_height
            else:
                scale = width / start_width
            smallest = max(self.MIN_SIZE / start_width, self.MIN_SIZE / start_height)
            largest = min(self.MAX_SIZE / start_width, self.MAX_SIZE / start_height)
            scale = max(smallest, min(largest, scale))
            width, height = start_width * scale, start_height * scale
        # Whole pixels, like the final item, so the opposite side does not drift
        width = max(self.MIN_SIZE, min(self.MAX_SIZE, round(width)))
        height = max(self.MIN_SIZE, min(self.MAX_SIZE, round(height)))

        # Keep the opposite edge or corner where it is
        shift = QtCore.QPointF(start_width - width if "l" in edge else 0,
                               start_height - height if "t" in edge else 0)
        self._previewDimensions(width, height)
        self._resize_dimensions = (width, height)
        self._setScenePosition(start_position + rotation_transform.map(shift))

    def mouseReleaseEvent(self, event):
        """
        Handles all mouse release events.

        :param event: QGraphicsSceneMouseEvent instance
        """

        if (self._resize_edge or self._resize_cancelled) and event.button() != QtCore.Qt.MouseButton.LeftButton:
            # Only the left button ends the resize
            event.accept()
            return

        if self._resize_cancelled:
            self._resize_cancelled = False
            event.accept()
            return
        if not self._resize_edge:
            QtWidgets.QGraphicsItem.mouseReleaseEvent(self, event)
            return

        position = self.scenePos()
        resized = self._resize_dimensions is not None
        if resized and not self._applyPreview(*self._resize_dimensions):
            self._cancelResize()
            event.accept()
            return
        self._setScenePosition(position)
        changed = resized or self.rotation() != self._resize_data[1]
        self._resize_edge = None
        self._resize_data = None
        self._resize_dimensions = None
        event.accept()
        self.updateResizeCursor(event.pos(), event.modifiers())
        if changed:
            self.updateDrawing()
        elif self._resize_deselect and event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
            self.setSelected(False)

    def _cancelResize(self):
        """
        Goes back to the size, position and rotation from before the drag.
        """

        self._cancelPreview()
        self.setRotation(self._resize_data[1])
        self._setScenePosition(self._resize_data[0])
        self._resize_edge = None
        self._resize_data = None
        self._resize_dimensions = None

    def keyPressEvent(self, event):
        """
        Handles all key press events.

        :param event: QKeyEvent instance
        """

        if self._resize_edge:
            # The other drawing keys would rotate the drawing during the resize
            if event.key() == QtCore.Qt.Key.Key_Escape:
                self._cancelResize()
                self._resize_cancelled = True
            event.accept()
            return
        # Qt finds the Qt method first; the drawing keys are in DrawingItem
        DrawingItem.keyPressEvent(self, event)

    def itemChange(self, change, value):

        if change == self.GraphicsItemChange.ItemSelectedHasChanged and not value:
            # The handles are gone, so is the resize cursor
            self.unsetCursor()
        # Qt finds the Qt method first; snapping and saving are in DrawingItem
        return DrawingItem.itemChange(self, change, value)

    def sceneEvent(self, event):

        if event.type() == QtCore.QEvent.Type.UngrabMouse:
            if self._resize_edge:
                # The mouse was taken away (e.g. by a dialog) before the release
                self._cancelResize()
            self._resize_cancelled = False
        return QtWidgets.QGraphicsItem.sceneEvent(self, event)

    @qslot
    def updateDrawingCallback(self, result, error=False, **kwargs):

        if self._resize_edge and not error:
            # An older state from the server would move the drawing under the
            # mouse; the new size and position are saved on release
            return True
        return super().updateDrawingCallback(result, error=error, **kwargs)

    def _setScenePosition(self, position):
        """
        Moves the drawing without snapping it to the grid.

        :param position: position in scene coordinates
        """

        parent = self.parentItem()
        self.setPosWithoutSnapping(parent.mapFromScene(position) if parent else position)
