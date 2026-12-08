"""Drawing, resizing and styling rectangles, ellipses and lines, driven with real viewport mouse events."""

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtTest import QTest

from gns3.dialogs.style_editor_dialog import StyleEditorDialog
from gns3.dialogs.style_editor_dialog_link import StyleEditorDialogLink
from gns3.dialogs.text_editor_dialog import TextEditorDialog
from gns3.graphics_view import GraphicsView
from gns3.items.ellipse_item import EllipseItem
from gns3.items.image_item import ImageItem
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
        return
    assert (item.rect().width(), item.rect().height()) == size
    opposite = {"left": item.rect().bottomRight(), "top": item.rect().bottomRight()}.get(edge, item.rect().topLeft())
    assert (item.mapToScene(opposite) - fixed).manhattanLength() < 1e-6
    # a single request, when the resize is over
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
    QTest.mouseMove(canvas.viewport(), start + QtCore.QPoint(40, 0))
    QTest.mouseRelease(canvas.viewport(), LEFT, pos=start + QtCore.QPoint(40, 0))
    assert abs(ends(item)[1].x() - 240) <= 2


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


def test_zoom_and_pan_between_the_clicks(canvas):
    middle = QtCore.Qt.MouseButton.MiddleButton
    canvas.addLine(True)
    QTest.mouseClick(canvas.viewport(), LEFT, pos=START)
    origin = canvas._drawing_origin[1]
    QTest.mousePress(canvas.viewport(), middle, pos=END)
    QTest.mouseRelease(canvas.viewport(), middle, pos=END)
    assert canvas.cursor().shape() == QtCore.Qt.CursorShape.CrossCursor
    canvas.scaleView(3, anchor=END)
    with patch.object(StyleEditorDialog, "exec", return_value=True):
        # same place on the screen, but not on the scene
        QTest.mouseClick(canvas.viewport(), LEFT, pos=START)
    start, end = ends(drawings(canvas)[0])
    assert start == origin and (end - canvas.mapToScene(START)).manhattanLength() <= 1


@pytest.mark.parametrize("kind", ["rect", "line"])
def test_keys_and_server_while_resizing(canvas, kind):
    item = add(canvas, kind)
    item.setFocus()
    original = ends(item)
    state = {"x": 0, "y": 0, "z": 1, "locked": False, "rotation": 0, "svg": item.toSvg()}
    start = canvas.mapFromScene(QtCore.QPointF(1, 1) if kind == "line" else QtCore.QPointF(1, 50))
    end = start - QtCore.QPoint(40, 0)
    QTest.mousePress(canvas.viewport(), LEFT, pos=start)
    QTest.mouseMove(canvas.viewport(), end)
    resized = ends(item)
    assert resized != original
    QTest.keyClick(canvas, QtCore.Qt.Key.Key_P, QtCore.Qt.KeyboardModifier.AltModifier)
    item.updateDrawingCallback(state)
    assert item.rotation() == 0 and ends(item) == resized
    QTest.keyClick(canvas, QtCore.Qt.Key.Key_Escape)
    assert ends(item) == original
    QTest.mouseMove(canvas.viewport(), end - QtCore.QPoint(40, 0))
    QTest.mouseRelease(canvas.viewport(), LEFT, pos=end)
    assert ends(item) == original


def test_resize_shape_up_to_the_opposite_edge_with_the_grid(canvas):
    item = add(canvas, "rect")
    canvas._main_window.uiSnapToGridAction.isChecked.return_value = True
    drag(canvas, canvas.mapFromScene(QtCore.QPointF(1, 50)), canvas.mapFromScene(QtCore.QPointF(238, 50)))
    assert ends(item) == (QtCore.QPointF(199, 0), QtCore.QPointF(200, 100))


@pytest.mark.parametrize("zoom", [0.2, 1, 3])
def test_line_handles_keep_their_size(canvas, zoom):
    item = add(canvas, "line")
    item.setLine(0, 0, 200, 0)
    canvas.scale(zoom, zoom)
    canvas.centerOn(item)
    # just outside the line, 6 pixels away on the screen
    handle = canvas.mapFromScene(QtCore.QPointF()) - QtCore.QPoint(6, 6)
    assert canvas.itemAt(handle) is item
    assert item.resizeEdgeAt(item.mapFromScene(canvas.mapToScene(handle))) == "p1"
    assert canvas.itemAt(handle - QtCore.QPoint(20, 20)) is None
    item.setSelected(False)
    assert item.resizeEdgeAt(QtCore.QPointF()) is None


@pytest.mark.parametrize("kind, end", [("rect", QtCore.QPoint(260, 152)), ("line", QtCore.QPoint(211, 152))])
def test_nothing_to_draw_on_the_grid(canvas, kind, end):
    canvas._main_window.uiSnapToGridAction.isChecked.return_value = True
    canvas._drawing_grid_size = 60
    draw(canvas, kind, start=QtCore.QPoint(200, 150), end=end).assert_not_called()
    # still waiting for the other end
    assert canvas._isDrawing() and not drawings(canvas)


def test_preview_follows_the_mouse(canvas):
    assert canvas.viewport().hasMouseTracking()
    canvas.addRectangle(True)
    QTest.mouseClick(canvas.viewport(), LEFT, pos=START)
    move(canvas, END)
    assert canvas._drawing_preview.rect() == QtCore.QRectF(canvas.mapToScene(START), canvas.mapToScene(END))


@pytest.mark.parametrize("locked", [False, True])
def test_double_click_on_a_line(canvas, locked):
    item = add(canvas, "line")
    item.setLocked(locked)
    with patch.object(StyleEditorDialog, "exec", return_value=False) as dialog:
        QTest.mouseDClick(canvas.viewport(), LEFT, pos=canvas.mapFromScene(QtCore.QPointF(100, 50)))
    assert dialog.called != locked


def test_new_drawing_shows_its_handles(canvas):
    other = add(canvas, "rect")
    draw(canvas, "ellipse")
    assert not other.isSelected()
    item, = canvas.scene().selectedItems()
    assert isinstance(item, EllipseItem)
    assert item.resizeEdgeAt(item.rect().bottomRight()) == "br"


def mouse(view, event_type, position, button=LEFT, buttons=LEFT, shift=False):
    """
    Sends a mouse event with SHIFT held or not, QTest.mouseMove has no modifiers.
    """

    modifiers = QtCore.Qt.KeyboardModifier.ShiftModifier if shift else QtCore.Qt.KeyboardModifier.NoModifier
    event = QtGui.QMouseEvent(event_type, QtCore.QPointF(position), QtCore.QPointF(view.viewport().mapToGlobal(position)),
                              button, buttons, modifiers)
    QtWidgets.QApplication.sendEvent(view.viewport(), event)


def resize_steps(view, item, grabbed, shifts, cancel):
    """
    Resizes a 200x100 item and returns its corners after each step.
    """

    press, move_, release = (QtCore.QEvent.Type.MouseButtonPress, QtCore.QEvent.Type.MouseMove, QtCore.QEvent.Type.MouseButtonRelease)
    none = QtCore.Qt.MouseButton.NoButton
    item.setSelected(True)
    item.setFocus()
    position = view.mapFromScene(item.mapToScene(QtCore.QPointF(*grabbed)))
    steps = []

    def step():
        steps.append([(round(point.x(), 6) + 0.0, round(point.y(), 6) + 0.0) for point in item.mapToScene(item._resizeRect())])

    mouse(view, press, position, shift=shifts[0])
    step()
    for index, shift in enumerate(shifts):
        position += QtCore.QPoint(17 * (-1) ** index, 23 - 9 * index)
        mouse(view, move_, position, button=none, shift=shift)
        step()
    # another button, and the keys that rotate a drawing
    mouse(view, press, position, button=QtCore.Qt.MouseButton.BackButton, buttons=LEFT | QtCore.Qt.MouseButton.BackButton)
    mouse(view, release, position, button=QtCore.Qt.MouseButton.BackButton)
    QTest.keyClick(view, QtCore.Qt.Key.Key_P, QtCore.Qt.KeyboardModifier.AltModifier)
    step()
    if cancel == "escape":
        QTest.keyClick(view, QtCore.Qt.Key.Key_Escape)
    elif cancel == "ungrab":
        item.ungrabMouse()
    position += QtCore.QPoint(5, 5)
    mouse(view, move_, position, button=none, shift=shifts[-1])
    step()
    mouse(view, release, position, buttons=none)
    step()
    assert not view._dragging
    return steps


@pytest.mark.parametrize("kind", ["rect", "ellipse"])
@pytest.mark.parametrize("grabbed", [(1, 1), (199, 1), (1, 99), (199, 99), (2, 50), (198, 50), (100, 2), (100, 98)])
@pytest.mark.parametrize("rotation", [0, 30])
@pytest.mark.parametrize("shifts", [(False, False, False), (True, True, True), (False, True, False), (True, False, True)])
@pytest.mark.parametrize("cancel", [None, "escape", "ungrab"])
def test_shapes_are_resized_like_images(canvas, tmp_path, kind, grabbed, rotation, shifts, cancel):
    path = str(tmp_path / "image.png")
    picture = QtGui.QImage(200, 100, QtGui.QImage.Format.Format_RGB32)
    picture.fill(QtGui.QColor("green"))
    picture.save(path)
    image = ImageItem(image_path=path, pos=QtCore.QPointF(10, 10))
    image.updateDrawing = MagicMock()
    canvas.scene().addItem(image)
    image.setRotation(rotation)
    expected = resize_steps(canvas, image, grabbed, shifts, cancel)
    canvas.scene().removeItem(image)

    shape = add(canvas, kind)
    shape.setPos(10, 10)
    shape.setRotation(rotation)
    assert resize_steps(canvas, shape, grabbed, shifts, cancel) == expected
    assert shape.updateDrawing.call_count == image.updateDrawing.call_count == (0 if cancel else 1)
    if cancel:
        assert expected[-1] == expected[0]


@pytest.mark.parametrize("kind", ["rect", "ellipse"])
@pytest.mark.parametrize("state", ["unselected", "locked"])
def test_shape_without_handles(canvas, kind, state):
    item = add(canvas, kind)
    item.setSelected(state != "unselected")
    item.setLocked(state == "locked")
    drag(canvas, canvas.mapFromScene(QtCore.QPointF(197, 50)), canvas.mapFromScene(QtCore.QPointF(217, 50)))
    assert item.rect() == QtCore.QRectF(0, 0, 200, 100)
    assert item.pos() == (QtCore.QPointF() if state == "locked" else QtCore.QPointF(20, 0))


@pytest.mark.parametrize("zoom", [0.2, 1, 5])
@pytest.mark.parametrize("size", [(200, 100), (8, 8), (30, 3)])
def test_ellipse_handles_only_add_the_corners(canvas, zoom, size):
    item = add(canvas, "ellipse")
    item.setWidthAndHeight(*size)
    canvas.scale(zoom, zoom)
    item.setSelected(False)
    ellipse = item.shape()
    item.setSelected(True)
    for x in range(41):
        for y in range(41):
            point = QtCore.QPointF(size[0] * x / 40, size[1] * y / 40)
            if ellipse.contains(point):
                assert item.shape().contains(point)
    inside = item._resizeMargin() / 2
    assert item.shape().contains(QtCore.QPointF(inside, inside))
    item.setLocked(True)
    assert item.shape() == ellipse


def reply(request, item, error=False):
    """
    Replies to a request like the server, which returns the state it was given.
    """

    body = dict(request.call_args.kwargs["body"])
    request.call_args.args[1]({"message": "error"} if error else dict(body, drawing_id=item.drawing_id()), error=error)


def test_one_request_at_a_time(canvas):
    project = canvas._topology.project()
    item = canvas.createDrawingItem("rect", 0, 0, 1)
    item.setWidthAndHeight(50, 50)
    item.updateDrawing()
    item.setWidthAndHeight(60, 60)
    item.updateDrawing()
    # the drawing does not exist on the server yet
    project.put.assert_not_called()
    reply(project.post, item)
    project.put.assert_called_once()
    assert item.rect().width() == 60
    # an older notification
    item.updateDrawingCallback({"x": 5, "y": 5, "z": 1, "locked": False, "rotation": 0})
    assert item.pos() == QtCore.QPointF()
    reply(project.put, item)
    project.put.assert_called_once()
    # another client
    item.updateDrawingCallback({"x": 5, "y": 5, "z": 1, "locked": False, "rotation": 0})
    assert item.pos() == QtCore.QPointF(5, 5)
    # an error or a missing reply does not prevent from saving again
    item.updateDrawing()
    reply(project.put, item, error=True)
    item.updateDrawing()
    item._request_time -= item.REQUEST_TIMEOUT
    item.updateDrawing()
    assert project.put.call_count == 4


@pytest.mark.parametrize("kind", TOOLS)
def test_style_editor_buttons_use_the_whole_width(canvas, kind):
    dialog = StyleEditorDialog(canvas, [add(canvas, kind)])
    dialog.show()
    ok, cancel = [dialog.uiButtonBox.button(button) for button in (QtWidgets.QDialogButtonBox.StandardButton.Ok,
                                                                   QtWidgets.QDialogButtonBox.StandardButton.Cancel)]
    assert abs(ok.width() - cancel.width()) <= 1
    left, right = sorted((ok.geometry(), cancel.geometry()), key=lambda geometry: geometry.left())
    assert left.left() == 0 and right.right() == dialog.uiButtonBox.rect().right()
    dialog.close()


@pytest.mark.parametrize("kind", ["rect", "ellipse"])
def test_default_border_is_thin(canvas, kind):
    draw(canvas, kind)
    item, = drawings(canvas)
    assert item.pen().width() == 1
    assert TOOLS[kind][1](svg=item.toSvg()).pen().width() == 1


@pytest.mark.parametrize("kind", ["rect", "ellipse", "line", "text"])
@pytest.mark.parametrize("snap", [False, True])
def test_rotate_around_the_center(canvas, kind, snap):
    if kind == "text":
        item = canvas.createDrawingItem("text", 0, 0, 1, svg='<svg width="80" height="40"><text>hello</text></svg>')
    else:
        item = add(canvas, kind)
    item.setPos(13, 7)
    dialog = (TextEditorDialog if kind == "text" else StyleEditorDialog)(canvas, [item])
    canvas._main_window.uiSnapToGridAction.isChecked.return_value = snap

    def center():
        return item.mapToScene(item.boundingRect().center())

    before = center()
    for rotation in (30, 90, 200, -45, 360):
        dialog.uiRotationSpinBox.setValue(rotation)
        if kind == "text":
            dialog._applyPreferencesSlot()
        assert item.rotation() == rotation
        assert (center() - before).manhattanLength() < 1e-6
    for _ in range(100):
        item.handleKeyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_P, QtCore.Qt.KeyboardModifier.AltModifier))
    assert item.rotation() == 260 and (center() - before).manhattanLength() < 1e-6
    # the server only has whole pixels
    data = item.__json__()
    item.updateDrawingCallback(data)
    assert abs(center().x() - before.x()) <= 0.5 and abs(center().y() - before.y()) <= 0.5
    if kind != "text":
        dialog.reject()
        assert item.rotation() == 0 and item.pos() == QtCore.QPointF(13, 7)


def test_saved_rotation_does_not_move_a_drawing(canvas):
    item = canvas.createDrawingItem("rect", 10, 20, 1, rotation=30, drawing_id="1", svg='<svg width="80" height="40"><rect/></svg>')
    assert item.pos() == QtCore.QPointF(10, 20) and item.rotation() == 30
    # opening the style editor and changing something else neither
    dialog = StyleEditorDialog(canvas, [item])
    dialog.uiBorderWidthSpinBox.setValue(4)
    dialog.accept()
    assert item.pos() == QtCore.QPointF(10, 20)


CTRL = QtCore.Qt.KeyboardModifier.ControlModifier
SHIFT = QtCore.Qt.KeyboardModifier.ShiftModifier
NO_MODIFIER = QtCore.Qt.KeyboardModifier.NoModifier


def left_mouse(view, action, point, modifiers=NO_MODIFIER):
    """
    Sends a left button event at a scene point: "press", "move", "release" or "hover".
    """

    event_type = {"press": QtCore.QEvent.Type.MouseButtonPress, "release": QtCore.QEvent.Type.MouseButtonRelease}.get(action, QtCore.QEvent.Type.MouseMove)
    position = QtCore.QPointF(view.mapFromScene(point))
    event = QtGui.QMouseEvent(event_type, position, view.viewport().mapToGlobal(position),
                              LEFT if action in ("press", "release") else QtCore.Qt.MouseButton.NoButton,
                              LEFT if action in ("press", "move") else QtCore.Qt.MouseButton.NoButton, modifiers)
    QtWidgets.QApplication.sendEvent(view.viewport(), event)


@pytest.fixture(params=["rect", "ellipse", "image"])
def rotatable(request, canvas, tmp_path):
    """
    A selected 200x100 item, its center is (100, 50).
    """

    if request.param != "image":
        return add(canvas, request.param)
    path = str(tmp_path / "image.png")
    picture = QtGui.QImage(200, 100, QtGui.QImage.Format.Format_RGB32)
    picture.fill(QtGui.QColor("green"))
    picture.save(path)
    image = ImageItem(image_path=path, pos=QtCore.QPointF(1, 1))
    image.setPos(0, 0)
    image.updateDrawing = MagicMock()
    canvas.scene().addItem(image)
    image.setSelected(True)
    return image


def state(item):
    rect = item.mapToScene(item._resizeRect())
    return [(round(point.x(), 6) + 0.0, round(point.y(), 6) + 0.0) for point in rect]


def center(item):
    return item.mapToScene(item._resizeRect().center())


def turned(point, angle, distance=1):
    """
    Returns a point turned around (100, 50).
    """

    middle = QtCore.QPointF(100, 50)
    return middle + QtGui.QTransform().rotate(angle).map(point - middle) * distance


@pytest.mark.parametrize("corner", [(1, 1), (199, 1), (1, 99), (199, 99)])
@pytest.mark.parametrize("angle", [30, 90, 180, -45])
@pytest.mark.parametrize("snap", [False, True])
def test_ctrl_rotates_from_a_corner(canvas, rotatable, corner, angle, snap):
    canvas._main_window.uiSnapToGridAction.isChecked.return_value = snap
    start = QtCore.QPointF(*corner)
    left_mouse(canvas, "press", start, CTRL)
    for step in range(1, 11):
        # the distance to the center does not matter
        left_mouse(canvas, "move", turned(start, angle * step / 10, 1 + step / 20), CTRL)
        assert (center(rotatable) - QtCore.QPointF(100, 50)).manhattanLength() < 1e-6
    rotatable.updateDrawing.assert_not_called()
    left_mouse(canvas, "release", turned(start, angle, 1.5), CTRL)
    assert rotatable.isSelected()
    assert abs((rotatable.rotation() - angle + 180) % 360 - 180) <= 1
    assert rotatable.rotation() == int(rotatable.rotation()) and 0 <= rotatable.rotation() < 360
    assert rotatable._resizeRect().size() == QtCore.QSizeF(200, 100)
    assert (center(rotatable) - QtCore.QPointF(100, 50)).manhattanLength() < 1e-6
    rotatable.updateDrawing.assert_called_once()


@pytest.mark.parametrize("cancel", [None, "escape", "ungrab"])
def test_ctrl_pressed_and_released_during_a_resize(canvas, rotatable, cancel):
    original = state(rotatable)
    rotatable.setFocus()
    point = QtCore.QPointF(199, 99)
    left_mouse(canvas, "press", point)
    point += QtCore.QPointF(40, 20)
    left_mouse(canvas, "move", point)
    resized = state(rotatable)
    # the keys alone do not change anything
    left_mouse(canvas, "move", point, CTRL)
    assert state(rotatable) == resized
    point += QtCore.QPointF(-100, 60)
    left_mouse(canvas, "move", point, CTRL)
    rotated = state(rotatable)
    rotation = rotatable.rotation()
    assert rotation != 0 and rotated != resized
    left_mouse(canvas, "move", point)
    assert state(rotatable) == rotated
    # along the axes of the rotated drawing, the opposite corner does not move
    point += QtGui.QTransform().rotate(rotation).map(QtCore.QPointF(20, 10))
    left_mouse(canvas, "move", point)
    assert (state(rotatable)[0], rotatable.rotation()) == (rotated[0], rotation)
    final = state(rotatable)
    if cancel == "escape":
        QTest.keyClick(canvas, QtCore.Qt.Key.Key_Escape)
    elif cancel == "ungrab":
        rotatable.ungrabMouse()
    left_mouse(canvas, "release", point)
    if cancel:
        assert state(rotatable) == original and rotatable.rotation() == 0
        rotatable.updateDrawing.assert_not_called()
        return
    assert state(rotatable) == final
    size = rotatable._resizeRect().size()
    assert abs(size.width() - 260) <= 2 and abs(size.height() - 130) <= 2
    rotatable.updateDrawing.assert_called_once()


def test_ctrl_click_still_changes_the_selection(canvas, rotatable):
    for point in (QtCore.QPointF(199, 99), QtCore.QPointF(198, 50), QtCore.QPointF(100, 50)):
        rotatable.setSelected(True)
        rotatable.updateDrawing.reset_mock()
        left_mouse(canvas, "press", point, CTRL)
        left_mouse(canvas, "release", point, CTRL)
        assert not rotatable.isSelected() and rotatable.rotation() == 0
        assert rotatable._resize_edge is None
    point = QtCore.QPointF(150, 60)
    left_mouse(canvas, "press", point, CTRL)
    left_mouse(canvas, "release", point, CTRL)
    assert rotatable.isSelected()


def test_rotate_cursor(canvas, rotatable):
    shapes = QtCore.Qt.CursorShape
    corner, empty = QtCore.QPointF(199, 99), QtCore.QPointF(-150, -150)
    left_mouse(canvas, "hover", empty)
    navigation = canvas.viewport().cursor().shape()
    left_mouse(canvas, "hover", corner)
    assert rotatable.cursor().shape() == shapes.SizeFDiagCursor
    left_mouse(canvas, "hover", corner, CTRL)
    assert rotatable.cursor().shape() == shapes.BitmapCursor
    # only from the corners
    left_mouse(canvas, "hover", QtCore.QPointF(198, 50), CTRL)
    assert rotatable.cursor().shape() == shapes.SizeHorCursor
    with patch.object(QtGui.QCursor, "pos", return_value=canvas.viewport().mapToGlobal(canvas.mapFromScene(corner))):
        QTest.keyPress(canvas, QtCore.Qt.Key.Key_Control)
        assert rotatable.cursor().shape() == shapes.BitmapCursor
        QTest.keyRelease(canvas, QtCore.Qt.Key.Key_Control, CTRL)
        assert rotatable.cursor().shape() == shapes.SizeFDiagCursor
    # also when the mouse leaves the drawing
    left_mouse(canvas, "press", corner, CTRL)
    left_mouse(canvas, "move", turned(corner, 90, 1.8), CTRL)
    assert canvas.viewport().cursor().shape() == shapes.BitmapCursor
    left_mouse(canvas, "move", turned(corner, 90, 1.8))
    assert canvas.viewport().cursor().shape() == shapes.SizeBDiagCursor  # rotated by 90 degrees
    left_mouse(canvas, "release", turned(corner, 90, 1.8))
    left_mouse(canvas, "hover", empty)
    assert canvas.viewport().cursor().shape() == navigation


@pytest.mark.parametrize("modifiers", [NO_MODIFIER, SHIFT])
def test_shift_does_nothing_when_a_line_is_resized(canvas, modifiers):
    item = add(canvas, "line")
    left_mouse(canvas, "press", QtCore.QPointF(200, 100), modifiers)
    left_mouse(canvas, "move", QtCore.QPointF(230, 90), modifiers)
    assert not canvas._dragging
    left_mouse(canvas, "release", QtCore.QPointF(230, 90), modifiers)
    assert item.line() == QtCore.QLineF(0, 0, 230, 90)
    item.updateDrawing.assert_called_once()
