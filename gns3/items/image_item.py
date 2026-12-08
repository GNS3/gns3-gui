# -*- coding: utf-8 -*-
#
# Copyright (C) 2014 GNS3 Technologies Inc.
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
Graphical representation of an image on the QGraphicsScene.
"""

import math
import xml.etree.ElementTree as ET

from ..qt import QtSvgWidgets, QtCore, QtGui, qslot
from ..qt.qimage_svg_renderer import QImageSvgRenderer
from .drawing_item import DrawingItem

import logging
log = logging.getLogger(__name__)

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)


class ImageItem(QtSvgWidgets.QGraphicsSvgItem, DrawingItem):

    """
    Class to insert an image on the scene.
    """

    # Image dimensions accepted from the dialog and from resizing
    MIN_SIZE = 1
    MAX_SIZE = 1000000

    # Distance (in screen pixels) from an edge where resizing starts
    RESIZE_MARGIN = 7

    def __init__(self, image_path=None, pos=None, svg=None, **kws):

        self._image_path = image_path
        self._resize_edge = None
        self._resize_data = None
        self._resize_dimensions = None
        self._resize_start = None
        self._resize_pointer = None
        self._resize_keep_aspect_ratio = False
        self._resize_cancelled = False
        # Because we call the Qt C++ code we need to handle the case of pos is None otherwise we will get a conversion error
        if pos:
            super().__init__(pos=pos, **kws)
        else:
            super().__init__(**kws)

        if self._image_path:
            renderer = QImageSvgRenderer(image_path)
            self.setSharedRenderer(renderer)

        # By default center the image
        if pos is None:
            x = self.pos().x() - (self.boundingRect().width() / 2)
            y = self.pos().y() - (self.boundingRect().height() / 2)
            self.setPos(x, y)

        if svg:
            svg = self.fromSvg(svg)

        self.setAcceptHoverEvents(True)
        if 'z' in kws.keys():
            self.setZValue(kws['z'])

    def paint(self, painter, option, widget=None):
        """
        Paints the contents of an item in local coordinates.

        :param painter: QPainter instance
        :param option: QStyleOptionGraphicsItem instance
        :param widget: QWidget instance
        """

        super().paint(painter, option, widget)
        self.drawLayerInfo(painter)
        if self.isSelected() and not self.locked():
            # Resize handles keep the same on-screen size at any zoom level
            size = 6 / self._viewScale()
            rect = self.boundingRect().adjusted(size / 2, size / 2, -size / 2, -size / 2)
            painter.save()
            # colors from the current style, like the rest of the selection
            painter.setPen(QtGui.QPen(option.palette.color(QtGui.QPalette.ColorRole.Highlight), 0))
            painter.setBrush(option.palette.color(QtGui.QPalette.ColorRole.Base))
            for point in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
                painter.drawRect(QtCore.QRectF(point.x() - size / 2, point.y() - size / 2, size, size))
            painter.restore()

    def fromSvg(self, svg):
        renderer = QImageSvgRenderer(svg)
        self.setSharedRenderer(renderer)

    def toSvg(self):
        """
        Return an SVG version of the shape
        """
        return self.renderer().svg()

    def setDimensions(self, width, height):
        """
        Sets the image size, stored in the SVG so the server keeps it.

        :param width: width in scene units
        :param height: height in scene units
        """

        for value in (width, height):
            if not math.isfinite(value) or not self.MIN_SIZE <= value <= self.MAX_SIZE:
                raise ValueError("Image dimensions must be between {} and {}".format(self.MIN_SIZE, self.MAX_SIZE))
        # Qt sizes the item from the renderer's default size, which is in whole
        # pixels; a fractional size would make the item differ from the SVG
        width, height = max(self.MIN_SIZE, round(width)), max(self.MIN_SIZE, round(height))
        root = ET.fromstring(self.renderer().svg().encode("utf-8"))
        current = self.boundingRect()
        if not root.get("viewBox"):
            # The original coordinates, scaled to the new size
            root.set("viewBox", "0 0 {} {}".format(format(current.width(), ".15g"), format(current.height(), ".15g")))
        root.set("width", format(width, ".15g"))
        root.set("height", format(height, ".15g"))
        root.set("preserveAspectRatio", "none")
        # The server extracts an embedded image that is a direct child of the SVG
        # into a separate file and rebuilds the SVG with the image's own size,
        # which would lose the new size. An SVG <g> element around the image
        # keeps the SVG as it is without changing how it renders.
        for index, child in enumerate(list(root)):
            if child.tag == "{%s}image" % SVG_NS:
                root.remove(child)
                group = ET.Element("{%s}g" % SVG_NS)
                group.append(child)
                root.insert(index, group)
        self.prepareGeometryChange()
        self.fromSvg(ET.tostring(root, encoding="unicode"))
        self.update()

    def _viewScale(self):
        """
        Returns the zoom level of the view showing the image.
        """

        scene = self.scene()
        views = scene.views() if scene else []
        if not views:
            return 1
        return max(0.01, views[0].transform().m11())

    def resizeEdgeAt(self, point):
        """
        Returns which edge or corner is under a point.

        :param point: position in item coordinates
        :returns: "t", "b", "l", "r", a corner ("tl", "tr", "bl", "br") or None
        """

        # Only a selected image shows its handles and can be resized
        if self.locked() or not self.isSelected():
            return None
        rect = self.boundingRect()
        # Leave the middle of a small image free so it can still be moved
        margin = min(self.RESIZE_MARGIN / self._viewScale(), rect.width() / 4, rect.height() / 4)
        horizontal = "l" if abs(point.x() - rect.left()) <= margin else "r" if abs(point.x() - rect.right()) <= margin else ""
        vertical = "t" if abs(point.y() - rect.top()) <= margin else "b" if abs(point.y() - rect.bottom()) <= margin else ""
        return vertical + horizontal or None

    def hoverMoveEvent(self, event):
        """
        Handles all hover move events.

        :param event: QGraphicsSceneHoverEvent instance
        """

        edge = self.resizeEdgeAt(event.pos())
        if edge in ("tl", "br"):
            self.setCursor(QtCore.Qt.CursorShape.SizeFDiagCursor)
        elif edge in ("tr", "bl"):
            self.setCursor(QtCore.Qt.CursorShape.SizeBDiagCursor)
        elif edge in ("l", "r"):
            self.setCursor(QtCore.Qt.CursorShape.SizeHorCursor)
        elif edge in ("t", "b"):
            self.setCursor(QtCore.Qt.CursorShape.SizeVerCursor)
        else:
            # Show the cursor of the current view mode again
            self.unsetCursor()
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event):
        """
        Handles all hover leave events.

        :param event: QGraphicsSceneHoverEvent instance
        """

        self.unsetCursor()
        super().hoverLeaveEvent(event)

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
            self._resize_data = (self.scenePos(), self.transform(), self.sceneTransform())
            self._resize_dimensions = None
            self._resize_pointer = event.scenePos()
            self._resize_keep_aspect_ratio = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
            self._startResize()
            event.accept()
            return
        super().mousePressEvent(event)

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
            super().mouseMoveEvent(event)
            return

        keep_aspect_ratio = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
        if keep_aspect_ratio != self._resize_keep_aspect_ratio:
            # Shift changed: continue from the current size, so the image does not jump
            self._resize_keep_aspect_ratio = keep_aspect_ratio
            self._startResize()
        self._resize_pointer = event.scenePos()
        self._previewResize()
        event.accept()

    def _startResize(self):
        """
        Measures the rest of the drag from the current size, position and mouse position.
        """

        rect = self.boundingRect()
        width, height = self._resize_dimensions or (rect.width(), rect.height())
        self._resize_start = (width, height, self.scenePos(), self._resize_pointer)

    def _previewResize(self):
        """
        Shows the size for the current mouse position.
        """

        original_transform, scene_transform = self._resize_data[1:]
        start_width, start_height, start_position, start_pointer = self._resize_start
        edge = self._resize_edge
        # Measured along the image's own axes, so rotation is handled
        inverse = scene_transform.inverted()[0]
        delta = inverse.map(self._resize_pointer) - inverse.map(start_pointer)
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
        movement = scene_transform.map(shift) - scene_transform.map(QtCore.QPointF())
        rect = self.boundingRect()
        # Preview with a transform; the SVG is only rebuilt once, on release
        self.setTransform(QtGui.QTransform.fromScale(width / rect.width(), height / rect.height()) * original_transform)
        self._resize_dimensions = (width, height)
        self._setScenePosition(start_position + movement)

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
            super().mouseReleaseEvent(event)
            return

        position = self.scenePos()
        original_transform = self._resize_data[1]
        self.setTransform(original_transform)
        if self._resize_dimensions is not None:
            try:
                self.setDimensions(*self._resize_dimensions)
            except ET.ParseError as e:
                # Qt can show some SVGs that are not valid XML
                log.warning("Could not resize the image: {}".format(e))
                self._cancelResize()
                event.accept()
                return
        self._setScenePosition(position)
        resized = self._resize_dimensions is not None
        self._resize_edge = None
        self._resize_data = None
        self._resize_dimensions = None
        event.accept()
        if resized:
            self.updateDrawing()

    def _cancelResize(self):
        """
        Goes back to the size and position from before the drag.
        """

        origin, original_transform = self._resize_data[:2]
        self.setTransform(original_transform)
        self._setScenePosition(origin)
        self._resize_edge = None
        self._resize_data = None
        self._resize_dimensions = None

    def keyPressEvent(self, event):
        """
        Handles all key press events.

        :param event: QKeyEvent instance
        """

        if self._resize_edge:
            # The other drawing keys would rotate the image during the resize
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
        return super().sceneEvent(event)

    @qslot
    def updateDrawingCallback(self, result, error=False, **kwargs):

        if self._resize_edge and not error:
            # An older state from the server would move the image under the
            # mouse; the new size and position are saved on release
            return True
        # The server returns the position it was given: snapping it to the
        # grid again would move a resized image away from its other side
        allowed = self._allow_snap_to_grid
        self._allow_snap_to_grid = False
        try:
            return super().updateDrawingCallback(result, error=error, **kwargs)
        finally:
            self._allow_snap_to_grid = allowed

    def _setScenePosition(self, position):
        """
        Moves the image without snapping it to the grid.

        :param position: position in scene coordinates
        """

        parent = self.parentItem()
        allowed = self._allow_snap_to_grid
        self._allow_snap_to_grid = False
        try:
            self.setPos(parent.mapFromScene(position) if parent else position)
        finally:
            self._allow_snap_to_grid = allowed
