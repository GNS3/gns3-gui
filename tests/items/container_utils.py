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
Nodes, drawings and containers for the tests.
"""

import uuid
from unittest.mock import MagicMock

from PyQt6.QtTest import QTest

from gns3.graphics_view import GraphicsView
from gns3.node import Node
from gns3.qt import QtCore, QtGui, QtWidgets
from gns3.items.node_item import NodeItem

LEFT = QtCore.Qt.MouseButton.LeftButton


def createView(main_window):
    """
    Returns a window with a real graphics view.
    """

    main_window.uiSnapToGridAction.isChecked.return_value = False
    main_window.uiShowGridAction.isChecked.return_value = False
    main_window.uiCreateContainerAction = QtGui.QAction()
    main_window.uiUnpackContainerAction = QtGui.QAction()
    window = QtWidgets.QMainWindow()
    window.setCentralWidget(QtWidgets.QWidget(window))
    view = GraphicsView(window.centralWidget())
    view._main_window = main_window
    view._topology = MagicMock()
    view._topology.links.return_value = []
    view._topology.getNodeFromUuid.return_value = True
    view.toggleUiDeviceMenu = MagicMock()
    main_window.uiGraphicsView = view
    view.resize(800, 600)
    window.resize(800, 600)
    window.show()
    return window, view


def addNode(view, x=0, y=0):
    """
    Adds a node using the real Node.setGraphics(), saved in node()._settings.
    """

    node = MagicMock()
    node.x.return_value, node.y.return_value, node.z.return_value = x, y, 1
    node.locked.return_value = False
    node.initialized.return_value = False
    node.node_id.return_value = str(uuid.uuid4())
    node.name.return_value = "PC-" + node.node_id.return_value
    item = NodeItem(node)
    item.setSymbol = item._updateLabel = MagicMock()
    view.scene().addItem(item)
    node._settings = {"x": x, "y": y, "z": 1, "symbol": item.symbol(), "locked": False}
    node.settings.return_value = node._settings
    node.setSettingValue.side_effect = node._settings.__setitem__
    node.setGraphics.side_effect = lambda node_item: Node.setGraphics(node, node_item)
    node._updateOnController.side_effect = node._settings.update
    return item


def addDrawing(view, x=0, y=0, type="rect"):
    svg = '<svg width="80" height="40"><rect width="80" height="40"/></svg>'
    if type == "line":
        svg = '<svg width="80" height="1"><line x1="0" y1="0" x2="80" y2="0" stroke="#000000" stroke-width="10"/></svg>'
    return view.createDrawingItem(type, x, y, 0, svg=svg)


def addContainer(view, items, name="LAN"):
    view.scene().clearSelection()
    container = view.containers().add(name, items)
    container.saveMembers()
    container.create()
    # the server has replied
    container._created = True
    container._request_time = None
    return container


def center(view, item):
    return view.mapFromScene(item.mapToScene(item.boundingRect().center()))


def drag(view, start, end, button=LEFT):
    QTest.mousePress(view.viewport(), button, pos=start)
    QTest.mouseMove(view.viewport(), (start + end) / 2)
    QTest.mouseMove(view.viewport(), end)
    QTest.mouseRelease(view.viewport(), button, pos=end)


def savedPosition(node_item):
    settings = node_item.node()._settings
    return QtCore.QPointF(settings["x"], settings["y"])
