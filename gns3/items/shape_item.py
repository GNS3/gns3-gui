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
Base class for shape items (Rectangle, ellipse etc.).
"""

import xml.etree.ElementTree as ET
from ..qt import QtCore, QtGui, QtWidgets, qslot
from .drawing_item import DrawingItem
from .utils import colorFromSvg

import logging
log = logging.getLogger(__name__)


class ShapeItem(DrawingItem):

    """
    Base class to draw shapes on the scene.
    """

    def __init__(self, width=200, height=200, svg=None, **kws):

        super().__init__(svg=svg, **kws)
        self.setAcceptHoverEvents(True)
        self._border = 5
        self._edge = None
        self._resize_data = None

        if svg is None:
            self.setRect(0, 0, width, height)
            pen = QtGui.QPen(QtCore.Qt.GlobalColor.black, 2, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin)
            self.setPen(pen)
            brush = QtGui.QBrush(QtGui.QColor(255, 255, 255, 255))  # default color is white and not transparent
            self.setBrush(brush)
        else:
            self.fromSvg(svg)
        if self._id is None:
            self.create()

    def _edgeAt(self, point):
        """
        Returns which edge is under a point.

        :param point: position in item coordinates
        :returns: "right", "left", "top", "bottom" or None
        """

        # locked objects cannot be resized
        if self.locked():
            return None
        # Leave the middle of a small shape free so it can still be moved
        border = min(self._border, self.rect().width() / 4, self.rect().height() / 4)
        if point.x() > (self.rect().right() - border):
            return "right"
        elif point.x() < (self.rect().left() + border):
            return "left"
        elif point.y() < (self.rect().top() + border):
            return "top"
        elif point.y() > (self.rect().bottom() - border):
            return "bottom"
        return None

    def mousePressEvent(self, event):
        """
        Handles all mouse press events.

        :param event: QGraphicsSceneMouseEvent instance
        """

        if self._edge:
            # Another button during a resize
            event.accept()
            return

        self.update()
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._edge = self._edgeAt(event.pos())
        if self._edge:
            self._resize_data = (self.rect(), event.pos(), self.sceneTransform())
        QtWidgets.QGraphicsItem.mousePressEvent(self, event)

    def mouseReleaseEvent(self, event):
        """
        Handles all mouse release events.

        :param: QGraphicsSceneMouseEvent instance
        """

        if self._edge and event.button() != QtCore.Qt.MouseButton.LeftButton:
            # Only the left button ends the resize
            event.accept()
            return

        self.update()
        self._edge = None
        QtWidgets.QGraphicsItem.mouseReleaseEvent(self, event)

    def mouseMoveEvent(self, event):
        """
        Handles all mouse move events.

        :param event: QGraphicsSceneMouseEvent instance
        """

        self.update()
        if not self._edge:
            QtWidgets.QGraphicsItem.mouseMoveEvent(self, event)
            return

        # Measured along the shape's own axes, so rotation is handled
        original_rect, start, scene_transform = self._resize_data
        delta = scene_transform.inverted()[0].map(event.scenePos()) - start
        rect = QtCore.QRectF(original_rect)
        # Whole pixels, like the size saved in the SVG
        if self._edge == "right":
            rect.setRight(round(rect.right() + delta.x()))
        elif self._edge == "left":
            rect.setLeft(round(rect.left() + delta.x()))
        elif self._edge == "top":
            rect.setTop(round(rect.top() + delta.y()))
        elif self._edge == "bottom":
            rect.setBottom(round(rect.bottom() + delta.y()))
        # The edge can be dragged past the opposite one
        rect = rect.normalized()
        self.setRect(0, 0, max(1, rect.width()), max(1, rect.height()))
        self._setPosWithoutSnapping(scene_transform.map(rect.topLeft()))

    def keyPressEvent(self, event):
        """
        Handles all key press events.

        :param event: QKeyEvent instance
        """

        if self._edge:
            # The other drawing keys would rotate the shape during the resize
            if event.key() == QtCore.Qt.Key.Key_Escape:
                original_rect, _, scene_transform = self._resize_data
                self.setRect(original_rect)
                self._setPosWithoutSnapping(scene_transform.map(QtCore.QPointF()))
                # ignore the rest of this drag
                self.ungrabMouse()
            event.accept()
            return
        # Qt finds the Qt method first; the drawing keys are in DrawingItem
        DrawingItem.keyPressEvent(self, event)

    @qslot
    def updateDrawingCallback(self, result, error=False, **kwargs):

        if self._edge and not error:
            # An older state from the server would undo the resize, the new
            # one is saved when the drawing is deselected
            return True
        return super().updateDrawingCallback(result, error=error, **kwargs)

    def sceneEvent(self, event):

        if event.type() == QtCore.QEvent.Type.UngrabMouse:
            # The mouse was taken away (e.g. by a dialog) before the release
            self._edge = None
        return QtWidgets.QGraphicsItem.sceneEvent(self, event)

    def hoverMoveEvent(self, event):
        """
        Handles all hover move events.

        :param event: QGraphicsSceneHoverEvent instance
        """

        edge = self._edgeAt(event.pos())
        if edge in ("left", "right"):
            self.setCursor(QtCore.Qt.CursorShape.SizeHorCursor)
        elif edge in ("top", "bottom"):
            self.setCursor(QtCore.Qt.CursorShape.SizeVerCursor)
        elif not self.locked():
            self.setCursor(QtCore.Qt.CursorShape.SizeAllCursor)
        else:
            # locked objects don't need cursors
            self.unsetCursor()

    def hoverLeaveEvent(self, event):
        """
        Handles all hover leave events.

        :param event: QGraphicsSceneHoverEvent instance
        """

        # Show the cursor of the current view mode again
        self.unsetCursor()

    def setWidthAndHeight(self, width, height):
        self.setRect(0, 0, width, height)

    def fromSvg(self, svg):
        """
        Import element information from SVG
        """
        svg = ET.fromstring(svg)
        width = float(svg.get("width", self.rect().width()))
        height = float(svg.get("height", self.rect().height()))
        self.setRect(0, 0, width, height)

        pen = QtGui.QPen()
        brush = QtGui.QBrush(QtCore.Qt.BrushStyle.SolidPattern)

        if len(svg):
            pen = self._penFromSVGElement(svg[0])
            if svg[0].get("fill"):
                new_color = colorFromSvg(svg[0].get("fill"))
                color = brush.color()
                color.setBlue(new_color.blue())
                color.setRed(new_color.red())
                color.setGreen(new_color.green())
                brush.setColor(color)
            if svg[0].get("fill-opacity"):
                color = brush.color()
                color.setAlphaF(float(svg[0].get("fill-opacity")))
                brush.setColor(color)

        self.setPen(pen)
        self.setBrush(brush)
        self.update()
