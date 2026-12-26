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
Container to group nodes and drawings on the scene.

A container is saved as a drawing. Its SVG shows the frame and the name, so it
can be seen in the clients that do not support containers, and has a metadata
element with the list of what is inside. The nodes and drawings inside still
have their own position on the server.
"""

import json
import math
import xml.etree.ElementTree as ET

from ..qt import QtCore, QtGui, QtWidgets, qslot
from .drawing_item import DrawingItem
from .node_item import NodeItem
from .utils import setContainer, setPosWithoutSnapping

import logging
log = logging.getLogger(__name__)

# ID of the SVG element with the content of the container
CONTAINER_METADATA_ID = "gns3-container"
CONTAINER_VERSION = 1


def readContainer(svg):
    """
    Reads the metadata of a container.

    :param svg: SVG of a drawing
    :returns: dictionary, or None if the drawing is not a container
    """

    root = ET.fromstring(svg)
    metadata = None
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == "metadata" and element.get("id") == CONTAINER_METADATA_ID:
            metadata = element
            break
    if metadata is None:
        return None

    data = json.loads(metadata.text or "")
    if not isinstance(data, dict) or data.get("version") != CONTAINER_VERSION:
        raise ValueError("unsupported container version")
    for key, value_type in (("name", str), ("drawing_id", str), ("identity", str), ("revision", int), ("style", dict), ("members", list)):
        if not isinstance(data.get(key), value_type):
            raise ValueError("invalid container {}".format(key))
    for member in data["members"]:
        if not isinstance(member, dict) or not all(isinstance(member.get(key), str) for key in ("type", "id", "key")):
            raise ValueError("invalid container member")
    data["width"] = float(root.get("width", ""))
    data["height"] = float(root.get("height", ""))
    if not all(ContainerItem.MIN_SIZE <= size <= ContainerItem.MAX_SIZE for size in (data["width"], data["height"])):
        raise ValueError("invalid container size")
    data["style"] = ContainerItem.checkStyle(data["style"])
    return data


def itemReference(item):
    """
    Returns how a container refers to an item.

    :param item: item on the scene
    :returns: (type, ID), or None if the item cannot be in a container (e.g. a label)
    """

    if isinstance(item, NodeItem):
        return "node", item.node().node_id()
    if isinstance(item, ContainerItem):
        return "container", item.drawing_id()
    if isinstance(item, DrawingItem):
        return "drawing", item.drawing_id()
    return None


def visibleRect(item):
    """
    Returns the area that must be visible when an item is in a container.

    :param item: NodeItem or DrawingItem instance
    :returns: QRectF relative to the item, with the name of a node
    """

    if isinstance(item, ContainerItem):
        return item.rect()  # without the resize handles
    rect = item.boundingRect()
    if isinstance(item, NodeItem) and item.label() and item.label().isVisible():
        rect = rect | item.mapRectFromItem(item.label(), item.label().boundingRect())
    return rect


class ContainerItem(QtWidgets.QGraphicsRectItem, DrawingItem):

    """
    Named container for nodes, drawings and other containers.

    :param name: name of the container
    :param width: width of the container
    :param height: height of the container
    :param svg: SVG of an existing container
    """

    MIN_SIZE = 1
    MAX_SIZE = 1000000
    TITLE_HEIGHT = 24

    # Size of the resize handles in screen pixels
    HANDLE_SIZE = 8

    SHAPES = ("rectangle", "ellipse", "triangle")
    DEFAULT_STYLE = {"shape": "rectangle",
                     "color": "#00ffffff",
                     "border_color": "#ff3484c6",
                     "border_width": 1,
                     "border_style": QtCore.Qt.PenStyle.SolidLine.value}

    def __init__(self, name="Container", width=120, height=80, svg=None, **kws):

        self._name = name
        self._style = dict(self.DEFAULT_STYLE)
        # Content known by the server, see CanvasContainers.restore()
        self._members = []
        self._saved_id = None
        self._revision = 0
        self._editing = False
        self._highlight = None
        super().__init__(**kws)
        # A closed container is selected and moved as a whole
        self.setFiltersChildEvents(True)
        self.setFlag(self.GraphicsItemFlag.ItemClipsChildrenToShape, True)
        self.setDimensions(width, height)
        if svg:
            self.fromSvg(svg)
        self.setToolTip(self._name)

    @classmethod
    def checkStyle(cls, style):
        """
        Checks a style and adds the missing values.

        :param style: dictionary
        :returns: dictionary
        """

        result = {key: style.get(key, value) for key, value in cls.DEFAULT_STYLE.items()}
        if result["shape"] not in cls.SHAPES:
            raise ValueError("invalid container shape")
        if not isinstance(result["border_width"], int) or not 0 <= result["border_width"] <= 100:
            raise ValueError("invalid container border width")
        if result["border_style"] not in [style.value for style in cls.QT_DASH_TO_SVG]:
            raise ValueError("invalid container border style")
        for key in ("color", "border_color"):
            if not isinstance(result[key], str) or not QtGui.QColor(result[key]).isValid():
                raise ValueError("invalid container color")
        return result

    def name(self):
        """
        Returns the name of the container.
        """

        return self._name

    def setName(self, name):
        """
        Sets the name of the container.

        :param name: new name
        """

        self._name = name
        self.setToolTip(name)
        self.update()

    def style(self):
        """
        Returns the style of the container.

        :returns: dictionary, see DEFAULT_STYLE
        """

        return dict(self._style)

    def setStyle(self, style):
        """
        Sets the style of the container.

        :param style: dictionary, see DEFAULT_STYLE
        """

        self.prepareGeometryChange()
        self._style = self.checkStyle(style)
        self.setClipping(True)
        self.update()

    def setClipping(self, enabled):
        """
        Sets either the content is hidden outside of the container. This is
        only done for the rectangles.

        :param enabled: boolean
        """

        self.setFlag(self.GraphicsItemFlag.ItemClipsChildrenToShape, enabled and self._style["shape"] == "rectangle")

    def setDimensions(self, width, height):
        """
        Resizes the container, its content is not changed.

        :param width: new width
        :param height: new height
        """

        width = max(self.MIN_SIZE, min(self.MAX_SIZE, round(width)))
        height = max(self.MIN_SIZE, min(self.MAX_SIZE, round(height)))
        self.setRect(0, 0, width, height)

    def editing(self):
        """
        Returns either the content of the container is being edited.
        """

        return self._editing

    def setEditing(self, editing, open=False):
        """
        Sets either the content of the container is being edited.

        :param editing: boolean
        :param open: let the mouse reach the content, for the containers around the one being edited
        """

        self._editing = editing
        self.setFiltersChildEvents(not editing and not open)
        self.update()

    def setHighlight(self, highlight):
        """
        Highlights the container during a drag.

        :param highlight: "enter", "leave" or None
        """

        self._highlight = highlight
        self.update()

    def members(self):
        """
        Returns the nodes, drawings and containers directly inside this one.

        :returns: list of items
        """

        return [item for item in self.childItems() if itemReference(item)]

    def descendants(self):
        """
        Returns everything inside this container and the ones it contains.

        :returns: list of items
        """

        items = []
        for item in self.members():
            items.append(item)
            if isinstance(item, ContainerItem):
                items.extend(item.descendants())
        return items

    def savedMembers(self):
        """
        Returns the content known by the server.

        :returns: list of dictionaries (type, id and key)
        """

        return self._members

    def saveMembers(self):
        """
        Uses the content on the scene as the one known by the server.
        """

        self._members = []
        for item in self.members():
            item_type, item_id = itemReference(item)
            # The key does not change when a project is imported
            key = item.node().name() if item_type == "node" else item.identity()
            self._members.append({"type": item_type, "id": item_id, "key": key})
        self._members.sort(key=lambda member: member["id"])
        self._saved_id = self.drawing_id()

    def isImported(self):
        """
        Returns either the IDs have changed since the container was saved.
        """

        return self._saved_id is not None and self._saved_id != self.drawing_id()

    def create(self):
        """
        Creates the container on the server.
        """

        self._revision += 1
        self.saveMembers()
        super().create()

    def updateDrawing(self):
        """
        Saves the container on the server.
        """

        self._revision += 1
        self.saveMembers()
        super().updateDrawing()

    @qslot
    def updateDrawingCallback(self, result, error=False, **kwargs):
        """
        Callback for update, also called when the server notifies a change.

        :param result: server response
        :param error: indicates an error (boolean)
        """

        if self.deleting():
            return
        if not error:
            if self._graphics_view.containers().delayUpdate(self, result):
                return
            if "svg" in result:
                try:
                    data = readContainer(result["svg"])
                except (ValueError, ET.ParseError) as e:
                    log.error("Could not update container {}: {}".format(self._name, e))
                    return
                if data is None or data["revision"] < self._revision:
                    # An older state, the last change is being saved
                    return
        # The content has its own position on the server, only move the frame
        positions = [(item, item.scenePos()) for item in self.members()]
        super().updateDrawingCallback(result, error=error, **kwargs)
        for item, position in positions:
            if item.scenePos() != position:
                setPosWithoutSnapping(item, position)
        if not error and "svg" in result:
            self._graphics_view.containers().restoreLater()

    def delete(self, skip_controller=False):
        """
        Deletes the container, its content stays on the scene.

        :param skip_controller: do not replicate the change on the controller
        """

        containers = self._graphics_view.containers()
        editing = containers.editing()
        if editing is not None and (editing is self or self.isAncestorOf(editing)):
            containers.leave()
        # Qt removes the children of an item with it
        for item in self.members():
            setContainer(item, self.parentItem())
        super().delete(skip_controller=skip_controller)

    def setRotation(self, rotation):
        """
        A container is never rotated: the keyboard shortcuts and the other
        clients have no effect.

        :param rotation: ignored
        """

        super().setRotation(0)

    def fitMembers(self, limit=None):
        """
        Moves what is outside of the shape inside of it. The container grows if
        there is not enough space.

        :param limit: function that returns the allowed (width, height) for a requested one
        """

        bounds = {item: item.mapRectToParent(item.boundingRect() | item.childrenBoundingRect()).adjusted(-2, -2, 2, 2)
                  for item in self.members()}
        width, height = self.rect().width(), self.rect().height()
        scale = 1
        for rect in bounds.values():
            x, y = rect.width() / width, rect.height() / height
            if self._style["shape"] == "triangle":
                needed = x + y
            elif self._style["shape"] == "ellipse":
                needed = math.hypot(x, y)
            else:
                needed = max(x, y)
            # with some space for the rounding of the size
            scale = max(scale, needed * 1.05)
        if scale > 1:
            width, height = width * scale, height * scale
            self.setDimensions(*(limit(width, height) if limit else (width, height)))

        path = self.shape()
        frame = self.rect()
        for item, rect in bounds.items():
            if path.contains(rect):
                continue
            center = frame.center()
            if self._style["shape"] == "triangle":
                # the lowest place where it fits horizontally
                center.setY((frame.height() + rect.width() * frame.height() / frame.width()) / 2)
            move = center - rect.center()
            if not path.contains(rect.translated(move)):
                continue  # larger than the maximum size
            # the shortest move in this direction
            low, high = 0.0, 1.0
            for _ in range(20):
                middle = (low + high) / 2
                if path.contains(rect.translated(move * middle)):
                    high = middle
                else:
                    low = middle
            setPosWithoutSnapping(item, item.scenePos() + move * high)

    def contentRect(self):
        """
        Returns the area needed to show everything inside the container.

        :returns: QRectF relative to the container, null if it is empty
        """

        bounds = QtCore.QRectF()
        for item in self.members():
            bounds |= item.mapRectToParent(visibleRect(item))
        return bounds

    def titleRect(self):
        """
        Returns the area of the name.
        """

        width, height = self.rect().width(), self.rect().height()
        if self._style["shape"] == "triangle":
            return QtCore.QRectF(width * 0.4, height * 0.25, width * 0.2, self.TITLE_HEIGHT)
        if self._style["shape"] == "ellipse":
            return QtCore.QRectF(width * 0.3, height * 0.05, width * 0.4, self.TITLE_HEIGHT)
        return QtCore.QRectF(8, 2, max(0, width - 16), self.TITLE_HEIGHT - 2)

    def _titleColor(self):
        """
        Returns a color for the name that can be read on the background.
        """

        color = QtGui.QColor(self._style["color"])
        if color.alpha() < 128:
            return QtGui.QColor(self._style["border_color"])
        return QtGui.QColor("black" if color.lightness() > 128 else "white")

    def _viewScale(self):
        """
        Returns the zoom level of the view.
        """

        return max(0.01, self._graphics_view.transform().m11())

    def corners(self):
        """
        Returns the position of the resize handles.

        :returns: list of QPointF
        """

        rect = self.rect()
        return [rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()]

    def boundingRect(self):
        """
        Returns the area to paint, with the border and the resize handles.
        """

        margin = max(5, self._style["border_width"] / 2)
        if self.isSelected():
            margin = max(margin, self.HANDLE_SIZE / self._viewScale())
        return self.rect().adjusted(-margin, -margin, margin, margin)

    def shape(self):
        """
        Returns the shape of the item to the scene renderer.

        :returns: QPainterPath instance
        """

        path = QtGui.QPainterPath()
        if self._style["shape"] == "ellipse":
            path.addEllipse(self.rect())
        elif self._style["shape"] == "triangle":
            path.addPolygon(self._triangle())
            path.closeSubpath()
        else:
            path.addRect(self.rect())
        return path

    def _triangle(self):
        """
        Returns the triangle that fits in the container.

        :returns: QPolygonF instance
        """

        rect = self.rect()
        return QtGui.QPolygonF([QtCore.QPointF(rect.center().x(), rect.top()), rect.bottomRight(), rect.bottomLeft()])

    def paint(self, painter, option, widget=None):
        """
        Paints the contents of an item in local coordinates.

        :param painter: QPainter instance
        :param option: QStyleOptionGraphicsItem instance
        :param widget: QWidget instance
        """

        palette = self._graphics_view.palette()
        pen = QtGui.QPen(QtGui.QColor(self._style["border_color"]), self._style["border_width"],
                         QtCore.Qt.PenStyle(self._style["border_style"]))
        if self._style["border_width"] == 0:
            pen = QtGui.QPen(QtCore.Qt.PenStyle.NoPen)  # Qt draws a thin line
        if self._highlight:
            color = palette.color(QtGui.QPalette.ColorRole.Highlight) if self._highlight == "enter" else QtGui.QColor("red")
            pen = QtGui.QPen(color, 4)
        painter.setPen(pen)
        painter.setBrush(QtGui.QColor(self._style["color"]))
        painter.drawPath(self.shape())
        painter.setPen(self._titleColor())
        painter.drawText(self.titleRect(), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop, self._name)

        if self.isSelected() or self._editing:
            pen = QtGui.QPen(palette.color(QtGui.QPalette.ColorRole.Highlight), 1, QtCore.Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect())
        if self.isSelected() and not self.locked():
            # same size at any zoom level
            size = self.HANDLE_SIZE / self._viewScale()
            pen.setStyle(QtCore.Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.setBrush(palette.color(QtGui.QPalette.ColorRole.Base))
            for corner in self.corners():
                painter.drawRect(QtCore.QRectF(corner.x() - size / 2, corner.y() - size / 2, size, size))
        self.drawLayerInfo(painter)

    def sceneEventFilter(self, watched, event):
        """
        Receives the mouse events of the content of a closed container.

        :param watched: item inside the container
        :param event: QEvent instance
        """

        handlers = {QtCore.QEvent.Type.GraphicsSceneMousePress: QtWidgets.QGraphicsItem.mousePressEvent,
                    QtCore.QEvent.Type.GraphicsSceneMouseMove: QtWidgets.QGraphicsItem.mouseMoveEvent,
                    QtCore.QEvent.Type.GraphicsSceneMouseRelease: QtWidgets.QGraphicsItem.mouseReleaseEvent}
        handler = handlers.get(event.type())
        if handler is None:
            return False
        # Qt calls the filter of the innermost container, but the outermost
        # closed one is selected and moved
        handler(self._graphics_view.containers().target(self), event)
        return True

    def itemChange(self, change, value):
        """
        Called by Qt when the state of the container changes.

        :param change: GraphicsItemChange type
        :param value: value of the change
        """

        if change == self.GraphicsItemChange.ItemPositionChange:
            # there is no scene yet when the initial position is set
            if self._allow_snap_to_grid and self.scene():
                if self.locked() or any(item.locked() for item in self.descendants()):
                    return self.pos()
                value = self._graphics_view.containers().snapToCenter(self, value)
            # Positions are saved in whole pixels: a fraction here would move
            # the content by up to one pixel each time it is saved
            value = QtCore.QPointF(value.toPoint())
        elif change in (self.GraphicsItemChange.ItemPositionHasChanged, self.GraphicsItemChange.ItemZValueHasChanged):
            for item in self.descendants():
                if isinstance(item, NodeItem):
                    for link in item.links():
                        link.adjust()
        elif change == self.GraphicsItemChange.ItemSelectedChange:
            # The handles are outside of the frame
            self.prepareGeometryChange()
        # A container is saved once it has been moved, not when it is deselected
        return QtWidgets.QGraphicsItem.itemChange(self, change, value)

    def toSvg(self):
        """
        Returns an SVG version of the container.
        """

        width, height = self.rect().width(), self.rect().height()
        svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "width": str(int(width)), "height": str(int(height))})
        metadata = ET.SubElement(svg, "metadata", {"id": CONTAINER_METADATA_ID})
        metadata.text = json.dumps({"version": CONTAINER_VERSION,
                                    "revision": self._revision,
                                    "drawing_id": self.drawing_id(),
                                    "identity": self.identity(),
                                    "name": self._name,
                                    "style": self._style,
                                    "members": self._members}, ensure_ascii=False)

        # For the clients without containers
        if self._style["shape"] == "ellipse":
            shape = ET.SubElement(svg, "ellipse", {"cx": str(width / 2), "cy": str(height / 2), "rx": str(width / 2), "ry": str(height / 2)})
        elif self._style["shape"] == "triangle":
            shape = ET.SubElement(svg, "polygon", {"points": " ".join("{},{}".format(point.x(), point.y()) for point in self._triangle())})
        else:
            shape = ET.SubElement(svg, "rect", {"width": str(int(width)), "height": str(int(height))})
        color = QtGui.QColor(self._style["color"])
        shape.set("fill", color.name())
        shape.set("fill-opacity", str(round(color.alphaF(), 3)))
        dasharray = self.QT_DASH_TO_SVG[QtCore.Qt.PenStyle(self._style["border_style"])]
        if dasharray and self._style["border_width"]:
            border_color = QtGui.QColor(self._style["border_color"])
            shape.set("stroke", border_color.name())
            shape.set("stroke-opacity", str(round(border_color.alphaF(), 3)))
            shape.set("stroke-width", str(self._style["border_width"]))
            shape.set("stroke-dasharray", dasharray)
        title = self.titleRect()
        text = ET.SubElement(svg, "text", {"x": str(title.x()), "y": str(title.y() + 14), "font-size": "12", "fill": self._titleColor().name()})
        text.text = self._name
        return ET.tostring(svg, encoding="unicode")

    def fromSvg(self, svg):
        """
        Imports the container from its SVG.

        :param svg: SVG of the container
        """

        data = readContainer(svg)
        self._revision = data["revision"]
        self._saved_id = data["drawing_id"]
        self._members = data["members"]
        self.setIdentity(data["identity"])
        self.setName(data["name"])
        self.setStyle(data["style"])
        self.setDimensions(data["width"], data["height"])
