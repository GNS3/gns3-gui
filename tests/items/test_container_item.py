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

import gc
import json
import weakref
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock, patch

import pytest

from gns3.qt import QtCore, QtGui, QtWidgets, sip
from gns3.items.container_item import ContainerItem, readContainer
from gns3.items.drawing_item import DrawingItem
from gns3.items.utils import addDrawingIdentity, drawingIdentity, setContainer
from container_utils import addContainer, addDrawing, addNode, createView

SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture
def view(main_window):
    window, view = createView(main_window)
    yield view
    window.close()


@pytest.mark.parametrize("shape", ContainerItem.SHAPES)
def test_svg(view, shape):

    node = addNode(view, 100, 80)
    container = addContainer(view, [node, addDrawing(view, 200, 120)], "Síte <1> & \"2\"")
    container.setStyle({"shape": shape, "color": "#4088aa22", "border_color": "#ff123456", "border_width": 6, "border_style": 2})
    svg = container.toSvg()
    copy = ContainerItem(svg=svg, drawing_id=container.drawing_id())
    assert copy.toSvg() == svg
    assert (copy.name(), copy.style(), copy.rect()) == (container.name(), container.style(), container.rect())
    assert {"type": "node", "id": node.node().node_id(), "key": node.node().name()} in copy.savedMembers()
    # the frame and the name for the clients without containers
    root = ET.fromstring(svg)
    assert [element.tag for element in root] == [SVG + "metadata", SVG + {"rectangle": "rect", "ellipse": "ellipse", "triangle": "polygon"}[shape], SVG + "text"]


@pytest.mark.parametrize("change", [{"version": 2}, {"name": 1}, {"members": [{}]}, {"members": None}, {"style": {"shape": "star"}},
                                    {"style": {"color": "x"}}, {"style": {"border_width": 1000}}, {"style": {"border_style": 9}}])
def test_invalid_svg(view, change):

    svg = addContainer(view, [addDrawing(view)]).toSvg()
    root = ET.fromstring(svg)
    data = json.loads(root[0].text)
    data.update(change)
    root[0].text = json.dumps(data)
    with pytest.raises(ValueError):
        readContainer(ET.tostring(root, encoding="unicode"))
    assert readContainer('<svg width="1" height="1"><rect/></svg>') is None


def test_content_moves_with_the_container(view):

    node, shape = addNode(view, 100, 80), addDrawing(view, 200, 120)
    link = QtWidgets.QGraphicsLineItem()
    link.adjust, link.link = MagicMock(), MagicMock()
    node.addLink(link)
    inner = addContainer(view, [node, shape])
    outer = addContainer(view, [inner, addDrawing(view, 400, 300)])
    assert (node.scenePos(), shape.scenePos()) == (QtCore.QPointF(100, 80), QtCore.QPointF(200, 120))
    link.adjust.reset_mock()
    outer.setPos(outer.pos() + QtCore.QPointF(40, 30))
    assert (node.scenePos(), shape.scenePos()) == (QtCore.QPointF(140, 110), QtCore.QPointF(240, 150))
    assert link.adjust.called
    assert outer.descendants() and set(inner.members()) == {node, shape}


def test_locked_content(view):

    shape = addDrawing(view)
    container = addContainer(view, [shape])
    position = container.pos()
    shape.setLocked(True)
    container.setPos(position + QtCore.QPointF(10, 10))
    assert container.pos() == position


def test_position_of_a_locked_container(view):

    container = addContainer(view, [addDrawing(view, 100, 80)])
    container.setLocked(True)
    # when a project is opened
    copy = view.createDrawingItem("container", 60, 40, 0, locked=True, svg=container.toSvg(), drawing_id=container.drawing_id())
    assert copy.locked() and copy.scenePos() == QtCore.QPointF(60, 40)
    copy.setPos(100, 100)
    assert copy.scenePos() == QtCore.QPointF(60, 40)


def test_rotation_is_ignored(view):

    container = addContainer(view, [addDrawing(view)])
    position = container.scenePos()
    for key in (QtCore.Qt.Key.Key_P, QtCore.Qt.Key.Key_M):
        # the method found by Qt, see the bases of the class
        DrawingItem.keyPressEvent(container, QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, QtCore.Qt.KeyboardModifier.AltModifier))
    container.updateDrawingCallback(dict(container.__json__(), svg=container.toSvg(), rotation=45))
    assert container.rotation() == 0 and container.scenePos() == position


def test_older_state_from_the_server_is_ignored(view):

    container = addContainer(view, [addDrawing(view)])
    result = dict(container.__json__(), svg=container.toSvg(), x=500)
    container.setName("New name")
    container.updateDrawing()
    container.updateDrawingCallback(result)
    assert container.name() == "New name" and container.x() != 500


def test_frame_moved_by_another_client(view):

    node = addNode(view, 100, 100)
    container = addContainer(view, [node])
    # the server only sends the SVG when it has changed
    result = dict(container.__json__(), x=-40, y=-30)
    result.pop("svg", None)
    container.updateDrawingCallback(result)
    assert container.scenePos() == QtCore.QPointF(-40, -30)
    assert node.scenePos() == QtCore.QPointF(100, 100)


def test_delete_keeps_the_content(view):

    node = addNode(view, 100, 100)
    inner = addContainer(view, [node], "Inner")
    outer = addContainer(view, [inner], "Outer")
    view.containers().enter(inner)
    with patch("gns3.topology.Topology.instance"):
        inner.delete(skip_controller=True)
        assert node.parentItem() is outer and view.containers().editing() is None
        outer.delete(skip_controller=True)
    assert node.parentItem() is None and node.scene() is view.scene()
    assert node.scenePos() == QtCore.QPointF(100, 100)


@pytest.mark.parametrize("shape", ["ellipse", "triangle"])
def test_fit_members(view, shape):

    nodes = [addNode(view, x, y) for x, y in ((0, 0), (250, 0), (0, 200), (250, 200))]
    container = addContainer(view, nodes)
    container.setStyle({"shape": shape})
    assert not container.contains(QtCore.QPointF(1, 1))
    container.fitMembers()
    for node in nodes:
        assert container.shape().contains(node.mapRectToParent(node.boundingRect()))


def test_scene_owns_the_items_out_of_a_container(view):

    shape = addDrawing(view)
    addContainer(view, [shape])
    setContainer(shape, None)
    assert not sip.ispyowned(shape)
    reference = weakref.ref(shape)
    del shape
    gc.collect()
    assert reference() is not None


def test_image_identity(view):

    # the server only keeps the picture of an SVG with an image at its root
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30"><image width="40" height="30"/></svg>'
    for _ in range(2):
        svg = addDrawingIdentity(svg, "abc")
        root = ET.fromstring(svg)
        assert not root.findall(SVG + "image") and len(root.findall(SVG + "g/" + SVG + "image")) == 1
        assert drawingIdentity(svg) == "abc"


def test_image_that_is_not_valid_xml(view):

    # missing xmlns:xlink, Qt can show it
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30"><rect width="40" height="30" xlink:title="a"/></svg>'
    item = view.createDrawingItem("image", 0, 0, 0, svg=svg)
    container = addContainer(view, [item])
    item.updateDrawing()
    view.containers().duplicate([container])
    assert len(view.containers().containers()) == 2


def test_drawing_is_updated_once_created(view):

    shape = view.createDrawingItem("rect", 0, 0, 0, create=False)
    project = shape._project
    project.reset_mock()
    shape.create()
    shape.setWidthAndHeight(300, 200)
    shape.updateDrawing()
    shape.updateDrawing()
    assert project.post.call_count == 1 and not project.put.called
    project.post.call_args.args[1](dict(project.post.call_args.kwargs["body"]))
    assert project.put.call_count == 1
    assert 'width="300' in project.put.call_args.kwargs["body"]["svg"]


def test_drawing_deleted_before_it_is_created(view):

    shape = view.createDrawingItem("rect", 0, 0, 0, create=False)
    project = shape._project
    project.reset_mock()
    shape.create()
    with patch("gns3.topology.Topology.instance"):
        shape.delete()
    assert not project.delete.called
    project.post.call_args.args[1](dict(project.post.call_args.kwargs["body"]))
    project.delete.assert_called_once_with("/drawings/" + shape.drawing_id(), None)


def test_drawing_is_created_again_after_a_timeout(view):

    shape = view.createDrawingItem("rect", 0, 0, 0, create=False)
    shape._project.reset_mock()
    shape.create()
    shape._request_time -= shape.REQUEST_TIMEOUT
    shape.updateDrawing()
    assert shape._project.post.call_count == 2
    assert "svg" in shape._project.post.call_args.kwargs["body"]
