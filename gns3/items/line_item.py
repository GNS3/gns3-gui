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
Graphical representation of a line on the QGraphicsScene.
"""

import xml.etree.ElementTree as ET

from ..qt import QtCore, QtGui, QtWidgets, qslot
from .drawing_item import DrawingItem


class LineItem(QtWidgets.QGraphicsLineItem, DrawingItem):

    """
    Class to draw a line on the scene.
    """

    # Distance from the line where it can be clicked
    CLICK_MARGIN = 4

    # Distance (in screen pixels) from an end where resizing starts
    RESIZE_MARGIN = 7

    def __init__(self, dst=None, svg=None, **kws):

        self._resize_end = None
        self._resize_line = None
        super().__init__(svg=svg, **kws)
        self.setAcceptHoverEvents(True)

        if svg is None:
            if dst is not None:
                self.setLine(0,
                             0,
                             dst.x(),
                             dst.y())
                pen = QtGui.QPen(QtCore.Qt.GlobalColor.black, 2, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin)
                self.setPen(pen)
        else:
            self.fromSvg(svg)
        if self._id is None:
            self.create()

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
            painter.save()
            # colors from the current style, like the rest of the selection
            painter.setPen(QtGui.QPen(option.palette.color(QtGui.QPalette.ColorRole.Highlight), 0))
            painter.setBrush(option.palette.color(QtGui.QPalette.ColorRole.Base))
            for point in (self.line().p1(), self.line().p2()):
                painter.drawRect(QtCore.QRectF(point.x() - size / 2, point.y() - size / 2, size, size))
            painter.restore()

    def toSvg(self):
        """
        Return an SVG version of the shape
        """
        svg = ET.Element("svg")
        width = abs(self.line().x1() - self.line().x2())
        height = abs(self.line().y1() - self.line().y2())
        svg.set("width", str(int(width)))
        svg.set("height", str(int(height)))

        line = ET.SubElement(svg, "line")
        line.set("x1", str(int(self.line().x1())))
        line.set("x2", str(int(self.line().x2())))
        line.set("y1", str(int(self.line().y1())))
        line.set("y2", str(int(self.line().y2())))
        line = self._styleSvg(line)

        return ET.tostring(svg, encoding="utf-8").decode("utf-8")

    def fromSvg(self, svg):
        """
        Import element informations from an SVG
        """
        svg = ET.fromstring(svg)
        width = float(svg.get("width", 0))
        height = float(svg.get("height", 0))

        # Backup the pos and restore it
        pos = self.pos()
        y1 = self.line().y1()
        self.setLine(0, 0, width, height)

        pen = QtGui.QPen()

        if len(svg):
            pen = self._penFromSVGElement(svg[0])
            self.setLine(
                float(svg[0].get("x1")),
                float(svg[0].get("y1")),
                float(svg[0].get("x2")),
                float(svg[0].get("y2"))
            )
        self.setPos(pos)
        self.setPen(pen)
        self.update()

    def boundingRect(self):
        """
        Bounding rectangle of the line, with room for the clickable area and the resize handles.
        """

        margin = self.CLICK_MARGIN
        if self.isSelected():
            margin = max(margin, self.RESIZE_MARGIN / self._viewScale())
        return super().boundingRect().adjusted(-margin, -margin, margin, margin)

    def shape(self):
        """
        Clickable area: a thin line would be hard to select, and the handles
        can also be reached from just outside the line.
        """

        path = QtGui.QPainterPath(self.line().p1())
        path.lineTo(self.line().p2())
        stroker = QtGui.QPainterPathStroker()
        stroker.setWidth(max(self.CLICK_MARGIN * 2, self.pen().width()))
        stroker.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        shape = stroker.createStroke(path)
        if self.isSelected() and not self.locked():
            shape.setFillRule(QtCore.Qt.FillRule.WindingFill)
            margin = self.RESIZE_MARGIN / self._viewScale()
            for point in (self.line().p1(), self.line().p2()):
                shape.addRect(point.x() - margin, point.y() - margin, margin * 2, margin * 2)
        return shape

    def resizeEdgeAt(self, point):
        """
        Returns which end of the line is under a point.

        :param point: position in item coordinates
        :returns: "p1", "p2" or None
        """

        # Only a selected line shows its handles and can be resized
        if self.locked() or not self.isSelected():
            return None
        # Leave the middle of a short line free so it can still be moved
        margin = min(self.RESIZE_MARGIN / self._viewScale(), self.line().length() / 3)
        for end, position in (("p1", self.line().p1()), ("p2", self.line().p2())):
            if abs(point.x() - position.x()) <= margin and abs(point.y() - position.y()) <= margin:
                return end
        return None

    def hoverMoveEvent(self, event):
        """
        Handles all hover move events.

        :param event: QGraphicsSceneHoverEvent instance
        """

        if self.resizeEdgeAt(event.pos()):
            self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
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

    def mousePressEvent(self, event):
        """
        Handles all mouse press events.

        :param event: QGraphicsSceneMouseEvent instance
        """

        if self._resize_end:
            # Another button during a resize
            event.accept()
            return

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._resize_end = self.resizeEdgeAt(event.pos())
            self._resize_line = self.line()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        """
        Handles all mouse move events.

        :param event: QGraphicsSceneMouseEvent instance
        """

        if not self._resize_end:
            super().mouseMoveEvent(event)
            return

        # Whole pixels, like the coordinates saved in the SVG
        point = QtCore.QPointF(event.pos().toPoint())
        line = self.line()
        if self._resize_end == "p1" and point != line.p2():
            line.setP1(point)
        elif self._resize_end == "p2" and point != line.p1():
            line.setP2(point)
        self.setLine(line)

    def mouseReleaseEvent(self, event):
        """
        Handles all mouse release events.

        :param event: QGraphicsSceneMouseEvent instance
        """

        if self._resize_end and event.button() != QtCore.Qt.MouseButton.LeftButton:
            # Only the left button ends the resize
            event.accept()
            return

        resized = self._resize_end and self.line() != self._resize_line
        self._resize_end = None
        super().mouseReleaseEvent(event)
        if resized:
            self.updateDrawing()

    def keyPressEvent(self, event):
        """
        Handles all key press events.

        :param event: QKeyEvent instance
        """

        if self._resize_end:
            # The other drawing keys would rotate the line during the resize
            if event.key() == QtCore.Qt.Key.Key_Escape:
                self.setLine(self._resize_line)
                # ignore the rest of this drag
                self.ungrabMouse()
            event.accept()
            return
        # Qt finds the Qt method first; the drawing keys are in DrawingItem
        DrawingItem.keyPressEvent(self, event)

    @qslot
    def updateDrawingCallback(self, result, error=False, **kwargs):

        if self._resize_end and not error:
            # An older state from the server would undo the resize, the new
            # one is saved on release
            return True
        return super().updateDrawingCallback(result, error=error, **kwargs)

    def sceneEvent(self, event):

        if event.type() == QtCore.QEvent.Type.UngrabMouse:
            # The mouse was taken away (e.g. by a dialog) before the release
            self._resize_end = None
        return super().sceneEvent(event)

    def itemChange(self, change, value):

        if change == self.GraphicsItemChange.ItemSelectedChange:
            # The handles are outside of the line
            self.prepareGeometryChange()
        # Qt finds the Qt method first; snapping and saving are in DrawingItem
        return DrawingItem.itemChange(self, change, value)
