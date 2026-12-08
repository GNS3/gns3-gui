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

from ..qt import QtSvgWidgets, QtGui
from ..qt.qimage_svg_renderer import QImageSvgRenderer
from .resizable_item import ResizableItem

import logging
log = logging.getLogger(__name__)

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)


class ImageItem(QtSvgWidgets.QGraphicsSvgItem, ResizableItem):

    """
    Class to insert an image on the scene.
    """

    def __init__(self, image_path=None, pos=None, svg=None, **kws):

        self._image_path = image_path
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
        self._paintResizeHandles(painter, option)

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

    def _resizeRect(self):

        return self.boundingRect()

    def _previewDimensions(self, width, height):

        # Preview with a transform; the SVG is only rebuilt once, on release
        rect = self.boundingRect()
        scale = QtGui.QTransform.fromScale(width / rect.width(), height / rect.height())
        # Qt applies the rotation first, the image has to be scaled along its own axes
        rotation = QtGui.QTransform().rotate(self.rotation())
        self.setTransform(rotation.inverted()[0] * scale * rotation)

    def _applyPreview(self, width, height):

        self._cancelPreview()
        try:
            self.setDimensions(width, height)
        except ET.ParseError as e:
            # Qt can show some SVGs that are not valid XML
            log.warning("Could not resize the image: {}".format(e))
            return False
        return True

    def _cancelPreview(self):

        self.setTransform(QtGui.QTransform())
