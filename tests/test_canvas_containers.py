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

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtTest import QTest

from gns3.dialogs.container_dialog import ContainerDialog
from gns3.items.container_item import ContainerItem
from gns3.items.ethernet_link_item import EthernetLinkItem
from gns3.items.label_item import LabelItem
from gns3.items.node_item import NodeItem
from gns3.items.serial_link_item import SerialLinkItem
from gns3.items.utils import sceneZValue
from gns3.main_window import MainWindow
from gns3.node import Node
from gns3.qt import QtCore, QtGui, QtWidgets
from gns3.topology_summary_view import TopologySummaryView
from items.container_utils import LEFT, addContainer, addDrawing, addNode, center, createView, drag, savedPosition


@pytest.fixture
def view(main_window):
    window, view = createView(main_window)
    yield view
    window.close()


def corner(view, container):
    return view.mapFromScene(container.mapToScene(container.rect().topLeft()))


@pytest.mark.parametrize("accepted", [False, True])
def test_create(view, accepted):

    nodes = [addNode(view, 0, 0), addNode(view, 200, 100)]
    nodes[0].setSelected(True)
    nodes[1].setSelected(True)

    def edit(dialog):
        dialog.uiNameLineEdit.setText("LAN 1")
        dialog.uiShapeComboBox.setCurrentText("Ellipse")
        container = view.containers().containers()[0]
        assert container.name() == "LAN 1" and container.style()["shape"] == "ellipse"
        # the content is not changed by the server notifications
        view.containers().restore()
        assert nodes[0].parentItem() is container
        return accepted

    with patch.object(ContainerDialog, "exec", edit):
        view.containers().createFromSelection()
    containers = view.containers().containers()
    assert len(containers) == accepted
    assert view._topology.project().post.called is accepted
    if accepted:
        assert set(containers[0].members()) == set(nodes)
    else:
        assert all(node.parentItem() is None and node.isSelected() for node in nodes)
        assert nodes[1].scenePos() == QtCore.QPointF(200, 100)


def test_create_from_the_next_selection(view):

    node = addNode(view, 0, 0)
    containers = view.containers()
    with patch.object(ContainerDialog, "exec", return_value=True) as dialog:
        containers.createFromSelection()
        QTest.keyClick(view, QtCore.Qt.Key.Key_Escape)
        QTest.mouseClick(view.viewport(), LEFT, pos=center(view, node))
        assert not dialog.called
        view.scene().clearSelection()
        containers.createFromSelection()
        rect = view.mapFromScene(node.sceneBoundingRect()).boundingRect().adjusted(-10, -10, 10, 10)
        drag(view, rect.topLeft(), rect.bottomRight())
        assert dialog.called
    assert isinstance(node.parentItem(), ContainerItem) and not containers.selectionPending()


@pytest.mark.parametrize("accepted", [False, True])
def test_project_closed_while_the_dialog_is_open(view, accepted):

    container = addContainer(view, [addDrawing(view)])

    def close(dialog):
        view.containers().reset()
        view.scene().clear()
        dialog.uiWidthSpinBox.setValue(500)
        return accepted

    with patch.object(ContainerDialog, "exec", close):
        view.containers().edit(container)
        addDrawing(view).setSelected(True)
        view.containers().createFromSelection()
    assert not view.containers().containers()


def test_edit(view):

    node = addNode(view, 0, 0)
    container = addContainer(view, [node, addDrawing(view, 300, 200)])
    before = container.name(), container.rect(), container.style()

    def edit(dialog):
        dialog.uiWidthSpinBox.setValue(700)
        dialog.uiShapeComboBox.setCurrentText("Triangle")
        assert container.rect().width() >= 700 and node.scenePos() != QtCore.QPointF(0, 0)
        dialog.uiNameLineEdit.setText(" ")
        assert not dialog.uiButtonBox.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).isEnabled()
        return False

    with patch.object(ContainerDialog, "exec", edit), patch.object(container, "updateDrawing") as update:
        view.containers().edit(container)
        assert not update.called
    assert (container.name(), container.rect(), container.style()) == before
    assert node.scenePos() == QtCore.QPointF(0, 0)


def test_click_does_not_save(view):

    container = addContainer(view, [addDrawing(view)])
    shape = addDrawing(view, 300, 200)
    for item in (container, shape):
        view.scene().clearSelection()
        with patch.object(item, "updateDrawing") as update:
            QTest.mouseClick(view.viewport(), LEFT, pos=center(view, item))
            assert item.isSelected() and not update.called


def test_closed_container_is_moved_as_a_whole(view):

    node = addNode(view, 0, 0)
    inner = addContainer(view, [node])
    outer = addContainer(view, [inner, addDrawing(view, 200, 100)])
    view.scene().clearSelection()
    view.scale(0.7, 0.7)
    for _ in range(3):
        start = center(view, node)
        with patch.object(outer, "updateDrawing") as update:
            drag(view, start, start + QtCore.QPoint(31, 17))
            update.assert_called_once()
        assert view.scene().selectedItems() == [outer]
        # whole pixels
        assert node.scenePos() == savedPosition(node) != QtCore.QPointF(0, 0)


@pytest.mark.parametrize("locked", [False, True])
def test_nested_containers(view, locked):

    node = addNode(view, 0, 0)
    inner = addContainer(view, [node, addDrawing(view, 100, 80)], "Inner")
    outer = addContainer(view, [inner, addDrawing(view, 400, 300)], "Outer")
    outer.setLocked(locked)
    position = outer.scenePos()
    view.scene().clearSelection()
    if locked:
        start = center(view, node)
        drag(view, start, start + QtCore.QPoint(30, 20))
        assert outer.isSelected() and node.scenePos() == QtCore.QPointF(0, 0)
    # the innermost one is entered, and moved alone
    QTest.mouseDClick(view.viewport(), LEFT, pos=center(view, node))
    QTest.mouseRelease(view.viewport(), LEFT, pos=center(view, node))
    assert view.containers().editing() is inner and view.containers().target(node) is node
    start = view.mapFromScene(inner.mapToScene(QtCore.QPointF(15, inner.rect().height() - 15)))
    drag(view, start, start + QtCore.QPoint(30, 20))
    assert outer.scenePos() == position
    assert node.scenePos() == savedPosition(node) == QtCore.QPointF(30, 20)
    QTest.keyClick(view, QtCore.Qt.Key.Key_Escape)
    assert view.containers().editing() is None and view.containers().target(node) is outer


@pytest.mark.parametrize("type", ["node", "drawing", "container"])
def test_leave_a_container(view, type):

    item = addNode(view, 0, 0) if type == "node" else addDrawing(view, 0, 0)
    if type == "container":
        item = addContainer(view, [item], "Inner")
    container = addContainer(view, [item, addDrawing(view, 150, 60)])
    view.containers().enter(container)
    start = center(view, item)
    drag(view, start, start + QtCore.QPoint(20, 10))
    assert item.parentItem() is container
    start = center(view, item)
    drag(view, start, start - QtCore.QPoint(0, 230))
    assert item.parentItem() is None
    assert len(container.savedMembers()) == 1
    # not clipped by the container anymore
    assert item in view.scene().items(item.mapToScene(item.boundingRect().center()))


def test_drop_on_a_container(view):

    container = addContainer(view, [addDrawing(view, 0, 0), addDrawing(view, 150, 100)])
    node, shape = addNode(view, 0, 220), addDrawing(view, 150, 220)
    for item in (node, shape):
        view.scene().clearSelection()
        drag(view, center(view, item), center(view, container))
    assert node.parentItem() is container
    assert len(container.savedMembers()) == 3
    assert shape.parentItem() is None


def test_locked_container(view):

    node = addNode(view, 0, 0)
    container = addContainer(view, [node])
    container.setLocked(True)
    view.containers().enter(container)
    start = center(view, node)
    drag(view, start, start + QtCore.QPoint(0, 250))
    assert node.parentItem() is container and node.scenePos() == QtCore.QPointF(0, 0)
    other = addNode(view, 0, 200)
    view.containers().leave()
    drag(view, center(view, other), center(view, container))
    assert other.parentItem() is None


def test_label_stays_in_the_container(view):

    node = addNode(view, 0, 0)
    container = addContainer(view, [node, addDrawing(view, 250, 200)])
    label = LabelItem(node)
    label.setPlainText("PC1")
    label.setPos(0, -25)
    view.containers().enter(container)
    start = center(view, label)
    drag(view, start, start - QtCore.QPoint(200, 0))
    assert label.pos() == QtCore.QPointF(0, -25)
    drag(view, start, start + QtCore.QPoint(40, 0))
    assert label.pos() == QtCore.QPointF(40, -25)
    assert node.scenePos() == QtCore.QPointF(0, 0)


def test_template_dropped_on_a_container(view):

    container = addContainer(view, [addDrawing(view)])
    position = center(view, container)
    mime = QtCore.QMimeData()
    mime.setData("application/x-gns3-template", b"template")
    arguments = QtCore.Qt.DropAction.CopyAction, mime, LEFT, QtCore.Qt.KeyboardModifier.NoModifier
    with patch("gns3.graphics_view.TemplateManager") as manager:
        view.dragMoveEvent(QtGui.QDragMoveEvent(position, *arguments))
        assert container._highlight == "enter"
        view.dropEvent(QtGui.QDropEvent(QtCore.QPointF(position), *arguments))
        assert container._highlight is None
        callback = manager().instance().createNodeFromTemplateId.call_args.kwargs["callback"]
    local = container.mapFromScene(view.mapToScene(position))
    container.setPos(container.pos() + QtCore.QPointF(70, 30))
    node = addNode(view, 300, 200)
    callback({"node_id": node.node().node_id()})
    assert node.parentItem() is container and node.pos() == local
    assert (node.scenePos() - savedPosition(node)).manhattanLength() < 2


def test_double_click_on_a_node_above_a_container(view):

    container = addContainer(view, [addDrawing(view, 0, 0), addDrawing(view, 400, 300)])
    node = addNode(view, 200, 150)
    node.node().initialized.return_value = True
    node.node().status.return_value = Node.stopped
    with patch.object(view, "configureSlot") as configure:
        QTest.mouseDClick(view.viewport(), LEFT, pos=center(view, node))
        configure.assert_called_once()
    assert not container.editing()


@pytest.mark.parametrize("scale", [0.5, 1, 1.4])
@pytest.mark.parametrize("escape", [False, True])
def test_resize(view, scale, escape):

    node = addNode(view, 0, 0)
    container = addContainer(view, [node])
    view.scale(scale, scale)
    view.centerOn(container)
    before = container.mapRectToScene(container.rect())
    start = corner(view, container)
    with patch.object(container, "updateDrawing") as update:
        QTest.mousePress(view.viewport(), LEFT, pos=start)
        QTest.mouseMove(view.viewport(), start - QtCore.QPoint(50, 40))
        rect = container.mapRectToScene(container.rect())
        assert rect.bottomRight() == before.bottomRight() and rect.width() > before.width()
        if escape:
            QTest.keyClick(view, QtCore.Qt.Key.Key_Escape)
        QTest.mouseRelease(view.viewport(), LEFT, pos=start - QtCore.QPoint(50, 40))
        assert update.called is not escape
    assert container.mapRectToScene(container.rect()) == (before if escape else rect)
    assert node.scenePos() == QtCore.QPointF(0, 0)


def test_resize_edges(view):

    container = addContainer(view, [addDrawing(view, 0, 0), addDrawing(view, 200, 150)])
    containers = view.containers()
    rect = container.rect()
    for x, y, edge in ((0, 0.5, "l"), (1, 0.5, "r"), (0.5, 0, "t"), (0.5, 1, "b"), (1, 1, "br"), (0, 1, "bl")):
        position = view.mapFromScene(container.mapToScene(QtCore.QPointF(rect.width() * x, rect.height() * y)))
        assert containers.resizeEdgeAt(position) == (container, edge)
    assert containers.resizeEdgeAt(center(view, container)) is None
    # SHIFT keeps the aspect ratio
    containers.startResize(corner(view, container))
    containers.updateResize(corner(view, container) - QtCore.QPoint(100, 0), keep_aspect_ratio=True)
    assert container.rect().width() / container.rect().height() == pytest.approx(rect.width() / rect.height(), abs=0.02)
    containers.cancelResize()
    container.setLocked(True)
    assert containers.resizeEdgeAt(corner(view, container)) is None


@pytest.mark.parametrize("shape", ContainerItem.SHAPES)
@pytest.mark.parametrize("keep_aspect_ratio", [False, True])
@pytest.mark.parametrize("edge", ["l", "r", "t", "b", "tl", "tr", "bl", "br"])
def test_resize_shows_all_the_content(view, shape, keep_aspect_ratio, edge):

    node, other = addNode(view, 0, 0), addNode(view, 250, 180)
    container = addContainer(view, [node, addContainer(view, [other], "Inner")])
    container.setStyle(dict(container.style(), shape=shape))
    container.fitMembers()
    positions = [node.scenePos(), other.scenePos()]
    containers = view.containers()
    before = container.mapRectToScene(container.rect())
    corner = {"l": before.topLeft(), "r": before.topRight(), "t": before.topLeft(), "b": before.bottomLeft(), "tl": before.topLeft(),
              "tr": before.topRight(), "bl": before.bottomLeft(), "br": before.bottomRight()}[edge]
    containers._resize = (container, edge, corner, before)
    # past the opposite corner
    containers.updateResize(view.mapFromScene(before.center() * 2 - corner), keep_aspect_ratio)
    after = container.mapRectToScene(container.rect())
    assert before.contains(after) and after != before
    for item in container.members():
        bounds = container.mapRectFromScene(item.mapRectToScene(item.rect()) if item is not node else item.sceneBoundingRect())
        assert container.rect().contains(bounds)
        assert container.shape().contains(bounds.center())
    if shape == "rectangle" and not keep_aspect_ratio:
        # there is no unused space on the side that was dragged
        content = container.mapRectToScene(container.contentRect())
        for side, frame, limit in (("l", after.left(), content.left()), ("r", after.right(), content.right()),
                                   ("t", after.top(), content.top()), ("b", after.bottom(), content.bottom())):
            assert side not in edge or abs(frame - limit) <= 1
    assert [node.scenePos(), other.scenePos()] == positions
    containers.cancelResize()
    assert container.mapRectToScene(container.rect()) == before


@pytest.mark.parametrize("shape", ContainerItem.SHAPES)
@pytest.mark.parametrize("keep_aspect_ratio", [False, True])
@pytest.mark.parametrize("edge", ["l", "r", "t", "b", "tl", "tr", "bl", "br"])
def test_resize_inside_another_container(view, shape, keep_aspect_ratio, edge):

    inner = addContainer(view, [addNode(view, 0, 0)], "Inner")
    outer = addContainer(view, [inner, addNode(view, -250, -200), addNode(view, 250, 200)], "Outer")
    outer.setStyle(dict(outer.style(), shape=shape))
    outer.fitMembers()
    containers = view.containers()
    frame = outer.mapRectToScene(outer.rect())
    before = inner.mapRectToScene(inner.rect())
    start = QtCore.QPointF(before.left() if "l" in edge else before.right(), before.top() if "t" in edge else before.bottom())
    direction = QtCore.QPointF(-1000 if "l" in edge else 1000, -1000 if "t" in edge else 1000)
    containers._resize = (inner, edge, start, before)
    containers.updateResize(view.mapFromScene(start + direction), keep_aspect_ratio)
    after = inner.mapRectToScene(inner.rect())
    assert after.contains(before) and after != before
    assert frame.contains(after)
    assert shape == "rectangle" or outer.shape().contains(inner.mapRectToParent(inner.rect()))
    if shape == "rectangle" and not keep_aspect_ratio:
        # all the available space can be used
        for side, value, limit in (("l", after.left(), frame.left()), ("r", after.right(), frame.right()),
                                   ("t", after.top(), frame.top()), ("b", after.bottom(), frame.bottom())):
            assert side not in edge or value == limit


@pytest.mark.parametrize("shape", ContainerItem.SHAPES)
def test_dialog_inside_another_container(view, shape):

    inner = addContainer(view, [addNode(view, 0, 0)], "Inner")
    outer = addContainer(view, [inner, addNode(view, 100, 80)], "Outer")

    def edit(dialog):
        dialog.uiWidthSpinBox.setValue(5000)
        dialog.uiHeightSpinBox.setValue(5000)
        assert (dialog.uiWidthSpinBox.value(), dialog.uiHeightSpinBox.value()) == (inner.rect().width(), inner.rect().height())
        dialog.uiShapeComboBox.setCurrentIndex(dialog.uiShapeComboBox.findData(shape))
        return True

    with patch.object(ContainerDialog, "exec", edit):
        view.containers().edit(inner)
    assert outer.rect().contains(inner.mapRectToParent(inner.rect()))
    assert inner.mapRectToParent(inner.rect()).bottomRight() == outer.rect().bottomRight()


def test_new_container_inside_another_container(view):

    node = addNode(view, 0, 0)
    outer = addContainer(view, [node], "Outer")
    inner = addContainer(view, [node], "Inner")
    assert inner.parentItem() is outer and node.parentItem() is inner
    assert outer.rect().contains(inner.mapRectToParent(inner.rect()))


def test_name_of_a_node_is_visible(view):

    node = addNode(view, 0, 0)
    node._node_label = LabelItem(node)
    node._node_label.setPlainText("A long name for a node")
    node._node_label.setPos(-40, -25)
    container = addContainer(view, [node])
    label = node.label()
    assert container.rect().contains(container.mapRectFromItem(label, label.boundingRect()))
    containers = view.containers()
    containers._setGeometry(container, QtCore.QRectF(-200, -150, 400, 300))
    container.setSelected(True)
    for point in (QtCore.QPointF(-200, -150), QtCore.QPointF(200, 150)):
        drag(view, view.mapFromScene(point), center(view, node))
    assert container.rect().contains(container.mapRectFromItem(label, label.boundingRect()))
    assert container.rect().width() < 250 and container.rect().height() < 120


def test_dialog_shows_all_the_content(view):

    node = addNode(view, 200, 150)
    container = addContainer(view, [addNode(view, 0, 0), node])

    def edit(dialog):
        dialog.uiWidthSpinBox.setValue(10)
        dialog.uiHeightSpinBox.setValue(10)
        return True

    with patch.object(ContainerDialog, "exec", edit):
        view.containers().edit(container)
    bounds = container.mapRectFromScene(node.sceneBoundingRect())
    assert container.rect().contains(bounds)
    assert (container.rect().bottomRight() - bounds.bottomRight()).manhattanLength() < 2


def test_resize_cursor(view):

    container = addContainer(view, [addDrawing(view, 0, 0), addDrawing(view, 200, 150)])
    start, empty = corner(view, container), QtCore.QPoint(5, 5)
    normal = view.cursor().shape()

    def shape(position=None):
        if position:
            # a move to the position of the previous one is not sent
            QTest.mouseMove(view.viewport(), position + QtCore.QPoint(1, 1))
            QTest.mouseMove(view.viewport(), position)
        return view.viewport().cursor().shape()

    assert shape(start) == QtCore.Qt.CursorShape.SizeFDiagCursor
    assert shape(empty) == normal

    # smaller than the minimum size, the mouse is not on the corner anymore
    for escape in (True, False):
        start = corner(view, container)
        end = start + QtCore.QPoint(400, 20)
        shape(start)
        QTest.mousePress(view.viewport(), LEFT, pos=start)
        assert shape(end) == QtCore.Qt.CursorShape.SizeFDiagCursor
        if escape:
            QTest.keyClick(view, QtCore.Qt.Key.Key_Escape)
            assert shape() == normal
        QTest.mouseRelease(view.viewport(), LEFT, pos=end)
        assert shape() == normal

    # the cursor of the other modes is not hidden
    container.setSelected(True)
    assert shape(corner(view, container)) == QtCore.Qt.CursorShape.SizeFDiagCursor
    view.addingLinkSlot(True)
    assert shape(empty) == shape(corner(view, container)) == QtCore.Qt.CursorShape.CrossCursor
    view.addingLinkSlot(False)

    # an item with its own cursor next to the corner
    item = QtWidgets.QGraphicsRectItem(-40, -30, 35, 25)
    item.setPos(container.mapToScene(container.rect().topLeft()))
    item.setCursor(QtCore.Qt.CursorShape.WaitCursor)
    view.scene().addItem(item)
    for _ in range(2):
        assert shape(corner(view, container)) == QtCore.Qt.CursorShape.SizeFDiagCursor
        assert shape(view.mapFromScene(item.sceneBoundingRect().center())) == QtCore.Qt.CursorShape.WaitCursor
    assert shape(empty) == normal


@pytest.mark.parametrize("edge", ["left", "top", "line"])
def test_resize_a_shape_inside(view, edge):

    shape = addDrawing(view, 100, 80, "line" if edge == "line" else "rect")
    container = addContainer(view, [shape, addDrawing(view, 0, 0)])
    view.containers().enter(container)
    # only a selected drawing shows its resize handles
    shape.setSelected(True)
    point = {"left": QtCore.QPointF(0, 20), "top": QtCore.QPointF(40, 0), "line": QtCore.QPointF(2, 0)}[edge]
    start = view.mapFromScene(shape.mapToScene(point))
    drag(view, start, start - (QtCore.QPoint(0, 10) if edge == "top" else QtCore.QPoint(20, 0)))
    # the side being dragged is under the mouse
    expected = {"left": QtCore.QPointF(80, 80), "top": QtCore.QPointF(100, 70), "line": QtCore.QPointF(82, 80)}[edge]
    corner = shape.mapToScene(shape.line().p1() if edge == "line" else shape.rect().topLeft())
    assert (corner - expected).manhattanLength() < 2
    assert shape.parentItem() is container


def test_snap(view):

    node = addNode(view, 0, 0)
    container = addContainer(view, [node, addDrawing(view, 200, 150)])
    view.containers().enter(container)
    # center of the container
    middle = container.mapToScene(container.rect().center()) - node.boundingRect().center()
    start = center(view, node)
    drag(view, start, start + (middle - node.scenePos()).toPoint() + QtCore.QPoint(3, -3))
    assert node.scenePos() == middle
    # grid of the scene
    view._main_window.uiSnapToGridAction.isChecked.return_value = True
    QtWidgets.QGraphicsItem.setPos(node, node.pos() + QtCore.QPointF(70, 60))
    middle = node.mapToScene(QtCore.QPointF(node.boundingRect().width() / 2, node.boundingRect().height() / 2))
    assert middle.x() % view.nodeGridSize() == pytest.approx(0)
    assert middle.y() % view.nodeGridSize() == pytest.approx(0)


@pytest.mark.parametrize("both", [False, True])
def test_links_do_not_cover_the_nodes(view, both):

    nodes = [addNode(view, 0, 0), addNode(view, 300, 0)]
    container = addContainer(view, nodes if both else nodes[:1])
    link = MagicMock()
    link._link_style = {}
    with patch.object(EthernetLinkItem, "_computeMultiLink", return_value=0):
        item = EthernetLinkItem(nodes[0], MagicMock(), nodes[1], MagicMock(), link)
        view.scene().addItem(item)
        view.containers().enter(container)
        for node in nodes:
            assert view.itemAt(center(view, node)) is node
        assert view.itemAt((center(view, nodes[0]) + center(view, nodes[1])) / 2) is item
        view.scene().removeItem(item)


def test_link_being_added_is_above_the_container(view):

    nodes = [addNode(view, 0, 0), addNode(view, 300, 0)]
    container = addContainer(view, nodes)
    # a container that hides what is below it
    container.setStyle(dict(container.style(), color="#ffff0000"))
    with patch.object(EthernetLinkItem, "_computeMultiLink", return_value=0):
        item = EthernetLinkItem(nodes[0], MagicMock(), view.mapToScene(center(view, nodes[1])), None, adding_flag=True)
        view.scene().addItem(item)
        # drawn above the container, but below the nodes
        item.setMousePoint(view.mapToScene(center(view, nodes[1])))
        assert container.zValue() < item.zValue() < sceneZValue(nodes[0])
        # the same layer as once it is added
        assert item.zValue() == 0.5
        view.scene().removeItem(item)


def linkPort():
    port = MagicMock()
    port.link.return_value = None
    return port


@pytest.mark.parametrize("link_type", ["Ethernet", "Serial"])
@pytest.mark.parametrize("editing", [False, True])
@pytest.mark.parametrize("ends", ["outside_to_inside", "inside_to_outside", "inside_to_inside", "inside_to_nested", "outside_to_outside"])
def test_add_a_link(view, link_type, editing, ends):

    outside = [addNode(view, 0, 300), addNode(view, 300, 300)]
    inside = [addNode(view, 0, 0), addNode(view, 300, 0)]
    nested = addNode(view, 150, 100)
    container = addContainer(view, inside + [addContainer(view, [nested], "Inner")])
    # a container that hides what is below it
    container.setStyle(dict(container.style(), color="#ffff0000"))
    if editing:
        view.containers().enter(container)
    source, destination = {"outside_to_inside": (outside[0], inside[0]), "inside_to_outside": (inside[0], outside[0]),
                           "inside_to_inside": (inside[0], inside[1]), "inside_to_nested": (inside[0], nested),
                           "outside_to_outside": outside}[ends]
    view.addingLinkSlot(True)

    def port(*args):
        port = linkPort()
        port.linkType.return_value = link_type
        return port

    with patch.object(NodeItem, "connectToPort", side_effect=port), patch.object(view, "addLink") as add_link:
        QTest.mouseClick(view.viewport(), LEFT, pos=center(view, source))
        # the link being added follows the mouse, it is under the second click
        QTest.mouseMove(view.viewport(), center(view, destination))
        view._newlink.setMousePoint(view.mapToScene(center(view, destination)))
        QTest.mouseClick(view.viewport(), LEFT, pos=center(view, destination))
    assert add_link.call_count == 1
    assert add_link.call_args.args[0] is source.node() and add_link.call_args.args[2] is destination.node()


@pytest.mark.parametrize("link_class", [EthernetLinkItem, SerialLinkItem])
def test_area_of_a_link_on_the_scene(view, link_class):

    # Qt crashed when a link was deleted: it was not found on the scene with
    # its previous area, which must not change until the link is adjusted
    node = addNode(view, 700, 600)
    addContainer(view, [node])
    link = link_class(node, linkPort(), node.sceneBoundingRect().center(), None, adding_flag=True)
    view.scene().addItem(link)
    before = link.boundingRect()
    assert before.contains(node.sceneBoundingRect().center())
    link.destination = QtCore.QPointF(400, 800)
    assert link.boundingRect() == before
    node.setPos(node.pos() + QtCore.QPointF(20, 20))
    assert link.boundingRect() == before
    link.setMousePoint(QtCore.QPointF(400, 800))
    assert link.boundingRect().contains(QtCore.QPointF(400, 800))


def test_right_click_cancels_the_link_being_added(view):

    nodes = [addNode(view, 0, 0), addNode(view, 300, 0)]
    container = addContainer(view, nodes)
    view.addingLinkSlot(True)
    with patch.object(NodeItem, "connectToPort", return_value=linkPort()):
        QTest.mouseClick(view.viewport(), LEFT, pos=center(view, nodes[0]))
    assert view._newlink is not None
    end = view.mapFromScene(container.mapToScene(container.rect().center()))
    view._newlink.setMousePoint(view.mapToScene(end))
    with patch.object(QtWidgets.QApplication, "sendEvent") as send:
        QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.RightButton, pos=end)
    assert any(isinstance(call.args[1], QtGui.QKeyEvent) and call.args[1].key() == QtCore.Qt.Key.Key_Escape
               for call in send.call_args_list)


def test_notifications_wait_for_the_end_of_a_drag(view):

    node = addNode(view, 0, 0)
    container = addContainer(view, [node])
    result = dict(container.__json__(), svg=container.toSvg(), x=-200)
    start = center(view, node)
    QTest.mousePress(view.viewport(), LEFT, pos=start)
    QTest.mouseMove(view.viewport(), start + QtCore.QPoint(60, 0))
    container.updateDrawingCallback(result)
    node.updatedSlot(0)
    view.containers().restoreLater()
    QTest.qWait(view.containers().RETRY_DELAY * 2)
    assert node.scenePos() == QtCore.QPointF(60, 0)
    QTest.mouseRelease(view.viewport(), LEFT, pos=start + QtCore.QPoint(60, 0))
    QTest.qWait(view.containers().RETRY_DELAY * 2)
    # this state is older than the one that was saved
    assert node.scenePos() == QtCore.QPointF(60, 0) and container.x() != -200


def test_restore_after_a_move_by_another_client(view):

    node = addNode(view, 100, 100)
    first = addContainer(view, [node], "First")
    second = addContainer(view, [addDrawing(view, 400)], "Second")
    node.node()._settings.update({"x": 130, "y": 120})
    node.updatedSlot(0)
    view.containers().restore()
    assert node.parentItem() is first and node.scenePos() == QtCore.QPointF(130, 120)
    # the update of the second container is received first
    second._members = second._members + first._members
    view.containers().restore()
    assert node.parentItem() is second
    first._members = []
    view.containers().restore()
    assert node.parentItem() is second


def test_restore_containers_in_each_other(view):

    first, second = addContainer(view, [addDrawing(view)]), addContainer(view, [addDrawing(view, 300)])
    first._members = [{"type": "container", "id": second.drawing_id(), "key": ""}]
    second._members = [{"type": "container", "id": first.drawing_id(), "key": ""}]
    view.containers().restore()
    assert [first.parentItem(), second.parentItem()].count(None) == 1


def test_restore_after_an_import(view):

    node, shape = addNode(view, 0, 0), addDrawing(view, 200, 0)
    container = addContainer(view, [node, shape])
    svgs = {"container": container.toSvg(), "rect": shape.__json__().get("svg") or shape.toSvg()}
    shape._hash_svg = None
    svgs["rect"] = shape.__json__()["svg"]
    name = node.node().name()
    view.scene().clear()
    node = addNode(view, 0, 0)
    node.node().name.return_value = name
    shape = view.createDrawingItem("rect", 200, 0, 0, svg=svgs["rect"], drawing_id="new1")
    container = view.createDrawingItem("container", -20, -40, 0, svg=svgs["container"], drawing_id="new2")
    view.containers().restore()
    assert set(container.members()) == {node, shape}
    assert not container.isImported()
    assert {member["id"] for member in container.savedMembers()} == {node.node().node_id(), "new1"}


def test_unpack(view):

    node = addNode(view, 50, 50)
    container = addContainer(view, [node])
    with patch("gns3.topology.Topology.instance"):
        container.setLocked(True)
        with patch("gns3.canvas_containers.QtWidgets.QMessageBox.critical") as message:
            view.containers().unpack()
            assert message.called and container.scene()
        container.setLocked(False)
        view.containers().unpack()
    assert node.parentItem() is None and node.isSelected() and not view.containers().containers()


@pytest.mark.parametrize("error", [False, True])
def test_duplicate(view, error):

    nodes = [addNode(view, 0, 0), addNode(view, 200, 0), addNode(view, 200, 200)]
    link = MagicMock()
    link.sourceNode.return_value, link.destinationNode.return_value = nodes[0].node(), nodes[1].node()
    for port in (link.sourcePort(), link.destinationPort()):
        port.adapterNumber.return_value = port.portNumber.return_value = 0
    view._topology.links.return_value = [link]
    view.addLink = MagicMock()
    inner = addContainer(view, nodes[:2], "Inner")
    outer = addContainer(view, [inner, addDrawing(view, 0, 100)], "Outer")
    view.duplicateActionSlot()
    copies = []
    for node in nodes[:2]:
        copy = addNode(view, node.scenePos().x() + 20, 20)
        copy.node().ports.return_value = [MagicMock(**{"adapterNumber.return_value": 0, "portNumber.return_value": 0})]
        copies.append(copy)
        with patch("gns3.canvas_containers.QtWidgets.QMessageBox.critical"):
            node.node().duplicate.call_args.kwargs["callback"]({"node_id": copy.node().node_id()}, error=error and node is nodes[1])
    names = sorted(container.name() for container in view.containers().containers())
    if error:
        assert names == ["Inner", "Outer"] and copies[0].node().delete.called
        return
    assert names == ["Copy of Outer", "Inner", "Inner", "Outer"]
    copy = view.containers().selectedItems()[0]
    assert copies[0].parentItem().parentItem() is copy and len(copy.descendants()) == 4
    assert copy.scenePos() == outer.scenePos() + QtCore.QPointF(20, 20)
    view.addLink.assert_called_once()

    # without a container, the links are not duplicated
    view.scene().clearSelection()
    view.addLink.reset_mock()
    view.containers().enter(inner)
    nodes[0].setSelected(True)
    nodes[1].setSelected(True)
    view.duplicateActionSlot()
    for node in nodes[:2]:
        node.node().duplicate.call_args.kwargs["callback"]({"node_id": addNode(view).node().node_id()})
    assert not view.addLink.called


@pytest.mark.parametrize("inside", [False, True])
def test_alignment_is_saved(view, inside):

    nodes = [addNode(view, 0, 0), addNode(view, 200, 90)]
    if inside:
        view.containers().enter(addContainer(view, nodes))
    for node in nodes:
        node.setSelected(True)
    view.horizontalAlignmentSlot()
    assert nodes[0].scenePos().y() == nodes[1].scenePos().y()
    assert [savedPosition(node) for node in nodes] == [node.scenePos() for node in nodes]


def test_delete(view):

    node, other = addNode(view, 0, 0), addDrawing(view, 300, 0)
    node.node().name.return_value = "PC1"
    inner = addContainer(view, [node, addDrawing(view, 100, 0)])
    outer = addContainer(view, [inner, other])
    view.containers().enter(outer)
    inner.setSelected(True)
    with patch("gns3.graphics_view.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.StandardButton.Yes) as question, \
            patch("gns3.topology.Topology.instance"):
        view.deleteActionSlot()
    assert question.call_args.args[2] == "Do you want to permanently delete PC1?"
    assert node.node().delete.called and inner.scene() is None
    assert outer.members() == [other] and len(outer.savedMembers()) == 1


def test_select_all_and_lock_all(view):

    node, other = addNode(view, 0, 0), addNode(view, 300, 0)
    container = addContainer(view, [node])
    window = MagicMock(uiGraphicsView=view)
    MainWindow._selectAllActionSlot(window)
    assert set(view.containers().selectedItems()) == {container, other} and not node.isSelected()
    window.uiLockAllAction.isChecked.return_value = True
    MainWindow._lockActionSlot(window)
    assert node.node()._settings["locked"] is True


def test_selection_rectangle_and_menu(view):

    node = addNode(view, 0, 0)
    container = addContainer(view, [node])
    view.scene().clearSelection()
    view._showDeviceContextualMenu = MagicMock()
    rect = view.mapFromScene(node.sceneBoundingRect()).boundingRect()
    drag(view, rect.topLeft(), rect.bottomRight(), QtCore.Qt.MouseButton.RightButton)
    assert view.scene().selectedItems() == [container]
    menu = QtWidgets.QMenu()
    view.populateDeviceContextualMenu(menu)
    texts = [action.text() for action in menu.actions()]
    for text in ("Create container", "Enter container", "Edit container", "Unpack container", "Duplicate", "Delete"):
        assert text in texts


@pytest.fixture
def summary(view):
    """
    Topology summary with the nodes PC1 to PC12.
    """

    nodes = [addNode(view, index * 100, 0) for index in range(12)]
    for index, node in enumerate(nodes, 1):
        node.node().id.return_value = index
        node.node().name.return_value = "PC{}".format(index)
        node.node().links.return_value = []
    view._topology.getNode.side_effect = lambda node_id: nodes[node_id - 1].node()
    with patch("gns3.topology_summary_view.Topology.instance", return_value=view._topology), \
            patch("gns3.main_window.MainWindow.instance", return_value=view._main_window):
        tree = TopologySummaryView(None)
        tree.resize(250, 120)
        tree.show()
        for index in range(1, 13):
            tree._nodeAddedSlot(index)
        inner = addContainer(view, nodes[:1], "Inner")
        outer = addContainer(view, [inner, nodes[1]], "Outer")
        tree.refreshContainers()
        yield tree, nodes, inner, outer
    tree.deleteLater()


def row(tree, name):
    return tree.findItems(name, QtCore.Qt.MatchFlag.MatchRecursive | QtCore.Qt.MatchFlag.MatchExactly)[0]


def test_summary_content(view, summary):

    tree, nodes, inner, outer = summary
    assert [tree.topLevelItem(index).text(0) for index in range(tree.topLevelItemCount())] == ["Outer"] + ["PC{}".format(index) for index in range(3, 13)]
    assert row(tree, "PC1").parent() is row(tree, "Inner") and row(tree, "Inner").parent() is row(tree, "Outer")

    # what the user has collapsed and the scroll position are kept
    row(tree, "Inner").setExpanded(False)
    tree.setCurrentItem(row(tree, "Outer"))
    tree.verticalScrollBar().setValue(4)
    tree.refreshContainers()
    addContainer(view, [nodes[5]], "Test")
    tree.refreshContainers()
    assert [row(tree, name).isExpanded() for name in ("Inner", "Outer", "Test")] == [False, True, True]
    assert tree.verticalScrollBar().value() == 4

    tree.show_only_devices_with_capture = True
    tree.refreshAllLinks()
    row(tree, "PC6").setHidden(False)
    tree.refreshContainerVisibility()
    assert [row(tree, name).isHidden() for name in ("Inner", "Outer", "Test")] == [True, True, False]


@pytest.mark.parametrize("action", ["cancel", "duplicate"])
def test_summary_without_the_removed_containers(view, summary, action):

    tree, nodes, inner, outer = summary
    # Topology.removeDrawing() emits containers_changed_signal
    view._topology.removeDrawing.side_effect = lambda drawing: tree.refreshContainers()
    nodes[5].setSelected(True)

    def edit(dialog):
        tree.refreshContainers()
        assert row(tree, "PC6").parent() is row(tree, "Container")
        return False

    if action == "cancel":
        with patch.object(ContainerDialog, "exec", edit):
            view.containers().createFromSelection()
        assert row(tree, "PC6").parent() is None
    else:
        # the server could not duplicate the nodes
        for node in nodes[:2]:
            node.node().duplicate.side_effect = lambda *args, callback: callback({}, error=True)
        with patch.object(QtWidgets.QMessageBox, "critical"):
            view.containers().duplicate([outer])
    assert view._topology.removeDrawing.called
    assert set(tree._container_items) == {inner, outer}


def test_summary_selection(view, summary):

    tree, nodes, inner, outer = summary
    tree.setCurrentItem(row(tree, "PC1"))
    assert view.scene().selectedItems() == [nodes[0]] and view.containers().editing() is inner
    tree.setCurrentItem(row(tree, "Outer"))
    assert view.scene().selectedItems() == [outer] and view.containers().editing() is None
    tree.setCurrentItem(row(tree, "Inner"))
    # still selected after a click
    view.containers().updateSelection()
    assert view.scene().selectedItems() == [inner]


def test_summary_delete(view, summary):

    tree, nodes, inner, outer = summary
    tree.setCurrentItem(row(tree, "Inner"))
    view.containers().leave()
    view.scene().clearSelection()
    nodes[5].setSelected(True)
    with patch("gns3.graphics_view.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.StandardButton.Yes):
        QTest.keyClick(tree, QtCore.Qt.Key.Key_Delete)
    assert nodes[0].node().delete.called and inner.scene() is None
    assert outer.scene() and not nodes[1].node().delete.called and not nodes[5].node().delete.called
    tree.setCurrentItem(None)
    QTest.keyClick(tree, QtCore.Qt.Key.Key_Delete)
