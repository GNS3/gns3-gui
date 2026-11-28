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


def size(image):
    return image.boundingRect().size()


@pytest.mark.parametrize("accepted", [False, True])
def test_insert_asks_for_the_size(canvas, resizable_image, accepted):

    path = resizable_image._image_path
    with patch("gns3.graphics_view.ImagePropertiesDialog") as dialog, patch.object(ImageItem, "create"):
        dialog.return_value.exec.return_value = accepted
        dialog.return_value.dimensions.return_value = (400, 200)
        dialog.return_value.keepAspectRatio.return_value = True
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
@pytest.mark.parametrize("keep_aspect_ratio", [True, False])
def test_corner_resize_keeps_the_opposite_corner(canvas, resizable_image, where, keep_aspect_ratio):

    resizable_image.setKeepAspectRatio(keep_aspect_ratio)
    opposite = {"tl": "br", "tr": "bl", "bl": "tr", "br": "tl"}[where]
    fixed = corner(resizable_image, opposite)
    start = point(resizable_image, where)
    drag(canvas, start, start + QtCore.QPointF(-40 if "l" in where else 40, -30 if "t" in where else 30))
    if keep_aspect_ratio:
        assert size(resizable_image).width() / size(resizable_image).height() == pytest.approx(2)
    else:
        assert size(resizable_image) == QtCore.QSizeF(140, 80)
    assert (corner(resizable_image, opposite) - fixed).manhattanLength() < 1


@pytest.mark.parametrize("edge, keep_aspect_ratio, expected", [
    ("r", False, (120, 50)),
    ("b", False, (100, 70)),
    ("r", True, (120, 60)),
])
def test_edge_resize(canvas, resizable_image, edge, keep_aspect_ratio, expected):

    resizable_image.setKeepAspectRatio(keep_aspect_ratio)
    start = point(resizable_image, edge)
    drag(canvas, start, start + QtCore.QPointF(20 if edge == "r" else 0, 20 if edge == "b" else 0))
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


def test_drawing_keys_and_saving_still_work(canvas, resizable_image):

    resizable_image.setFocus()
    QTest.keyClick(canvas.viewport(), QtCore.Qt.Key.Key_P, QtCore.Qt.KeyboardModifier.AltModifier)
    assert resizable_image.rotation() == 359
    with patch.object(resizable_image, "updateDrawing") as update:
        resizable_image.setSelected(False)
    update.assert_called_once()


def test_size_survives_the_svg(project, resizable_image):

    resizable_image.setKeepAspectRatio(False)
    resizable_image.setDimensions(300, 40)
    root = ET.fromstring(resizable_image.toSvg())
    # wrapped, otherwise the server extracts the image and loses the size
    assert not root.findall(SVG_NS + "image")
    assert len(root.findall(SVG_NS + "g/" + SVG_NS + "image")) == 1
    copy = ImageItem(svg=resizable_image.toSvg(), project=project)
    assert size(copy) == QtCore.QSizeF(300, 40)
    assert copy.keepAspectRatio() is False
    # resizing again scales the original pixels
    copy.setDimensions(50, 50)
    assert ET.fromstring(copy.toSvg()).get("viewBox") == "0 0 100 50"


@pytest.mark.parametrize("width, height", [(0, 10), (float("nan"), 10), (10, 1000001)])
def test_invalid_dimensions_are_rejected(resizable_image, width, height):

    with pytest.raises(ValueError):
        resizable_image.setDimensions(width, height)


def test_unparsable_svg_is_still_shown(project):

    assert ImageItem(svg="<svg><rect></svg>", project=project).renderer() is not None


def test_dialog_keeps_the_ratio_inside_the_limits(canvas):

    dialog = ImagePropertiesDialog(canvas, 100, 50)
    dialog.uiWidthSpinBox.setValue(400)
    assert dialog.dimensions() == (400, 200)
    # the height cannot go below 1, so the width stops at 2
    dialog.uiWidthSpinBox.setValue(1)
    assert dialog.dimensions() == (2, 1)
    dialog.uiKeepAspectRatioCheckBox.setChecked(False)
    dialog.uiHeightSpinBox.setValue(350)
    assert dialog.dimensions() == (2, 350)
    assert dialog.keepAspectRatio() is False
