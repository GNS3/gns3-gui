#!/usr/bin/env python
#
# Copyright (C) 2016 GNS3 Technologies Inc.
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

import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from ..qt import QtGui, QtWidgets, sip

# ID of the SVG element with the identity of a drawing
DRAWING_METADATA_ID = "gns3-drawing"


def colorFromSvg(value):
    """
    Transform a color coming from a SVG file to a Qcolor
    """
    value = value.strip('#')
    if value == "":
        value = "000000"
    if len(value) == 6:  # If alpha channel is missing
        value = "ff" + value
    value = int(value, base=16)
    return QtGui.QColor.fromRgba(value)


def sceneZValue(item):
    """
    Returns the layer of a node or drawing. Qt uses the layer relative to the
    container of the item.

    :param item: NodeItem or DrawingItem instance
    """

    value = item.zValue()
    parent = item.parentItem()
    while parent:
        value += parent.zValue()
        parent = parent.parentItem()
    return value


def setPosWithoutSnapping(item, position, saved=False):
    """
    Moves a node or drawing without snapping it to the grid.

    :param item: NodeItem or DrawingItem instance
    :param position: position on the scene
    :param saved: True if this is the position saved by the server
    """

    parent = item.parentItem()
    if parent:
        position = parent.mapFromScene(position)
    allowed = item._allow_snap_to_grid
    item._allow_snap_to_grid = False
    try:
        if saved:
            # NodeItem records it as the saved position
            item.setPos(position)
        else:
            QtWidgets.QGraphicsItem.setPos(item, position)
    finally:
        item._allow_snap_to_grid = allowed


def setContainer(item, container):
    """
    Moves a node or drawing in or out of a container. It stays at the same
    place and on the same layer on the scene.

    :param item: NodeItem or DrawingItem instance
    :param container: ContainerItem instance or None
    """

    scene = item.scene()
    position = item.scenePos()
    z = sceneZValue(item)
    # what was drawn outside of the new container is not always erased by Qt
    bounds = item.mapRectToScene(item.boundingRect() | item.childrenBoundingRect())
    item.setParentItem(container)
    if container is None and scene is not None:
        # setParentItem(None) gives the item back to Python, which deletes it
        # with the last reference, even if it is still on the scene
        sip.transferto(item, scene)
    setPosWithoutSnapping(item, position)
    item.setZValue(z - (sceneZValue(container) if container else 0))
    if scene is not None:
        scene.update(bounds)


def drawingIdentity(svg):
    """
    Returns the identity saved by addDrawingIdentity().

    :param svg: SVG of a drawing
    :returns: identity or None
    """

    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return None  # Qt can show some images that are not valid XML
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == "metadata" and element.get("id") == DRAWING_METADATA_ID:
            return element.text
    return None


def addDrawingIdentity(svg, identity):
    """
    Saves the identity of a drawing in its SVG, to find the content of a
    container after the import of a project, which changes all the IDs.

    :param svg: SVG of the drawing
    :param identity: identity of the drawing
    :returns: SVG
    """

    metadata = '<metadata id="{}">'.format(DRAWING_METADATA_ID)
    # replace the previous one
    svg = re.sub(re.escape(metadata) + ".*?</metadata>", "", svg, flags=re.DOTALL)
    end = svg.rfind("</svg>")
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return svg
    if end < 0:
        return svg
    content = svg[:end]
    if any(child.tag.rsplit("}", 1)[-1] == "image" for child in root):
        # The server replaces an SVG with an image at its root by the picture
        # itself, without the metadata. This is not done inside of a <g>.
        start = svg.index(">", svg.index("<svg")) + 1
        content = svg[:start] + "<g>" + svg[start:end] + "</g>"
    return content + metadata + escape(identity) + "</metadata>" + svg[end:]
