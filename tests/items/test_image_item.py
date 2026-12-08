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

import gc
import weakref
import pytest
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock, patch

from PyQt6.QtTest import QTest

from gns3.dialogs.image_properties_dialog import ImagePropertiesDialog
from gns3.graphics_view import GraphicsView
from gns3.items.image_item import ImageItem
from gns3.qt import QtGui, QtCore, QtWidgets


@pytest.fixture
def image(project, controller):
    path = "resources/images/gns3_icon_128x128.png"
    return ImageItem(image_path=path, project=project)


def test_toSvg(image):
    svg = ET.fromstring(image.toSvg())
    assert float(svg.get("width")) ==  128.0
    assert float(svg.get("height")) ==  128.0


def test_fromSvg(image, project):
    image2 = ImageItem(svg=image.toSvg(), project=project)
    assert image2.toSvg() == image.toSvg()


def test_json(image):
    image._hash_svg = None
    assert "svg" in  image.__json__()
    # If we call the function twice and the svg didn't change we don't send the modification
    assert "svg" not in  image.__json__()


LEFT = QtCore.Qt.MouseButton.LeftButton
SHIFT = QtCore.Qt.KeyboardModifier.ShiftModifier
SVG_NS = "{http://www.w3.org/2000/svg}"


@pytest.fixture
def canvas(main_window):

    main_window.uiSnapToGridAction.isChecked.return_value = False
    window = QtWidgets.QMainWindow()
    window.setCentralWidget(QtWidgets.QWidget(window))
    view = GraphicsView(window.centralWidget())
    view._main_window = main_window
    view._topology = MagicMock()
    view._topology.project.return_value = None
    main_window.uiGraphicsView = view
    view.resize(800, 600)
    view.show()
    yield view
    window.close()


@pytest.fixture
def resizable_image(canvas, tmp_path):

    path = str(tmp_path / "image.png")
    picture = QtGui.QImage(100, 50, QtGui.QImage.Format.Format_ARGB32)
    picture.fill(QtGui.QColor("green"))
    picture.save(path)
    image = ImageItem(image_path=path, pos=QtCore.QPointF(100, 100))
    canvas.scene().addItem(image)
    image.setSelected(True)
    return image


def point(image, where):
    """
    Returns a scene point just inside an edge ("l", "t"...) or a corner ("tl", "br"...).
    """

    rect = image.boundingRect().adjusted(2, 2, -2, -2)
    x = rect.left() if "l" in where else rect.right() if "r" in where else rect.center().x()
    y = rect.top() if "t" in where else rect.bottom() if "b" in where else rect.center().y()
    return image.mapToScene(QtCore.QPointF(x, y))


def corner(image, where):
    """
    Returns the exact scene position of a corner.
    """

    rect = image.boundingRect()
    return image.mapToScene(QtCore.QPointF(rect.left() if "l" in where else rect.right(),
                                           rect.top() if "t" in where else rect.bottom()))


def press_and_move(canvas, start, end):
    QTest.mousePress(canvas.viewport(), LEFT, pos=canvas.mapFromScene(start))
    QTest.mouseMove(canvas.viewport(), canvas.mapFromScene(end))


def drag(canvas, start, end):
    press_and_move(canvas, start, end)
    QTest.mouseRelease(canvas.viewport(), LEFT, pos=canvas.mapFromScene(end))


def shift_mouse(canvas, event_type, position):
    """
    Sends a left button event with Shift held. QTest.mouseMove has no modifiers,
    and QTest adds the buttons that other tests have not released.
    """

    position = QtCore.QPointF(canvas.mapFromScene(position))
    moving = event_type == QtCore.QEvent.Type.MouseMove
    released = event_type == QtCore.QEvent.Type.MouseButtonRelease
    event = QtGui.QMouseEvent(event_type, position, canvas.viewport().mapToGlobal(position),
                              QtCore.Qt.MouseButton.NoButton if moving else LEFT,
                              QtCore.Qt.MouseButton.NoButton if released else LEFT, SHIFT)
    QtWidgets.QApplication.sendEvent(canvas.viewport(), event)


def shift_drag(canvas, start, end):
    shift_mouse(canvas, QtCore.QEvent.Type.MouseButtonPress, start)
    shift_mouse(canvas, QtCore.QEvent.Type.MouseMove, end)
    shift_mouse(canvas, QtCore.QEvent.Type.MouseButtonRelease, end)


def size(image):
    return image.boundingRect().size()


@pytest.mark.parametrize("accepted", [False, True])
def test_insert_asks_for_the_size(canvas, resizable_image, accepted):

    path = resizable_image._image_path
    with patch("gns3.graphics_view.ImagePropertiesDialog") as dialog, patch.object(ImageItem, "create"):
        dialog.return_value.exec.return_value = accepted
        dialog.return_value.dimensions.return_value = (400, 200)
        canvas.addImage(path)
    assert dialog.call_args[0][1:] == (100, 50)
    images = [item for item in canvas.scene().items() if isinstance(item, ImageItem)]
    assert len(images) == 1 + accepted
    if accepted:
        inserted = next(image for image in images if image is not resizable_image)
        assert size(inserted) == QtCore.QSizeF(400, 200)
        assert inserted.mapToScene(inserted.boundingRect().center()) == QtCore.QPointF(0, 0)


def test_image_never_resized_keeps_the_same_svg(resizable_image):

    svg = resizable_image.toSvg()
    assert ET.fromstring(svg).get("viewBox") is None
    assert ImageItem(svg=svg).toSvg() == svg


@pytest.mark.parametrize("where", ["tl", "tr", "bl", "br"])
@pytest.mark.parametrize("shift", [True, False])
def test_corner_resize_keeps_the_opposite_corner(canvas, resizable_image, where, shift):

    opposite = {"tl": "br", "tr": "bl", "bl": "tr", "br": "tl"}[where]
    fixed = corner(resizable_image, opposite)
    start = point(resizable_image, where)
    end = start + QtCore.QPointF(-40 if "l" in where else 40, -30 if "t" in where else 30)
    (shift_drag if shift else drag)(canvas, start, end)
    if shift:
        assert size(resizable_image).width() / size(resizable_image).height() == pytest.approx(2)
    else:
        assert size(resizable_image) == QtCore.QSizeF(140, 80)
    assert (corner(resizable_image, opposite) - fixed).manhattanLength() < 1


@pytest.mark.parametrize("edge, shift, expected", [
    ("r", False, (120, 50)),
    ("b", False, (100, 70)),
    ("r", True, (120, 60)),
])
def test_edge_resize(canvas, resizable_image, edge, shift, expected):

    start = point(resizable_image, edge)
    end = start + QtCore.QPointF(20 if edge == "r" else 0, 20 if edge == "b" else 0)
    (shift_drag if shift else drag)(canvas, start, end)
    assert size(resizable_image) == QtCore.QSizeF(*expected)


def test_resize_is_previewed_and_saved_on_release(canvas, resizable_image):

    resizable_image.setRotation(15)
    start = point(resizable_image, "br")
    with patch.object(resizable_image, "fromSvg", wraps=resizable_image.fromSvg) as rebuild, \
            patch.object(resizable_image, "updateDrawing") as update:
        press_and_move(canvas, start, start + QtCore.QPointF(30, 20))
        assert not rebuild.called and not update.called
        QTest.mouseRelease(canvas.viewport(), LEFT, pos=canvas.mapFromScene(start + QtCore.QPointF(30, 20)))
    rebuild.assert_called_once()
    update.assert_called_once()
    assert size(resizable_image).width() > 100
    assert resizable_image.transform().isIdentity()
    assert resizable_image.rotation() == 15


def test_unselected_or_locked_image_is_moved_not_resized(canvas, resizable_image):

    resizable_image.setSelected(False)
    start = point(resizable_image, "br")
    drag(canvas, start, start + QtCore.QPointF(30, 20))
    assert size(resizable_image) == QtCore.QSizeF(100, 50)
    assert resizable_image.pos() == QtCore.QPointF(130, 120)
    assert resizable_image.isSelected()
    resizable_image.setLocked(True)
    assert resizable_image.resizeEdgeAt(QtCore.QPointF(1, 1)) is None


def test_resize_cursor_does_not_replace_the_view_cursor(canvas, resizable_image):

    canvas.setCursor(QtCore.Qt.CursorShape.IBeamCursor)
    for where, shape in (("br", QtCore.Qt.CursorShape.SizeFDiagCursor), ("", None)):
        position = QtCore.QPointF(canvas.mapFromScene(point(resizable_image, where)))
        event = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, position, canvas.viewport().mapToGlobal(position),
                                  QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.NoButton,
                                  QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(canvas.viewport(), event)
        if shape:
            assert resizable_image.cursor().shape() == shape
        else:
            assert not resizable_image.hasCursor()
    assert canvas.cursor().shape() == QtCore.Qt.CursorShape.IBeamCursor


def test_repeated_small_resizes_do_not_drift(canvas, resizable_image):

    fixed = corner(resizable_image, "br")
    with patch.object(resizable_image, "updateDrawing"):
        for _ in range(10):
            start = point(resizable_image, "tl")
            drag(canvas, start, start + QtCore.QPointF(-3, -1))
    assert (corner(resizable_image, "br") - fixed).manhattanLength() < 1


def test_server_reply_does_not_snap_a_resized_image(canvas, resizable_image):

    canvas._main_window.uiSnapToGridAction.isChecked.return_value = True
    # rotated, so the new position is not on whole pixels and the reply moves the image
    resizable_image.setRotation(15)
    fixed = corner(resizable_image, "br")
    start = point(resizable_image, "tl")
    with patch.object(resizable_image, "updateDrawing"):
        drag(canvas, start, start + QtCore.QPointF(-37, -18))
    sent = resizable_image.__json__()
    resizable_image.updateDrawingCallback({"x": sent["x"], "y": sent["y"], "z": 1, "locked": False, "rotation": 15})
    assert (corner(resizable_image, "br") - fixed).manhattanLength() < 2


def test_server_reply_during_a_resize_is_ignored(canvas, resizable_image):

    before = resizable_image.__json__()
    start = point(resizable_image, "tl")
    end = start + QtCore.QPointF(-40, -20)
    with patch.object(resizable_image, "updateDrawing"):
        press_and_move(canvas, start, end)
        resizable_image.updateDrawingCallback({"x": before["x"], "y": before["y"], "z": 1, "locked": False, "rotation": 0})
        QTest.mouseRelease(canvas.viewport(), LEFT, pos=canvas.mapFromScene(end))
    assert size(resizable_image) == QtCore.QSizeF(140, 70)
    assert resizable_image.pos() == QtCore.QPointF(60, 80)


@pytest.mark.parametrize("cancel", ["escape", "ungrab"])
def test_cancelled_resize_restores_the_image(canvas, resizable_image, cancel):

    start = point(resizable_image, "tl")
    with patch.object(resizable_image, "updateDrawing") as update:
        press_and_move(canvas, start, start + QtCore.QPointF(-40, -20))
        if cancel == "escape":
            QTest.keyClick(canvas.viewport(), QtCore.Qt.Key.Key_Escape)
            # the rest of the drag neither resizes nor moves the image
            drag_end = start + QtCore.QPointF(-60, -30)
            QTest.mouseMove(canvas.viewport(), canvas.mapFromScene(drag_end))
            QTest.mouseRelease(canvas.viewport(), LEFT, pos=canvas.mapFromScene(drag_end))
        else:
            # e.g. a dialog takes the mouse before the button is released
            resizable_image.ungrabMouse()
    assert not update.called
    assert resizable_image.transform().isIdentity()
    assert resizable_image.pos() == QtCore.QPointF(100, 100)
    assert size(resizable_image) == QtCore.QSizeF(100, 50)


@pytest.mark.parametrize("mode", ["hand", "selection"])
def test_shift_before_the_drag_keeps_the_aspect_ratio(canvas, resizable_image, mode):

    canvas.setNavigationMode(mode)
    start = point(resizable_image, "r")
    shift_drag(canvas, start, start + QtCore.QPointF(20, 0))
    assert size(resizable_image) == QtCore.QSizeF(120, 60)
    # only while Shift is held
    start = point(resizable_image, "r")
    drag(canvas, start, start + QtCore.QPointF(20, 0))
    assert size(resizable_image) == QtCore.QSizeF(140, 60)


@pytest.mark.parametrize("rotation", [0, 30])
@pytest.mark.parametrize("where, opposite", [("tl", "br"), ("br", "tl"), ("r", "tl"), ("l", "br"), ("t", "br")])
def test_shift_does_not_resize_until_the_mouse_moves(canvas, resizable_image, where, opposite, rotation):

    resizable_image.setRotation(rotation)
    fixed = corner(resizable_image, opposite)
    start = point(resizable_image, where)
    end = start + QtCore.QPointF(-43 if "l" in where else 43, -31 if "t" in where else 17)
    press_and_move(canvas, start, end)
    before = resizable_image._resize_dimensions, resizable_image.sceneBoundingRect()
    assert before[0] != (100, 50)
    for _ in range(3):
        QTest.keyPress(canvas.viewport(), QtCore.Qt.Key.Key_Shift)
        # a mouse event at the same position does not resize either
        shift_mouse(canvas, QtCore.QEvent.Type.MouseMove, end)
        assert (resizable_image._resize_dimensions, resizable_image.sceneBoundingRect()) == before
        QTest.keyRelease(canvas.viewport(), QtCore.Qt.Key.Key_Shift)
        QTest.mouseMove(canvas.viewport(), canvas.mapFromScene(end))
        assert (resizable_image._resize_dimensions, resizable_image.sceneBoundingRect()) == before
    QTest.mouseRelease(canvas.viewport(), LEFT, pos=canvas.mapFromScene(end))
    assert size(resizable_image) == QtCore.QSizeF(*before[0])
    assert (corner(resizable_image, opposite) - fixed).manhattanLength() < 1


def test_shift_during_the_drag_continues_from_the_current_size(canvas, resizable_image):

    fixed = corner(resizable_image, "tl")
    start = point(resizable_image, "r")
    press_and_move(canvas, start, start + QtCore.QPointF(100, 0))
    assert resizable_image._resize_dimensions == (200, 50)
    shift_mouse(canvas, QtCore.QEvent.Type.MouseMove, start + QtCore.QPointF(140, 0))
    assert resizable_image._resize_dimensions == (240, 60)
    end = start + QtCore.QPointF(150, 0)
    QTest.mouseMove(canvas.viewport(), canvas.mapFromScene(end))
    QTest.mouseRelease(canvas.viewport(), LEFT, pos=canvas.mapFromScene(end))
    assert size(resizable_image) == QtCore.QSizeF(250, 60)
    assert (corner(resizable_image, "tl") - fixed).manhattanLength() < 1


def test_shift_without_moving_does_not_resize(canvas, resizable_image):

    start = canvas.mapFromScene(point(resizable_image, "br"))
    with patch.object(resizable_image, "updateDrawing") as update:
        QTest.mousePress(canvas.viewport(), LEFT, pos=start)
        QTest.keyClick(canvas.viewport(), QtCore.Qt.Key.Key_Shift)
        QTest.mouseRelease(canvas.viewport(), LEFT, pos=start)
    assert not update.called
    assert size(resizable_image) == QtCore.QSizeF(100, 50)


def test_shift_after_escape_does_not_resize(canvas, resizable_image):

    start = point(resizable_image, "tl")
    end = start + QtCore.QPointF(-40, 0)
    press_and_move(canvas, start, end)
    QTest.keyClick(canvas.viewport(), QtCore.Qt.Key.Key_Escape)
    QTest.keyPress(canvas.viewport(), QtCore.Qt.Key.Key_Shift)
    shift_mouse(canvas, QtCore.QEvent.Type.MouseMove, end)
    shift_mouse(canvas, QtCore.QEvent.Type.MouseButtonRelease, end)
    assert size(resizable_image) == QtCore.QSizeF(100, 50)
    assert resizable_image.pos() == QtCore.QPointF(100, 100)


@pytest.mark.parametrize("case", ["middle", "unselected", "locked", "adding note"])
def test_shift_still_drags_the_view_elsewhere(canvas, resizable_image, case):

    where = "" if case == "middle" else "br"
    if case == "unselected":
        resizable_image.setSelected(False)
    elif case == "locked":
        resizable_image.setLocked(True)
    elif case == "adding note":
        canvas._adding_note = True
    start = point(resizable_image, where)
    shift_mouse(canvas, QtCore.QEvent.Type.MouseButtonPress, start)
    assert canvas._dragging
    shift_mouse(canvas, QtCore.QEvent.Type.MouseButtonRelease, start)
    assert not canvas._dragging
    assert size(resizable_image) == QtCore.QSizeF(100, 50)


@pytest.mark.parametrize("button", [QtCore.Qt.MouseButton.MiddleButton, QtCore.Qt.MouseButton.BackButton])
def test_another_button_does_not_end_the_resize(canvas, resizable_image, button):

    start = point(resizable_image, "br")
    end = start + QtCore.QPointF(40, 20)
    press_and_move(canvas, start, end)
    QTest.mouseClick(canvas.viewport(), button, pos=canvas.mapFromScene(end))
    assert resizable_image._resize_dimensions == (140, 70)
    QTest.mouseRelease(canvas.viewport(), LEFT, pos=canvas.mapFromScene(end))
    assert size(resizable_image) == QtCore.QSizeF(140, 70)
    assert resizable_image.pos() == QtCore.QPointF(100, 100)
    assert resizable_image.transform().isIdentity()


def test_drawing_keys_are_ignored_during_a_resize(canvas, resizable_image):

    start = point(resizable_image, "tl")
    press_and_move(canvas, start, start + QtCore.QPointF(-40, -20))
    QTest.keyClick(canvas.viewport(), QtCore.Qt.Key.Key_P, QtCore.Qt.KeyboardModifier.AltModifier)
    assert resizable_image.rotation() == 0


def test_drawing_keys_and_saving_still_work(canvas, resizable_image):

    resizable_image.setFocus()
    QTest.keyClick(canvas.viewport(), QtCore.Qt.Key.Key_P, QtCore.Qt.KeyboardModifier.AltModifier)
    assert resizable_image.rotation() == 359
    with patch.object(resizable_image, "updateDrawing") as update:
        resizable_image.setSelected(False)
    update.assert_called_once()


def test_size_survives_the_svg(project, resizable_image):

    resizable_image.setDimensions(300, 40)
    root = ET.fromstring(resizable_image.toSvg())
    # wrapped, otherwise the server extracts the image and loses the size
    assert not root.findall(SVG_NS + "image")
    assert len(root.findall(SVG_NS + "g/" + SVG_NS + "image")) == 1
    copy = ImageItem(svg=resizable_image.toSvg(), project=project)
    assert size(copy) == QtCore.QSizeF(300, 40)
    # resizing again scales the original pixels
    copy.setDimensions(50, 50)
    assert ET.fromstring(copy.toSvg()).get("viewBox") == "0 0 100 50"


@pytest.mark.parametrize("width, height", [(0, 10), (float("nan"), 10), (10, 1000001)])
def test_invalid_dimensions_are_rejected(resizable_image, width, height):

    with pytest.raises(ValueError):
        resizable_image.setDimensions(width, height)


def test_svg_that_is_not_valid_xml_is_shown_but_not_resized(canvas):

    # the "foo" prefix is not declared: Qt accepts it, ElementTree does not
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50" foo:bar="1"><rect width="100" height="50"/></svg>'
    image = ImageItem(svg=svg, pos=QtCore.QPointF(100, 100))
    canvas.scene().addItem(image)
    image.setSelected(True)
    start = point(image, "tl")
    with patch.object(image, "updateDrawing") as update:
        drag(canvas, start, start + QtCore.QPointF(-40, -20))
    assert not update.called
    assert size(image) == QtCore.QSizeF(100, 50)
    assert image.pos() == QtCore.QPointF(100, 100)
    assert image.transform().isIdentity()


def test_dialog_updates_the_other_field(canvas):

    dialog = ImagePropertiesDialog(canvas, 100, 50)
    dialog.uiWidthSpinBox.setValue(400)
    assert dialog.dimensions() == (400, 200)
    dialog.uiHeightSpinBox.setValue(1000000)
    assert dialog.dimensions() == (1000000, 1000000)
    dialog.uiWidthSpinBox.setValue(1)
    assert dialog.dimensions() == (1, 1)
    dialog.uiKeepAspectRatioCheckBox.setChecked(False)
    dialog.uiHeightSpinBox.setValue(350)
    assert dialog.dimensions() == (1, 350)


@pytest.mark.parametrize("field, text, expected", [
    ("uiWidthSpinBox", "1000", (1000, 562)),
    ("uiWidthSpinBox", "150", (150, 84)),
    ("uiHeightSpinBox", "1000", (1778, 1000)),
])
def test_dialog_does_not_change_the_field_being_typed(canvas, field, text, expected):

    dialog = ImagePropertiesDialog(canvas, 1920, 1080)
    spin_box = getattr(dialog, field)
    spin_box.selectAll()
    QTest.keyClicks(spin_box, text)
    assert dialog.dimensions() == expected


def insert_image(canvas, path, use_dialog):
    with patch.object(ImagePropertiesDialog, "exec", use_dialog), patch.object(ImageItem, "create"):
        canvas.addImage(path)


@pytest.mark.parametrize("snap", [False, True])
@pytest.mark.parametrize("accepted", [False, True])
def test_dialog_previews_the_image(canvas, resizable_image, accepted, snap):

    canvas._main_window.uiSnapToGridAction.isChecked.return_value = snap
    canvas.scene().removeItem(resizable_image)
    shown = []

    def use_dialog(dialog):
        image, = [item for item in canvas.scene().items() if isinstance(item, ImageItem)]
        shown.append(image.sceneBoundingRect())
        dialog.uiWidthSpinBox.setValue(400)
        shown.append(image.sceneBoundingRect())
        return accepted

    insert_image(canvas, resizable_image._image_path, use_dialog)
    assert [rect.size() for rect in shown] == [QtCore.QSizeF(100, 50), QtCore.QSizeF(400, 200)]
    images = [item for item in canvas.scene().items() if isinstance(item, ImageItem)]
    assert len(images) == accepted == canvas._topology.addDrawing.call_count
    if accepted:
        # the image does not move or change size when the dialog closes
        assert images[0].sceneBoundingRect() == shown[-1]
        assert size(images[0]) == QtCore.QSizeF(400, 200)
        assert images[0].transform().isIdentity()


def test_preview_is_visible_after_moving_the_view(canvas, resizable_image):

    canvas.scene().setSceneRect(-5000, -5000, 10000, 10000)
    canvas.centerOn(3000, 2000)
    insert_image(canvas, resizable_image._image_path, lambda dialog: True)
    image = canvas._topology.addDrawing.call_args[0][0]
    visible = canvas.mapToScene(canvas.viewport().rect()).boundingRect()
    assert visible.contains(image.sceneBoundingRect().center())
    assert (image.sceneBoundingRect().center() - visible.center()).manhattanLength() <= 2


def test_cancelled_image_is_released(canvas, resizable_image):

    references = []

    def use_dialog(dialog):
        image = next(item for item in canvas.scene().items() if isinstance(item, ImageItem) and item is not resizable_image)
        references.extend([weakref.ref(dialog), weakref.ref(image)])
        return False

    insert_image(canvas, resizable_image._image_path, use_dialog)
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete.value)
    gc.collect()
    assert [reference() for reference in references] == [None, None]


def test_inserted_image_is_on_whole_pixels(canvas, resizable_image):

    insert_image(canvas, resizable_image._image_path, lambda dialog: dialog.uiWidthSpinBox.setValue(151) or True)
    image = canvas._topology.addDrawing.call_args[0][0]
    data = image.__json__()
    assert image.pos() == QtCore.QPointF(data["x"], data["y"])


def test_project_closed_during_the_dialog(canvas, resizable_image):

    path = resizable_image._image_path

    def use_dialog(dialog):
        canvas.scene().clear()
        dialog.uiWidthSpinBox.setValue(400)
        return True

    insert_image(canvas, path, use_dialog)
    assert not canvas._topology.addDrawing.called


@pytest.mark.parametrize("new_size", [None, (300, 150)])
def test_dialog_option_does_not_change_the_image(canvas, resizable_image, new_size):

    def insert(keep_aspect_ratio):
        def accept(dialog):
            dialog.uiKeepAspectRatioCheckBox.setChecked(keep_aspect_ratio)
            if new_size:
                dialog.uiWidthSpinBox.setValue(new_size[0])
                dialog.uiHeightSpinBox.setValue(new_size[1])
            return True

        insert_image(canvas, resizable_image._image_path, accept)
        image = canvas._topology.addDrawing.call_args[0][0]
        image.setSelected(True)
        inserted = image.toSvg()
        start = point(image, "r")
        with patch.object(image, "updateDrawing"):
            drag(canvas, start, start + QtCore.QPointF(20, 0))
        result = inserted, image.toSvg(), size(image)
        canvas.scene().removeItem(image)
        return result

    canvas.scene().removeItem(resizable_image)
    width, height = new_size or (100, 50)
    assert insert(True) == insert(False)
    assert insert(True)[2] == QtCore.QSizeF(width + 20, height)
    if not new_size:
        assert insert(False)[0] == resizable_image.toSvg()
