"""Drawing, resizing and styling rectangles, ellipses and lines, driven with real viewport mouse events."""

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtTest import QTest

from gns3.dialogs.style_editor_dialog import StyleEditorDialog
from gns3.dialogs.style_editor_dialog_link import StyleEditorDialogLink
from gns3.graphics_view import GraphicsView
from gns3.items.ellipse_item import EllipseItem
from gns3.items.line_item import LineItem
from gns3.items.rectangle_item import RectangleItem
from gns3.qt import QtCore, QtGui, QtWidgets

LEFT = QtCore.Qt.MouseButton.LeftButton
RIGHT = QtCore.Qt.MouseButton.RightButton
START = QtCore.QPoint(200, 150)
END = QtCore.QPoint(420, 330)
TOOLS = {"rect": ("addRectangle", RectangleItem), "ellipse": ("addEllipse", EllipseItem), "line": ("addLine", LineItem)}


@pytest.fixture
def canvas(main_window):

    main_window.uiSnapToGridAction.isChecked.return_value = False
    main_window.uiShowGridAction.isChecked.return_value = False
    window = QtWidgets.QMainWindow()
    window.setCentralWidget(QtWidgets.QWidget(window))
    for name in ("uiAddNoteAction", "uiAddLinkAction", "uiDrawRectangleAction", "uiDrawEllipseAction", "uiDrawLineAction"):
        action = QtGui.QAction(window)
        action.setCheckable(True)
        setattr(main_window, name, action)
    view = GraphicsView(window.centralWidget())
    view._main_window = main_window
    view._topology = MagicMock()
    view.toggleUiDeviceMenu = MagicMock()
    main_window.uiGraphicsView = view
    main_window.uiAddLinkAction.triggered.connect(view.addingLinkSlot)
    view.resize(800, 600)
    window.resize(800, 600)
    window.show()
    yield view
    window.close()


def drawings(view):
    return [item for item in view.scene().items() if isinstance(item, (RectangleItem, EllipseItem, LineItem))]


def move(view, position):
    """
    Moves the mouse without a button, QTest.mouseMove depends on the real cursor.
    """

    event = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, QtCore.QPointF(position),
                              QtCore.QPointF(view.viewport().mapToGlobal(position)), QtCore.Qt.MouseButton.NoButton,
                              QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.NoModifier)
    QtWidgets.QApplication.sendEvent(view.viewport(), event)


def drag(view, start, end):
    QTest.mousePress(view.viewport(), LEFT, pos=start)
    QTest.mouseMove(view.viewport(), end)
    QTest.mouseRelease(view.viewport(), LEFT, pos=end)


def two_clicks(view, start, end):
    QTest.mouseClick(view.viewport(), LEFT, pos=start)
    move(view, end)
    QTest.mouseClick(view.viewport(), LEFT, pos=end)


def ends(item):
    """
    Returns the scene positions of the two opposite corners, or ends of a line.
    """

    shape = item.line() if isinstance(item, LineItem) else QtCore.QLineF(item.rect().topLeft(), item.rect().bottomRight())
    return item.mapToScene(shape.p1()), item.mapToScene(shape.p2())


def draw(view, kind, accept=True, gesture=drag, start=START, end=END):
    with patch.object(StyleEditorDialog, "exec", return_value=accept) as dialog:
        getattr(view, TOOLS[kind][0])(True)
        gesture(view, start, end)
    return dialog


def add(view, kind, **kwargs):
    """
    Adds a 200x100 item, its first corner is in the middle of the scene.
    """

    item = view.createDrawingItem(kind, 0, 0, 1, create=False, **kwargs)
    if kind == "line":
        item.setLine(0, 0, 200, 100)
    else:
        item.setWidthAndHeight(200, 100)
    item.updateDrawing = MagicMock()
    item.setSelected(True)
    return item


@pytest.mark.parametrize("kind", TOOLS)
@pytest.mark.parametrize("gesture", [drag, two_clicks])
@pytest.mark.parametrize("zoom", [0.5, 1, 1.7])
def test_draw(canvas, kind, gesture, zoom):
    canvas.scale(zoom, zoom)
    draw(canvas, kind, gesture=gesture).assert_called_once()
    item, = drawings(canvas)
    assert isinstance(item, TOOLS[kind][1])
    for point, position in zip(ends(item), (START, END)):
        expected = canvas.mapToScene(position)
        # whole pixels, as they are saved
        assert point == QtCore.QPointF(round(expected.x()), round(expected.y()))
    canvas._topology.project().post.assert_called_once()
    canvas._topology.project().put.assert_not_called()
    assert not canvas._isDrawing() and canvas._drawing_preview is None


@pytest.mark.parametrize("kind", TOOLS)
def test_draw_backwards(canvas, kind):
    draw(canvas, kind, start=END, end=START)
    points = set((point.x(), point.y()) for point in ends(drawings(canvas)[0]))
    assert points == set((canvas.mapToScene(p).x(), canvas.mapToScene(p).y()) for p in (START, END))


@pytest.mark.parametrize("kind", TOOLS)
def test_draw_on_the_grid(canvas, kind):
    canvas._main_window.uiSnapToGridAction.isChecked.return_value = True
    draw(canvas, kind)
    for point in ends(drawings(canvas)[0]):
        assert point.x() % canvas.drawingGridSize() == 0 and point.y() % canvas.drawingGridSize() == 0


@pytest.mark.parametrize("kind", TOOLS)
def test_cancel_the_style_of_a_new_drawing(canvas, kind):
    draw(canvas, kind, accept=False).assert_called_once()
    assert not drawings(canvas)
    canvas._topology.removeDrawing.assert_called_once()
    assert not canvas._topology.project().mock_calls


@pytest.mark.parametrize("kind", TOOLS)
def test_project_closed_while_choosing_the_style(canvas, kind):

    def close_project(dialog):
        canvas.scene().clear()
        dialog.uiBorderWidthSpinBox.setValue(9)
        dialog.reject()
        return dialog.result()

    getattr(canvas, TOOLS[kind][0])(True)
    with patch.object(StyleEditorDialog, "exec", new=close_project):
        drag(canvas, START, END)
    assert not canvas._topology.project().mock_calls


@pytest.mark.parametrize("kind", TOOLS)
@pytest.mark.parametrize("cancel", ["escape", "right", "focus", "tool", "note", "link", "reset"])
def test_cancel_drawing(canvas, kind, cancel):
    getattr(canvas, TOOLS[kind][0])(True)
    QTest.mouseClick(canvas.viewport(), LEFT, pos=START)
    assert canvas._drawing_preview is not None
    if cancel == "escape":
        QTest.keyClick(canvas, QtCore.Qt.Key.Key_Escape)
    elif cancel == "right":
        QTest.mouseClick(canvas.viewport(), RIGHT, pos=END)
    elif cancel == "focus":
        canvas.focusOutEvent(QtGui.QFocusEvent(QtCore.QEvent.Type.FocusOut))
    elif cancel == "tool":
        getattr(canvas, TOOLS[kind][0])(False)
    elif cancel == "note":
        canvas.addNote(True)
        assert canvas._adding_note
    elif cancel == "link":
        canvas._main_window.uiAddLinkAction.trigger()
        assert canvas._adding_link
    else:
        canvas.reset()
    assert canvas._drawing_preview is None and not canvas._isDrawing()
    assert not canvas.scene().items()
    for action in ("uiDrawRectangleAction", "uiDrawEllipseAction", "uiDrawLineAction"):
        assert not getattr(canvas._main_window, action).isChecked()


def test_escape_before_the_first_click(canvas):
    canvas.addRectangle(True)
    QTest.keyClick(canvas, QtCore.Qt.Key.Key_Escape)
    assert not canvas._isDrawing()


def test_drawing_cancels_adding_a_link(canvas):
    canvas._main_window.uiAddLinkAction.trigger()
    canvas.addRectangle(True)
    assert not canvas._adding_link and not canvas._main_window.uiAddLinkAction.isChecked()
    canvas.addEllipse(True)
    assert canvas._adding_ellipse and not canvas._adding_rectangle
    assert canvas._main_window.uiDrawEllipseAction.isChecked() and not canvas._main_window.uiDrawRectangleAction.isChecked()


def test_fast_second_click(canvas):
    canvas.addLine(True)
    QTest.mouseClick(canvas.viewport(), LEFT, pos=START)
    with patch.object(StyleEditorDialog, "exec", return_value=True):
        QTest.mouseDClick(canvas.viewport(), LEFT, pos=START + QtCore.QPoint(8, 8))
        QTest.mouseRelease(canvas.viewport(), LEFT, pos=START + QtCore.QPoint(8, 8))
    assert len(drawings(canvas)) == 1


@pytest.mark.parametrize("kind", ["rect", "ellipse"])
@pytest.mark.parametrize("rotation", [0, 90])
@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("edge, size", [("left", (190, 100)), ("right", (210, 100)), ("top", (200, 90)), ("bottom", (200, 110))])
def test_resize_shape(canvas, kind, rotation, locked, edge, size):
    item = add(canvas, kind)
    item.setRotation(rotation)
    item.setLocked(locked)
    rect = item.rect()
    grabbed = {"left": QtCore.QPointF(1, 50), "right": QtCore.QPointF(199, 50),
               "top": QtCore.QPointF(100, 1), "bottom": QtCore.QPointF(100, 99)}[edge]
    if kind == "ellipse":
        # the corners are not part of an ellipse
        grabbed += {"left": QtCore.QPointF(1, 0), "right": QtCore.QPointF(-1, 0),
                    "top": QtCore.QPointF(0, 1), "bottom": QtCore.QPointF(0, -1)}[edge]
    opposite = {"left": rect.bottomRight(), "top": rect.bottomRight()}.get(edge, rect.topLeft())
    fixed = item.mapToScene(opposite)
    drag(canvas, canvas.mapFromScene(item.mapToScene(grabbed)), canvas.mapFromScene(item.mapToScene(grabbed + QtCore.QPointF(10, 10))))
    if locked:
        assert item.rect() == rect and item.pos() == QtCore.QPointF()
        item.updateDrawing.assert_not_called()
        return
    assert (item.rect().width(), item.rect().height()) == size
    opposite = {"left": item.rect().bottomRight(), "top": item.rect().bottomRight()}.get(edge, item.rect().topLeft())
    assert (item.mapToScene(opposite) - fixed).manhattanLength() < 1e-6
    item.updateDrawing.assert_called_once()


@pytest.mark.parametrize("zoom", [0.2, 1, 3])
@pytest.mark.parametrize("rotation", [0, 90])
@pytest.mark.parametrize("end", [0, 1])
def test_resize_line(canvas, zoom, rotation, end):
    item = add(canvas, "line")
    item.setRotation(rotation)
    canvas.scale(zoom, zoom)
    canvas.centerOn(item)
    before = ends(item)
    start = canvas.mapFromScene(before[end])
    target = start + QtCore.QPoint(30, -12)
    drag(canvas, start, target)
    after = ends(item)
    assert after[1 - end] == before[1 - end]
    assert (after[end] - canvas.mapToScene(target)).manhattanLength() <= 1.01
    item.updateDrawing.assert_called_once()


@pytest.mark.parametrize("kind", ["rect", "line"])
def test_other_button_while_resizing(canvas, kind):
    item = add(canvas, kind)
    start = canvas.mapFromScene(ends(item)[1]) - QtCore.QPoint(2, 2)
    QTest.mousePress(canvas.viewport(), LEFT, pos=start)
    QTest.mouseMove(canvas.viewport(), start + QtCore.QPoint(20, 0))
    QTest.mousePress(canvas.viewport(), QtCore.Qt.MouseButton.BackButton, pos=start + QtCore.QPoint(20, 0))
    QTest.mouseRelease(canvas.viewport(), QtCore.Qt.MouseButton.BackButton, pos=start + QtCore.QPoint(20, 0))
    item.updateDrawing.assert_not_called()
    QTest.mouseMove(canvas.viewport(), start + QtCore.QPoint(40, 0))
    QTest.mouseRelease(canvas.viewport(), LEFT, pos=start + QtCore.QPoint(40, 0))
    assert abs(ends(item)[1].x() - 240) <= 2
    item.updateDrawing.assert_called_once()


def test_move_line(canvas):
    item = add(canvas, "line")
    drag(canvas, canvas.mapFromScene(QtCore.QPointF(100, 50)), canvas.mapFromScene(QtCore.QPointF(130, 70)))
    assert item.line() == QtCore.QLineF(0, 0, 200, 100) and item.pos() == QtCore.QPointF(30, 20)


def test_server_position_is_not_snapped_to_the_grid(canvas):
    item = add(canvas, "rect")
    canvas._main_window.uiSnapToGridAction.isChecked.return_value = True
    item.updateDrawingCallback({"x": 13, "y": 7, "z": 1, "locked": False, "rotation": 0})
    assert item.pos() == QtCore.QPointF(13, 7)


@pytest.mark.parametrize("kind", TOOLS)
@pytest.mark.parametrize("alpha", [0, 1, 15, 16, 128, 255])
def test_color_alpha_is_saved(canvas, kind, alpha):
    item = add(canvas, kind)
    color = QtGui.QColor(18, 52, 86, alpha)
    item.setPen(QtGui.QPen(color, 4))
    assert TOOLS[kind][1](svg=item.toSvg()).pen().color().rgba() == color.rgba()


@pytest.mark.parametrize("accept", [True, False])
@pytest.mark.parametrize("kind", TOOLS)
def test_style_changes_are_shown_right_away(canvas, kind, accept):
    item = add(canvas, kind)
    original = item.toSvg()
    dialog = StyleEditorDialog(canvas, [item])
    assert dialog.uiButtonBox.button(QtWidgets.QDialogButtonBox.StandardButton.Apply) is None
    assert item.toSvg() == original
    with patch.object(QtWidgets.QColorDialog, "getColor", return_value=QtGui.QColor("red")):
        dialog.uiBorderColorPushButton.click()
        assert item.pen().color() == QtGui.QColor("red")
        if kind != "line":
            dialog.uiColorPushButton.click()
            assert item.brush().color() == QtGui.QColor("red")
    dialog.uiBorderWidthSpinBox.setValue(7)
    assert item.pen().width() == 7
    dialog.uiBorderStyleComboBox.setCurrentIndex(1)
    assert item.pen().style() == QtCore.Qt.PenStyle.DashLine
    dialog.uiRotationSpinBox.setValue(30)
    assert item.rotation() == 30
    if kind == "rect":
        dialog.uiCornerRadiusSpinBox.setValue(12)
        assert item.horizontalCornerRadius() == item.verticalCornerRadius() == 12
    if kind != "line":
        dialog.uiWidthSpinBox.setValue(300)
        assert item.rect().width() == 300
    changed = item.toSvg()
    dialog.accept() if accept else dialog.reject()
    assert item.toSvg() == (changed if accept else original)
    assert item.rotation() == (30 if accept else 0)


def test_keep_aspect_ratio(canvas):
    item = add(canvas, "rect")
    dialog = StyleEditorDialog(canvas, [item])
    assert dialog.uiKeepAspectRatioCheckBox.isChecked()
    dialog.uiWidthSpinBox.setValue(300)
    assert (item.rect().width(), item.rect().height()) == (300, 150)
    dialog.uiHeightSpinBox.setValue(50)
    assert (item.rect().width(), item.rect().height()) == (100, 50)
    dialog.uiKeepAspectRatioCheckBox.setChecked(False)
    dialog.uiHeightSpinBox.setValue(100)
    assert (item.rect().width(), item.rect().height()) == (100, 100)
    # the ratio to keep is now the current one
    dialog.uiKeepAspectRatioCheckBox.setChecked(True)
    dialog.uiWidthSpinBox.setValue(80)
    assert (item.rect().width(), item.rect().height()) == (80, 80)


def test_style_of_several_items(canvas):
    rectangle, ellipse, line = add(canvas, "rect"), add(canvas, "ellipse"), add(canvas, "line")
    ellipse.setWidthAndHeight(50, 60)
    dialog = StyleEditorDialog(canvas, [rectangle, ellipse, line])
    dialog.uiBorderWidthSpinBox.setValue(5)
    assert [item.pen().width() for item in (rectangle, ellipse, line)] == [5, 5, 5]
    # only what has been changed is applied
    dialog.accept()
    assert (ellipse.rect().width(), ellipse.rect().height()) == (50, 60)


def test_border_width(canvas):
    item = add(canvas, "rect")
    dialog = StyleEditorDialog(canvas, [item])
    dialog.uiBorderWidthSpinBox.setValue(0)
    assert item.pen().style() == QtCore.Qt.PenStyle.NoPen
    dialog.uiBorderWidthSpinBox.setValue(3)
    assert item.pen().style() == QtCore.Qt.PenStyle.SolidLine
    # a line or a link would not be visible
    assert StyleEditorDialog(canvas, [add(canvas, "line")]).uiBorderWidthSpinBox.minimum() == 1
    link = MagicMock()
    link.pen.return_value = QtGui.QPen(QtGui.QColor("black"), 2)
    link_dialog = StyleEditorDialogLink(link, canvas)
    assert link_dialog.uiBorderWidthSpinBox.minimum() == 1
    assert link_dialog.uiKeepAspectRatioCheckBox.isHidden()
    assert link_dialog.uiButtonBox.button(QtWidgets.QDialogButtonBox.StandardButton.Apply) is not None


def test_small_shape_can_be_moved(canvas):
    item = add(canvas, "rect")
    item.setWidthAndHeight(8, 8)
    drag(canvas, canvas.mapFromScene(QtCore.QPointF(4, 4)), canvas.mapFromScene(QtCore.QPointF(34, 24)))
    assert item.pos() == QtCore.QPointF(30, 20) and item.rect().width() == 8
