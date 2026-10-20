from unittest.mock import patch
import pytest
from PyQt6.QtTest import QTest
from gns3.qt import QtCore, QtGui, QtWidgets
from gns3.items.shape_item import ShapeItem
from canvas_fixtures import canvas, drawing


@pytest.mark.parametrize('kind', ['rect', 'ellipse'])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('accept', [False, True])
def test_shape_drag_preview_and_properties_transaction(canvas, kind, reverse, accept):
    canvas._adding_rectangle = kind == 'rect'
    canvas._adding_ellipse = kind == 'ellipse'
    a, b = QtCore.QPoint(180, 150), QtCore.QPoint(420, 330)
    if reverse:
        a, b = b, a
    expected = QtCore.QRectF(canvas.mapToScene(a), canvas.mapToScene(b)).normalized()
    result = QtWidgets.QDialog.DialogCode.Accepted if accept else QtWidgets.QDialog.DialogCode.Rejected
    with patch('gns3.graphics_view.StyleEditorDialog.exec', return_value=result) as dialog:
        QTest.mousePress(canvas.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=a)
        QTest.mouseMove(canvas.viewport(), b)
        assert canvas._shape_preview.rect() == expected
        assert not any(isinstance(item, ShapeItem) for item in canvas.scene().items())
        dialog.assert_not_called()
        QTest.mouseRelease(canvas.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=b)
        dialog.assert_called_once()
    assert canvas._shape_preview is None
    items = [item for item in canvas.scene().items() if isinstance(item, ShapeItem)]
    assert len(items) == int(accept)
    if accept:
        assert items[0].scenePos() == expected.topLeft()
        assert items[0].rect().size() == expected.size()


def test_shape_escape_and_large_style_dimensions(canvas):
    from gns3.dialogs.style_editor_dialog import StyleEditorDialog
    canvas._adding_rectangle = True
    QTest.mousePress(canvas.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(100, 100))
    QTest.keyClick(canvas, QtCore.Qt.Key.Key_Escape)
    assert canvas._shape_preview is None
    item = drawing(canvas)
    dialog = StyleEditorDialog(canvas, [item])
    dialog.uiWidthSpinBox.setValue(25000)
    dialog.uiHeightSpinBox.setValue(15000)
    dialog.accept()
    assert item.rect().size() == QtCore.QSizeF(25000, 15000)


def test_shape_draft_cancels_on_focus_loss(canvas):
    canvas._adding_rectangle = True
    QTest.mousePress(canvas.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(100, 100))
    canvas.focusOutEvent(QtGui.QFocusEvent(QtCore.QEvent.Type.FocusOut))
    assert canvas._shape_preview is None


def test_shape_dimensions_and_zero_width_border(canvas):
    from gns3.dialogs.style_editor_dialog import StyleEditorDialog
    item = drawing(canvas)
    dialog = StyleEditorDialog(canvas, [item])
    for field in (dialog.uiWidthSpinBox, dialog.uiHeightSpinBox):
        assert 'background-color: white' in field.styleSheet()
        assert 'color: black' in field.styleSheet()
    dialog.uiBorderWidthSpinBox.setValue(0)
    dialog.accept()
    assert item.pen().style() == QtCore.Qt.PenStyle.NoPen


@pytest.mark.parametrize('locked', [False, True])
@pytest.mark.parametrize('edge', ['top', 'left', 'right', 'bottom'])
def test_shape_resize_from_each_edge(canvas, edge, locked):
    shape = drawing(canvas)
    shape.setLocked(locked)
    old_rect, old_pos = QtCore.QRectF(shape.rect()), shape.scenePos()
    point = {'top': QtCore.QPointF(old_rect.center().x(), 1),
             'left': QtCore.QPointF(1, old_rect.center().y()),
             'right': QtCore.QPointF(old_rect.right() - 1, old_rect.center().y()),
             'bottom': QtCore.QPointF(old_rect.center().x(), old_rect.bottom() - 1)}[edge]
    start = canvas.mapFromScene(shape.mapToScene(point))
    end = start + QtCore.QPoint(10, 10)
    QTest.mousePress(canvas.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(canvas.viewport(), end)
    QTest.mouseRelease(canvas.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=end)
    if locked:
        assert shape.rect() == old_rect and shape.scenePos() == old_pos
        return
    width = {'left': -10, 'right': 10}.get(edge, 0)
    height = {'top': -10, 'bottom': 10}.get(edge, 0)
    assert abs(shape.rect().width() - old_rect.width() - width) < 2
    assert abs(shape.rect().height() - old_rect.height() - height) < 2


@pytest.mark.parametrize('kind', ['line', 'rect', 'ellipse'])
@pytest.mark.parametrize('alpha', [0, 1, 15, 16, 128, 255])
def test_border_color_alpha_survives_svg(canvas, kind, alpha):
    item = canvas.createDrawingItem(kind, 0, 0, 0, create=False)
    color = QtGui.QColor(18, 52, 86, alpha)
    item.setPen(QtGui.QPen(color, 4))
    assert type(item)(svg=item.toSvg()).pen().color().rgba() == color.rgba()


@pytest.mark.parametrize('zoom', [.2, 1, 5])
def test_line_endpoint_handle_keeps_its_size_at_each_zoom(canvas, zoom):
    canvas.window().resize(900, 700)
    canvas.window().show()
    canvas.resize(850, 650)
    canvas.setSceneRect(-500, -500, 1000, 1000)
    canvas._main_window.uiShowGridAction.isChecked.return_value = False
    canvas.setBackgroundBrush(QtGui.QColor('#303030'))
    line = canvas.createDrawingItem('line', 0, 0, 0, create=False)
    line.setLine(0, 0, 100, 0)
    line.setSelected(True)
    canvas.scale(zoom, zoom)
    canvas.centerOn(50, 0)
    QTest.qWait(20)
    center = canvas.mapFromScene(line.mapToScene(line.line().p2()))
    image = canvas.viewport().grab().toImage()
    white = sum(all(channel > 220 for channel in image.pixelColor(center.x(), y).getRgb()[:3])
                for y in range(center.y() - 25, center.y() + 26))
    assert 3 <= white <= 10
    assert canvas._lines.endpointAt(canvas.mapToScene(center + QtCore.QPoint(3, 0))) == (line, 1)
