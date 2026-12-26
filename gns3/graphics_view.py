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
Graphical view on the scene where items are drawn.
"""

import logging
import os
from .qt import sip
import sys

from .qt import QtCore, QtGui, QtNetwork, QtWidgets, qpartial, qslot
from .items.node_item import NodeItem
from .dialogs.node_properties_dialog import NodePropertiesDialog
from .link import Link
from .node import Node
from .modules import MODULES
from .modules.module_error import ModuleError
from .modules.builtin import Builtin
from .settings import GRAPHICS_VIEW_SETTINGS
from .topology import Topology
from .template_manager import TemplateManager
from .dialogs.style_editor_dialog import StyleEditorDialog
from .dialogs.text_editor_dialog import TextEditorDialog
from .dialogs.symbol_selection_dialog import SymbolSelectionDialog
from .dialogs.idlepc_dialog import IdlePCDialog
from .dialogs.console_command_dialog import ConsoleCommandDialog
from .dialogs.file_editor_dialog import FileEditorDialog
from .dialogs.image_properties_dialog import ImagePropertiesDialog
from .dialogs.node_info_dialog import NodeInfoDialog
from .local_config import LocalConfig
from .progress import Progress
from .utils.server_select import server_select
from .compute_manager import ComputeManager
from .utils.get_icon import get_icon

# link items
from .items.link_item import LinkItem, SvgIconItem
from .items.ethernet_link_item import EthernetLinkItem
from .items.serial_link_item import SerialLinkItem

# other items
from .items.label_item import LabelItem
from .items.text_item import TextItem
from .items.shape_item import ShapeItem
from .items.drawing_item import DrawingItem
from .items.rectangle_item import RectangleItem
from .items.line_item import LineItem
from .items.ellipse_item import EllipseItem
from .items.image_item import ImageItem
from .items.resizable_item import ResizableItem
from .items.logo_item import  LogoItem
from .items.container_item import ContainerItem, itemReference
from .items.utils import drawingIdentity, setContainer, setPosWithoutSnapping
from .canvas_containers import CanvasContainers

log = logging.getLogger(__name__)


class GraphicsView(QtWidgets.QGraphicsView):
    """
    Graphics view that displays the scene.

    :param parent: parent widget
    """

    navigationModeChanged = QtCore.Signal(str)

    # Class-level constants for default colors
    DEFAULT_DRAWING_GRID_COLOR = QtGui.QColor(208, 208, 208)  # #D0D0D0
    DEFAULT_NODE_GRID_COLOR = QtGui.QColor(190, 190, 190)     # #BEBEBE

    def __init__(self, parent):

        # Our parent is the central widget which parent is the main window.
        self._main_window = parent.parent()

        super().__init__(parent)
        self._settings = {}
        self._loadSettings()

        self._adding_link = False
        self._adding_note = False
        self._adding_rectangle = False
        self._adding_ellipse = False
        self._adding_line = False
        self._drawing_origin = None
        self._drawing_preview = None
        self._newlink = None
        self._navigation_mode = "hand"
        self._selection_origin = None
        self._selection_band = None
        self._selection_previous = []
        self._selection_before_press = []
        self._selection_dragged = False
        self._selection_modifiers = QtCore.Qt.KeyboardModifier.NoModifier
        self._context_from_release = False
        self._pan_origin = None
        self._pan_moved = False
        self._dragging = False
        self._containers = CanvasContainers(self)
        self._container_cursor = False
        self._grid_size = 75
        self._drawing_grid_size = 25
        self._drawing_grid_color = self.DEFAULT_DRAWING_GRID_COLOR
        self._node_grid_color = self.DEFAULT_NODE_GRID_COLOR
        self._last_mouse_position = None
        self._topology = Topology.instance()

        # set the scene
        scene = QtWidgets.QGraphicsScene(parent=self)
        width = self._settings["scene_width"]
        height = self._settings["scene_height"]
        self.setScene(scene)
        self.setSceneSize(width, height)

        # set the custom flags for this view
        self.setDragMode(QtWidgets.QGraphicsView.DragMode.RubberBandDrag)
        self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
        self.setMouseTracking(True)  # to show the resize cursor of the containers
        self.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorViewCenter)

        # default directories for QFileDialog
        self._import_config_directory = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.DocumentsLocation)
        self._export_config_directory = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.DocumentsLocation)
        self._local_addresses = ['0.0.0.0', '127.0.0.1', 'localhost', '::1', '0:0:0:0:0:0:0:1', '::', QtNetwork.QHostInfo.localHostName()]

    def containers(self):
        """
        Returns the containers of this view.

        :returns: CanvasContainers instance
        """

        return self._containers

    def topology(self):
        """
        Returns the topology shown by this view.

        :returns: Topology instance
        """

        return self._topology

    def showMessage(self, message):
        """
        Shows a message in the status bar.

        :param message: text, empty to clear the status bar
        """

        self._main_window.uiStatusBar.showMessage(message)

    def setSceneSize(self, width, height):
        rect = QtCore.QRectF(-(width / 2), -(height / 2), width, height)
        if self.scene().sceneRect() == rect:
            return  # Zoom acknowledgments echo these unchanged dimensions.
        self.scene().setSceneRect(rect)
        # Discard navigation-only padding when loading/resizing a project.
        self.setSceneRect(QtCore.QRectF())

    def setZoom(self, zoom):
        """
        Sets zoom of the Graphics View
        """
        if zoom:
            factor = zoom / 100.
            self.scale(factor, factor)

    def setNodeGridSize(self, grid_size):
        """
        Sets the grid size for nodes.
        """
        self._grid_size = grid_size

    def nodeGridSize(self):
        """
        Returns the grid size for nodes.
        :return: integer
        """
        return self._grid_size

    def setDrawingGridSize(self, grid_size):
        """
        Sets the grid size for drawings
        """
        self._drawing_grid_size = grid_size

    def drawingGridSize(self):
        """
        Returns the grid size for drawings
        :return: integer
        """
        return self._drawing_grid_size

    def setEnabled(self, enabled):

        if enabled is False:
            self.reset()
            item = QtWidgets.QGraphicsTextItem("Please create a project")
            item.setPos(0, 0)
            self.scene().addItem(item)
        super().setEnabled(enabled)

        self.toggleUiDeviceMenu()

    def reset(self):
        """
        Remove all the items from the scene and
        reset the instances count.
        """

        # reset the modules
        for module in MODULES:
            instance = module.instance()
            instance.reset()

        # reset instance IDs for
        # nodes, links and ports
        Node.reset()
        Link.reset()

        # reset the topology
        self._topology.reset()

        # clear the topology summary
        self._main_window.uiTopologySummaryTreeWidget.clear()

        # reset the lock button
        self._main_window.uiLockAllAction.setChecked(False)

        self._cancelDrawing()
        # clear all objects on the scene
        self._containers.reset()
        self.scene().clear()

        # reset zoom / scale
        self.resetTransform()
        self.setSceneRect(QtCore.QRectF())


    def _loadSettings(self):
        """
        Loads the settings from the persistent settings file.
        """

        self._settings = LocalConfig.instance().loadSectionSettings(self.__class__.__name__, GRAPHICS_VIEW_SETTINGS)

    def settings(self):
        """
        Returns the graphics view settings.

        :returns: settings dictionary
        """

        return self._settings

    def setSettings(self, new_settings):
        """
        Set new graphics view settings.

        :param new_settings: settings dictionary
        """

        # save the settings
        self._settings.update(new_settings)
        LocalConfig.instance().saveSectionSettings(self.__class__.__name__, self._settings)

    def addingLinkSlot(self, enabled):
        """
        Slot to receive events from MainWindow
        when a user has clicked on "Add a link" button.

        :param enable: either the user is adding a link or not (boolean)
        """

        if enabled:
            self._cancelAddingItem()
            self._containers.cancelSelection()
            self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
        else:
            if self._newlink and self._newlink in self.scene().items():
                self.scene().removeItem(self._newlink)
            self._newlink = None
            self._restoreNavigationCursor()
        self._adding_link = enabled

    def _cancelAddingItem(self):
        """
        Stops adding an item, only one type of item can be added at a time.
        """

        if self._adding_link:
            self._main_window.uiAddLinkAction.trigger()
        self._adding_note = False
        self._main_window.uiAddNoteAction.setChecked(False)
        self._cancelDrawing()

    def _cancelDrawing(self):
        """
        Stops drawing a rectangle, an ellipse or a line.
        """

        if self._drawing_preview is not None:
            self.scene().removeItem(self._drawing_preview)
        self._drawing_preview = None
        self._drawing_origin = None
        self._adding_rectangle = False
        self._adding_ellipse = False
        self._adding_line = False
        self._main_window.uiDrawRectangleAction.setChecked(False)
        self._main_window.uiDrawEllipseAction.setChecked(False)
        self._main_window.uiDrawLineAction.setChecked(False)
        self._restoreNavigationCursor()

    def addNote(self, state):
        """
        Adds a note.

        :param state: boolean
        """

        self._cancelAddingItem()
        if state:
            self._containers.cancelSelection()
            self._adding_note = True
            self._main_window.uiAddNoteAction.setChecked(True)
            self.setCursor(QtCore.Qt.CursorShape.IBeamCursor)

    def addRectangle(self, state):
        """
        Adds a rectangle.

        :param state: boolean
        """

        self._cancelAddingItem()
        if state:
            self._containers.cancelSelection()
            self._adding_rectangle = True
            self._main_window.uiDrawRectangleAction.setChecked(True)
            self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
            self.setFocus()  # to receive the escape key

    def addEllipse(self, state):
        """
        Adds an ellipse.

        :param state: boolean
        """

        self._cancelAddingItem()
        if state:
            self._containers.cancelSelection()
            self._adding_ellipse = True
            self._main_window.uiDrawEllipseAction.setChecked(True)
            self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
            self.setFocus()  # to receive the escape key

    def addLine(self, state):
        """
        Adds a line.

        :param state: boolean
        """

        self._cancelAddingItem()
        if state:
            self._containers.cancelSelection()
            self._adding_line = True
            self._main_window.uiDrawLineAction.setChecked(True)
            self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
            self.setFocus()  # to receive the escape key

    def addImage(self, image_path):
        """
        Adds an image.

        :param image_path: path to the image
        """

        image_item = ImageItem(image_path=image_path, project=self._topology.project())
        size = image_item.boundingRect().size()
        if size.width() <= 0 or size.height() <= 0:
            QtWidgets.QMessageBox.critical(self, "Image", "Could not read the image size from {}".format(image_path))
            return

        # Centered on the scene, or on what is visible if the preview could not be seen there
        center = image_item.sceneBoundingRect().center()
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        if not visible.contains(center):
            center = QtCore.QPointF(visible.center().toPoint())

        def preview(width, height):
            # the scene is cleared if the project is closed while the dialog is open
            if not sip.isdeleted(image_item):
                image_item.setTransform(QtGui.QTransform.fromScale(width / size.width(), height / size.height()))
                # whole pixels, like the position saved by the server
                image_item.setPos(QtCore.QPointF((center - QtCore.QPointF(width / 2, height / 2)).toPoint()))

        preview(size.width(), size.height())
        self.scene().addItem(image_item)

        image_dialog = ImagePropertiesDialog(self, size.width(), size.height())
        image_dialog.dimensionsChanged.connect(preview)
        # in a corner, the middle of the view is where the image is
        image_dialog.move(self.viewport().mapToGlobal(QtCore.QPoint(10, 10)))
        image_dialog.show()
        accepted = image_dialog.exec()
        width, height = image_dialog.dimensions()
        # otherwise the image stays in memory, even if it is not inserted
        image_dialog.dimensionsChanged.disconnect(preview)
        image_dialog.deleteLater()
        if sip.isdeleted(image_item):
            return
        if not accepted:
            self.scene().removeItem(image_item)
            return

        preview(width, height)
        image_item.setTransform(QtGui.QTransform())
        if (width, height) != (size.width(), size.height()):
            image_item.setDimensions(width, height)
        image_item.create()
        self._topology.addDrawing(image_item)

    def addLogo(self, logo_path, logo_url):
        logo_item = LogoItem(logo_path, logo_url, self._topology.project())
        self.scene().addItem(logo_item)

    def addLink(self, source_node, source_port, destination_node, destination_port, **link_data):
        """
        Creates a Link instance representing a connection between 2 devices.

        :param source_node: source Node instance
        :param source_port: source Port instance
        :param destination_node: destination Node instance
        :param destination_port: destination Port instance
        :param link_data: information about link from the API
        :returns: Link
        """

        link = Link(source_node, source_port, destination_node, destination_port, **link_data)
        # connect the signals that let the graphics view knows about events such as
        # a new link creation or deletion.
        if self._topology.addLink(link):
            source_node.addLink(link)
            destination_node.addLink(link)
            link.add_link_signal.connect(self.addLinkSlot)
            link.delete_link_signal.connect(self.deleteLinkSlot)

            if link.initialized():
                self.addLinkSlot(link.id())
        return link

    def addLinkSlot(self, link_id):
        """
        Slot to receive events from Link instances
        when a link has been created.

        :param link_id: link identifier
        """

        link = self._topology.getLink(link_id)
        if not link:
            return
        source_item = None
        destination_item = None
        source_port = link.sourcePort()
        destination_port = link.destinationPort()

        # find the correct source and destination node items
        for item in self.scene().items():
            if isinstance(item, NodeItem):
                if item.node().id() == link.sourceNode().id():
                    source_item = item
                if item.node().id() == link.destinationNode().id():
                    destination_item = item
            if source_item and destination_item:
                break

        if not source_item or not destination_item:
            log.error("Could not find a source or destination item for the link!")
            self.deleteLinkSlot(link_id)
            return

        if link.sourcePort().linkType() == "Serial":
            link_item = SerialLinkItem(source_item, source_port, destination_item, destination_port, link)
        else:
            link_item = EthernetLinkItem(source_item, source_port, destination_item, destination_port, link)
        self.scene().addItem(link_item)

    def deleteLinkSlot(self, link_id):
        """
        Slot to receive events from Link instances
        when a link has been deleted.

        :param link_id: link identifier
        """

        link = self._topology.getLink(link_id)
        self._topology.removeLink(link)

    def _userNodeLinking(self, event, item):
        """
        Handles node linking by the user.

        :param event: QMouseEvent instance
        :param item: NodeItem instance
        """

        # link addition code
        if not self._newlink:
            source_item = item
            source_port = source_item.connectToPort(event.globalPosition().toPoint())
            if not source_port:
                return

            if source_port.link() is not None:
                QtWidgets.QMessageBox.warning(self, "Create link", "Can't create the link the port is not free")
                return

            if source_port.linkType() == "Serial":
                self._newlink = SerialLinkItem(source_item, source_port, self.mapToScene(event.position().toPoint()), None, adding_flag=True)
            else:
                self._newlink = EthernetLinkItem(source_item, source_port, self.mapToScene(event.position().toPoint()), None, adding_flag=True)
            self.scene().addItem(self._newlink)
        else:
            source_item = self._newlink.sourceItem()
            source_port = self._newlink.sourcePort()
            destination_item = item
            destination_port = destination_item.connectToPort(event.globalPosition().toPoint())
            if not destination_port:
                return

            if destination_port.link() is not None:
                QtWidgets.QMessageBox.warning(self, "Create link", "Can't create the link the destination port is not free")
                return

            if self._newlink in self.scene().items():
                self.scene().removeItem(self._newlink)
            self._newlink = None
            self.addLink(source_item.node(), source_port, destination_item.node(), destination_port)

    def setNavigationMode(self, mode):
        """
        Selects what a left-button drag on empty canvas does.

        "hand" pans the view; "selection" keeps the rubber band selection.
        Elements remain movable in both modes.
        """

        if mode not in ("hand", "selection"):
            raise ValueError("Unknown canvas navigation mode")
        self._navigation_mode = mode
        self._restoreNavigationCursor()
        self.navigationModeChanged.emit(mode)

    def navigationMode(self):
        return self._navigation_mode

    def _restoreNavigationCursor(self):
        if self._isDrawing():
            # the view was moved while drawing
            self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
            return
        self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor if self._navigation_mode == "hand"
                       else QtCore.Qt.CursorShape.ArrowCursor)

    def _startSelectionRectangle(self):
        """Called once the right button has moved beyond the drag distance."""

        self._selection_dragged = True
        if not self._selection_modifiers & QtCore.Qt.KeyboardModifier.ControlModifier:
            self.scene().clearSelection()
        self._selection_previous = self.scene().selectedItems()
        self._selection_band = QtWidgets.QRubberBand(QtWidgets.QRubberBand.Shape.Rectangle, self.viewport())
        self._selection_band.show()

    def _updateSelectionRectangle(self, position):
        rect = QtCore.QRect(self._selection_origin, position).normalized()
        if not self._selection_dragged:
            if (position - self._selection_origin).manhattanLength() < QtWidgets.QApplication.startDragDistance():
                return
            self._startSelectionRectangle()
        self._selection_band.setGeometry(rect)
        path = QtGui.QPainterPath()
        path.addPolygon(self.mapToScene(rect))
        self.scene().setSelectionArea(path, self.viewportTransform())
        for item in self._selection_previous:
            item.setSelected(True)
        self._containers.updateSelection()

    def _endSelectionRectangle(self, restore=False):
        if self._selection_band is not None:
            self._selection_band.hide()
            self._selection_band.deleteLater()
        if restore and self._selection_dragged:
            self.scene().clearSelection()
            for item in self._selection_before_press:
                if not sip.isdeleted(item) and item.scene() is self.scene():
                    item.setSelected(True)
        self._selection_band = None
        self._selection_origin = None
        self._selection_dragged = False
        self._selection_previous = []
        self._selection_before_press = []

    def _isDrawing(self):
        """
        Returns either the user is drawing a rectangle, an ellipse or a line.
        """

        return self._adding_rectangle or self._adding_ellipse or self._adding_line

    def _drawingPoint(self, position):
        """
        Returns the scene point to use for a mouse position when drawing:
        on the grid if it is used, or on whole pixels like the saved drawings.

        :param position: position in the view
        """

        point = self.mapToScene(position)
        size = self._drawing_grid_size if self._main_window.uiSnapToGridAction.isChecked() else 1
        return QtCore.QPointF(size * round(point.x() / size), size * round(point.y() / size))

    def _startDrawing(self, position):
        """
        Starts to draw a rectangle, an ellipse or a line.

        :param position: position in the view
        """

        if self._adding_rectangle:
            self._drawing_preview = QtWidgets.QGraphicsRectItem()
        elif self._adding_ellipse:
            self._drawing_preview = QtWidgets.QGraphicsEllipseItem()
        else:
            self._drawing_preview = QtWidgets.QGraphicsLineItem()
        # color from the current style, with the same width at any zoom level
        pen = QtGui.QPen(self.palette().color(QtGui.QPalette.ColorRole.Highlight), 2)
        pen.setCosmetic(True)
        self._drawing_preview.setPen(pen)
        self._drawing_preview.setZValue(1000000)  # above all the items
        self._drawing_origin = self.mapToScene(position), self._drawingPoint(position)
        self._updateDrawing(position)
        self.scene().addItem(self._drawing_preview)

    def _updateDrawing(self, position):
        """
        Draws up to the mouse position.

        :param position: position in the view
        """

        line = QtCore.QLineF(self._drawing_origin[1], self._drawingPoint(position))
        if self._adding_line:
            self._drawing_preview.setLine(line)
        else:
            self._drawing_preview.setRect(QtCore.QRectF(line.p1(), line.p2()).normalized())

    def _finishDrawing(self, position):
        """
        Creates the rectangle, ellipse or line once its style has been chosen.

        :param position: position in the view
        """

        start, origin = self._drawing_origin
        end = self._drawingPoint(position)
        if (position - self.mapFromScene(start)).manhattanLength() < QtWidgets.QApplication.startDragDistance():
            return  # this was a click, the next one is the other end
        if self._adding_line:
            if origin == end:
                return
            drawing_type = "line"
        else:
            rect = QtCore.QRectF(origin, end).normalized()
            if rect.isEmpty():
                return
            drawing_type = "rect" if self._adding_rectangle else "ellipse"
        self._cancelDrawing()

        if drawing_type == "line":
            item = self.createDrawingItem(drawing_type, origin.x(), origin.y(), 1, create=False)
            item.setLine(QtCore.QLineF(QtCore.QPointF(), end - origin))
        else:
            item = self.createDrawingItem(drawing_type, rect.x(), rect.y(), 1, create=False)
            item.setWidthAndHeight(rect.width(), rect.height())
        accepted = self._editStyle([item])
        if sip.isdeleted(item):
            return
        if accepted:
            item.create()
            # show the resize handles
            self.scene().clearSelection()
            item.setSelected(True)
            self.toggleUiDeviceMenu()
        else:
            self._topology.removeDrawing(item)
            self.scene().removeItem(item)

    def _linkDestinationAt(self, position):
        """
        Returns the item under the mouse when choosing the destination of a
        link. The end of the link being added follows the mouse and can be
        above the node, when the node is inside a container.

        :param position: position in the view
        :returns: QGraphicsItem instance or None
        """

        for item in self.items(position):
            if self._newlink is None or (item is not self._newlink and not self._newlink.isAncestorOf(item)):
                return item
        return None

    def mousePressEvent(self, event):
        """
        Handles all mouse press events.

        :param event: QMouseEvent instance
        """

        adding_item = any((self._adding_link, self._adding_note, self._adding_rectangle, self._adding_ellipse, self._adding_line))
        if not adding_item and event.button() == QtCore.Qt.MouseButton.RightButton:
            # Nothing changes until the button moves: a stationary right click
            # is resolved on release as an ordinary context menu request.
            self._selection_origin = event.position().toPoint()
            self._selection_dragged = False
            self._selection_modifiers = event.modifiers()
            self._selection_before_press = self.scene().selectedItems()
            event.accept()
            return
        if not adding_item and event.button() == QtCore.Qt.MouseButton.LeftButton:
            if self._containers.startResize(event.position().toPoint()):
                self._updateContainerCursor(event.position().toPoint())
                event.accept()
                return
            if not event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier:
                self._containers.startSelection()
                editing = self._containers.editing()
                if editing and not editing.contains(editing.mapFromScene(self.mapToScene(event.position().toPoint()))):
                    self._containers.leave()
        if (self._navigation_mode == "hand" and not adding_item and not self._containers.selectionPending() and
                event.button() == QtCore.Qt.MouseButton.LeftButton and
                not event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier and
                self.itemAt(event.position().toPoint()) is None):
            self._last_mouse_position = self.mapFromGlobal(event.globalPosition())
            # Shift+click keeps its upstream meaning (pan only, no deselection).
            self._pan_origin = (None if event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier
                                else event.position().toPoint())
            self._pan_moved = False
            self._dragging = True
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if self._isDrawing() and event.button() == QtCore.Qt.MouseButton.RightButton:
            self._cancelDrawing()
            event.accept()
            return

        is_not_link = True
        is_not_logo = True

        if self._adding_link and event.button() == QtCore.Qt.MouseButton.LeftButton:
            item = self._linkDestinationAt(event.position().toPoint())
        else:
            item = self.itemAt(event.position().toPoint())
        if not self._adding_link:
            item = self._containers.target(item)
        if item and sip.isdeleted(item):
            return
        elif not item:
            self._main_window.uiStatusBar.clearMessage()  # reset the status bar message when clicking on the scene

        if item and (isinstance(item, LinkItem) or isinstance(item.parentItem(), LinkItem)):
            is_not_link = False
        if item and (isinstance(item, LogoItem) or isinstance(item.parentItem(), LogoItem)):
            is_not_logo = False
        else:
            for it in self.scene().items():
                if isinstance(it, LinkItem):
                    it.setHovered(False)

        # SHIFT does not drag the view and CTRL does not change the selection from where a drawing is resized or rotated
        resize_edge = None
        if not adding_item and isinstance(item, (ResizableItem, LineItem)):
            resize_edge = item.resizeEdgeAt(item.mapFromScene(self.mapToScene(event.position().toPoint())))
        rotating_item = isinstance(item, ResizableItem) and item.isRotating(resize_edge, event.modifiers())

        if (event.buttons() == QtCore.Qt.MouseButton.LeftButton and event.modifiers() == QtCore.Qt.KeyboardModifier.ShiftModifier and resize_edge is None) or event.buttons() == QtCore.Qt.MouseButton.MiddleButton:
            # checks to see if either the middle mouse is pressed
            # or a combination of left mouse button and SHIT key are pressed to start dragging the view
            self._last_mouse_position = self.mapFromGlobal(event.globalPosition())
            self._dragging = True
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            return

        if is_not_link and item and event.modifiers() == QtCore.Qt.KeyboardModifier.ControlModifier and event.button() == QtCore.Qt.MouseButton.LeftButton and item and not self._adding_link and not rotating_item:
            # manual selection using CTRL
            if item.isSelected():
                item.setSelected(False)
            else:
                item.setSelected(True)
        elif is_not_link and is_not_logo and event.button() == QtCore.Qt.MouseButton.RightButton and not self._adding_link:
            pass #TODO: remove this without creating a bug...
        elif is_not_link and self._adding_link and event.button() == QtCore.Qt.MouseButton.RightButton:
            # send a escape key to the main window to cancel the link addition
            key = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Escape, QtCore.Qt.KeyboardModifier.NoModifier)
            QtWidgets.QApplication.sendEvent(self._main_window, key)
        elif item and isinstance(item, NodeItem) and self._adding_link and event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._userNodeLinking(event, item)
            #context_event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Reason.Mouse, event.pos())
            #QtWidgets.QApplication.sendEvent(self, context_event)
        elif event.button() == QtCore.Qt.MouseButton.LeftButton and self._adding_note:
            pos = self.mapToScene(event.position().toPoint())
            note = self.createDrawingItem("text", int(pos.x()), int(pos.y()), 2)
            pos_x = note.pos().x()
            pos_y = note.pos().y() - (note.boundingRect().height() / 2)
            note.setPos(pos_x, pos_y)
            note.editText()
            self._main_window.uiAddNoteAction.setChecked(False)
            self._restoreNavigationCursor()
            self._adding_note = False
        elif event.button() == QtCore.Qt.MouseButton.LeftButton and self._isDrawing():
            if self._drawing_preview is None:
                self._startDrawing(event.position().toPoint())
        else:
            super().mousePressEvent(event)

        if event.button() == QtCore.Qt.MouseButton.LeftButton and not self._adding_link:
            self._containers.updateSelection()
            # a link above a node does not receive the mouse events
            self._containers.startDrag(self._containers.target(self.scene().mouseGrabberItem()))
        self.toggleUiDeviceMenu()

    def contextMenuEvent(self, event):
        """
        Handles all context menu events.

        :param event: QContextMenuEvent instance
        """

        if event.reason() == QtGui.QContextMenuEvent.Reason.Mouse and not self._context_from_release:
            # The right-button release decides between a rectangle selection and
            # a context menu, so the platform's own mouse request is ignored.
            event.accept()
            return

        is_not_link = True
        is_not_logo = True

        item = self.itemAt(event.pos())
        if not self._adding_link:
            item = self._containers.target(item)
        if item and sip.isdeleted(item):
            return

        if item and (isinstance(item, LinkItem) or isinstance(item.parentItem(), LinkItem)):
            is_not_link = False
        if item and (isinstance(item, LogoItem) or isinstance(item.parentItem(), LogoItem)):
            is_not_logo = False
        else:
            for it in self.scene().items():
                if isinstance(it, LinkItem):
                    it.setHovered(False)

        if is_not_link and is_not_logo and not self._adding_link:
            if item and not sip.isdeleted(item):
                # Prevent right clicking on a selected item from de-selecting all other items
                if not item.isSelected():
                    if not (event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier):
                        for it in self.scene().items():
                            it.setSelected(False)
                    item.setSelected(True)
                self._showDeviceContextualMenu(event.globalPos())
            # when more than one item is selected display the contextual menu even if mouse is not above an item
            elif len(self.scene().selectedItems()) > 1:
                self._showDeviceContextualMenu(event.globalPos())
        #elif item and isinstance(item, NodeItem) and self._adding_link:
        #    self._userNodeLinking(event, item)
        else:
            super().contextMenuEvent(event)

    def mouseReleaseEvent(self, event):
        """
        Handles all mouse release events.

        :param: QMouseEvent instance
        """

        if self._selection_origin is not None and event.button() == QtCore.Qt.MouseButton.RightButton:
            position = event.position().toPoint()
            self._updateSelectionRectangle(position)
            dragged = self._selection_dragged
            self._endSelectionRectangle()
            event.accept()
            if dragged:
                self.toggleUiDeviceMenu()
                if self.scene().selectedItems():
                    self._showDeviceContextualMenu(event.globalPosition().toPoint())
            else:
                context = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Reason.Mouse, position,
                                                  event.globalPosition().toPoint(), event.modifiers())
                self._context_from_release = True
                try:
                    self.contextMenuEvent(context)
                finally:
                    self._context_from_release = False
                self.toggleUiDeviceMenu()
            return
        if self._dragging and event.button() != QtCore.Qt.MouseButton.RightButton:
            self._dragging = False
            if self._pan_origin is not None and not self._pan_moved:
                # A click without movement on empty canvas clears the selection.
                self.scene().clearSelection()
                self._main_window.uiStatusBar.clearMessage()
                self.toggleUiDeviceMenu()
            self._pan_origin = None
            self._restoreNavigationCursor()
            event.accept()
            return

        if self._drawing_preview is not None:
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                self._finishDrawing(event.position().toPoint())
            event.accept()
            return

        if self._containers.resizing():
            self._containers.finishResize()
            self._updateContainerCursor(event.position().toPoint())
            event.accept()
            return

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem):
                item.mouseRelease()

        # If the left  mouse button is not still pressed TOGETHER with the SHIFT key and neither is the middle button
        # this means the user is no longer trying to drag the view
        if self._dragging and not (event.buttons() == QtCore.Qt.MouseButton.LeftButton and event.modifiers() == QtCore.Qt.KeyboardModifier.ShiftModifier) and not (event.buttons() & QtCore.Qt.MouseButton.MiddleButton):
            self._dragging = False
            self._restoreNavigationCursor()
        else:
            item = self._containers.target(self.itemAt(event.position().toPoint()))
            if item is not None and not (event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier):
                item.setSelected(True)
            super().mouseReleaseEvent(event)

        self._containers.finishDrag()
        self.toggleUiDeviceMenu()
        self._containers.finishSelection()

    def wheelEvent(self, event):
        """
        Handles zoom in or out using the mouse wheel.

        :param: QWheelEvent instance
        """

        if event.modifiers() == QtCore.Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta()
            if delta is not None and delta.x() == 0 and delta.y() != 0:
                # CTRL is pressed then use the mouse wheel to zoom in or out.
                position = event.position().toPoint()
                # Smaller proportional steps; every event uses the current cursor.
                if self.scaleView(pow(2.0, delta.y() / 960.0), anchor=position):
                    project = self._topology.project()
                    if project is not None:
                        project.setZoom(round(self.transform().m11() * 100))
                        project.update()
            event.accept()
        else:
            super().wheelEvent(event)

    def scaleView(self, scale_factor, anchor=None):
        """
        Scale around the current cursor without moving its scene point on screen.

        Wheel zoom uses the event position rather than Qt's cached mouse anchor.
        View-only padding allows anchoring at scene edges and when the scaled
        project is smaller than the viewport; the project's scene is unchanged.
        """

        factor = self.transform().scale(scale_factor, scale_factor).mapRect(QtCore.QRectF(0, 0, 1, 1)).width()
        if factor < 0.10 or factor > 10:
            return False
        if anchor is None:
            self.scale(scale_factor, scale_factor)
        else:
            position = self.mapToScene(anchor)
            previous_anchor = self.transformationAnchor()
            self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.NoAnchor)
            try:
                self.scale(scale_factor, scale_factor)
                width, height = self.viewport().width() / factor, self.viewport().height() / factor
                visible = QtCore.QRectF(position.x() - anchor.x() / factor,
                                       position.y() - anchor.y() / factor, width, height)
                self.setSceneRect(self.sceneRect().united(visible.adjusted(-width, -height, width, height)))
                correction = self.mapToScene(anchor) - position
                self.translate(correction.x(), correction.y())
            finally:
                self.setTransformationAnchor(previous_anchor)
        self._main_window.uiStatusBar.showMessage("Zoom: {}%".format(round(self.transform().m11() * 100)), 5000)
        self.viewport().update()
        return True

    def keyPressEvent(self, event):
        """
        Handles all key press events for this view.

        :param event: QKeyEvent
        """

        if event.key() == QtCore.Qt.Key.Key_Control:
            self._updateResizeCursor(event.modifiers() | QtCore.Qt.KeyboardModifier.ControlModifier)
        if event.key() == QtCore.Qt.Key.Key_Escape and self._selection_origin is not None:
            self._endSelectionRectangle(restore=True)
            event.accept()
            return
        if event.key() == QtCore.Qt.Key.Key_Escape and self._isDrawing():
            self._cancelDrawing()
            event.accept()
            return
        if event.key() == QtCore.Qt.Key.Key_Escape:
            if self._containers.resizing():
                self._containers.cancelResize()
                self._updateContainerCursor(None)
                event.accept()
                return
            if self._containers.selectionPending():
                self._containers.cancelSelection()
                event.accept()
                return
            if self._containers.editing():
                self._containers.leave()
                self.scene().clearSelection()
                event.accept()
                return
        if event.key() == QtCore.Qt.Key.Key_Delete:
            # check if we are editing an LabelItem instance, then send the delete key event to it
            for item in self.scene().selectedItems():
                if (isinstance(item, LabelItem) or isinstance(item, TextItem)) and item.hasFocus():
                    super().keyPressEvent(event)
                    return
            self.deleteActionSlot()
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        """
        Handles all key release events for this view.

        :param event: QKeyEvent
        """

        if event.key() == QtCore.Qt.Key.Key_Control:
            self._updateResizeCursor(event.modifiers() & ~QtCore.Qt.KeyboardModifier.ControlModifier)
        super().keyReleaseEvent(event)

    def _updateResizeCursor(self, modifiers):
        """
        CTRL changes what the resize handle under the mouse does.

        :param modifiers: keyboard modifiers
        """

        position = self.viewport().mapFromGlobal(QtGui.QCursor.pos())
        item = self.scene().mouseGrabberItem() or self.itemAt(position)
        if isinstance(item, ResizableItem) and not self._isDrawing():
            item.updateResizeCursor(item.mapFromScene(self.mapToScene(position)), modifiers)

    def mouseMoveEvent(self, event):
        """
        Handles all mouse move events (mouse tracking has been enabled).

        :param event: QMouseEvent instance
        """

        if self._selection_origin is not None:
            self._updateSelectionRectangle(event.position().toPoint())
            event.accept()
            return
        if self._containers.resizing():
            self._containers.updateResize(event.position().toPoint(), bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier))
            event.accept()
            return
        if not event.buttons() and self._updateContainerCursor(event.position().toPoint()):
            # QGraphicsView would restore this cursor after the one of an item
            event.accept()
            return

        if self._dragging:
            # This if statement event checks to see if the user is dragging the scene
            # if so it sets the value of the scene scroll bars based on the change between
            # the previous and current mouse position
            if (self._pan_origin is not None and
                    (event.position().toPoint() - self._pan_origin).manhattanLength() >= QtWidgets.QApplication.startDragDistance()):
                self._pan_moved = True
            mapped_global_pos = self.mapFromGlobal(event.globalPosition())
            hBar = self.horizontalScrollBar()
            vBar = self.verticalScrollBar()
            delta = mapped_global_pos - self._last_mouse_position
            hBar.setValue(int(hBar.value() + (delta.x() if QtWidgets.QApplication.isRightToLeft() else -delta.x())))
            vBar.setValue(int(vBar.value() - delta.y()))
            self._last_mouse_position = mapped_global_pos
            event.accept()
            return
        if self._drawing_preview is not None:
            self._updateDrawing(event.position().toPoint())
            event.accept()
            return
        if self._adding_link and self._newlink and self._newlink in self.scene().items():
            # update the mouse position when the user is adding a link.
            self._newlink.setMousePoint(self.mapToScene(event.position().toPoint()))
            event.ignore()
        else:
            item = self.itemAt(event.position().toPoint())
            if item:
                # show item coords in the status bar
                coords = "X: {} Y: {} Z: {}".format(item.x(), item.y(), item.zValue())
                self._main_window.uiStatusBar.showMessage(coords)

            # force the children to redraw because of a problem with QGraphicsEffect
            for item in self.scene().selectedItems():
                for child in item.childItems():
                    child.update()
            super().mouseMoveEvent(event)
            self._containers.updateDrag()

    def _updateContainerCursor(self, position):
        """
        Shows the resize cursor on the edges of a selected container.

        :param position: position in the view, None to hide the resize cursor
        :returns: True if the resize cursor is shown
        """

        cursors = {"tl": QtCore.Qt.CursorShape.SizeFDiagCursor, "br": QtCore.Qt.CursorShape.SizeFDiagCursor,
                   "tr": QtCore.Qt.CursorShape.SizeBDiagCursor, "bl": QtCore.Qt.CursorShape.SizeBDiagCursor,
                   "l": QtCore.Qt.CursorShape.SizeHorCursor, "r": QtCore.Qt.CursorShape.SizeHorCursor,
                   "t": QtCore.Qt.CursorShape.SizeVerCursor, "b": QtCore.Qt.CursorShape.SizeVerCursor}
        adding = any((self._adding_link, self._adding_note, self._adding_rectangle, self._adding_ellipse, self._adding_line))
        found = self._containers.resizeEdgeAt(position) if position is not None and not adding else None
        if found:
            self.viewport().setCursor(cursors[found[1]])
            self._container_cursor = True
        elif self._container_cursor:
            self._container_cursor = False
            # show the cursor of the view again
            self.viewport().unsetCursor()
        return self._container_cursor

    def mouseDoubleClickEvent(self, event):
        """
        Handles all mouse double click events.

        :param event: QMouseEvent instance
        """

        if self._isDrawing():
            # the second click can be fast
            self.mousePressEvent(event)
            return

        item = self.itemAt(event.position().toPoint())

        if not self._adding_link:
            container = self._containers.containerAt(event.position().toPoint())
            if container and container.titleRect().contains(container.mapFromScene(self.mapToScene(event.position().toPoint()))):
                self._containers.edit(container)
                event.accept()
                return
            if container and not container.editing():
                self._containers.enter(container)
                event.accept()
                return
            if isinstance(item, NodeItem) and item.node().initialized():
                item.setSelected(True)
                if item.node().status() == Node.stopped or item.node().consoleType() == "none" or item.node().consoleType() is None:
                    self.configureSlot()
                    return
                else:
                    if item.node().bringToFront():
                        return
                    self.consoleFromItems(self.scene().selectedItems())
                    return
            elif isinstance(item, LabelItem) and isinstance(item.parentItem(), NodeItem):
                if item.parentItem().node().initialized():
                    item.parentItem().setSelected(True)
                    self.changeHostnameActionSlot()
                return
            elif isinstance(item, LineItem) and not item.locked():
                self._editStyle([item])
                return
        super().mouseDoubleClickEvent(event)

    def configureSlot(self, items=None):
        """
        Opens the node properties dialog.
        """

        if not items:
            items = []
            for item in self.scene().selectedItems():
                if isinstance(item, NodeItem) and item.node().initialized() and hasattr(item.node(), "configPage"):
                    items.append(item)
        with Progress.instance().context(min_duration=0):
            node_properties = NodePropertiesDialog(items, self._main_window)
            node_properties.setModal(True)
            node_properties.show()
            node_properties.exec()

    def dragMoveEvent(self, event):
        """
        Handles all drag move events.

        :param event: QDragMoveEvent instance
        """

        # check if what is dragged is handled by this view
        is_template = event.mimeData().hasFormat("application/x-gns3-template")
        self._containers.showDropTarget(self.mapToScene(event.position().toPoint()) if is_template else None)
        if event.mimeData().hasFormat("text/uri-list") or is_template:
            event.acceptProposedAction()
            event.accept()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        """
        Handles all drag leave events.

        :param event: QDragLeaveEvent instance
        """

        self._containers.showDropTarget(None)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        """
        Handles all drop events.

        :param event: QDropEvent instance
        """

        log.debug("Drop event received with mime data: {}".format(event.mimeData().formats()))
        # check if what has been dropped is handled by this view
        if event.mimeData().hasFormat("application/x-gns3-template"):
            container = self._containers.showDropTarget(self.mapToScene(event.position().toPoint()))
            self._containers.showDropTarget(None)
            template_id = event.mimeData().data("application/x-gns3-template").data().decode()
            event.setDropAction(QtCore.Qt.DropAction.CopyAction)
            event.accept()
            if event.modifiers() == QtCore.Qt.KeyboardModifier.ShiftModifier:
                max_nodes_per_line = 10  # max number of nodes on a single line
                offset = 100  # spacing between elements
                integer, ok = QtWidgets.QInputDialog.getInt(self, "Nodes", "Number of nodes:", 2, 1, 100, 1)
                if ok:
                    for node_number in range(integer):
                        x = event.position().x() - (150 // 2) + (node_number % max_nodes_per_line) * offset
                        y = event.position().y() - (70 // 2) + (node_number // max_nodes_per_line) * offset
                        if self.createNodeFromTemplateId(template_id, QtCore.QPointF(x, y), container) is False:
                            event.ignore()
                            break
            else:
                if self.createNodeFromTemplateId(template_id, event.position(), container) is False:
                    event.ignore()
        elif event.mimeData().hasFormat("text/uri-list") and event.mimeData().hasUrls():
            # This should not arrive but we received bug report with it...
            if len(event.mimeData().urls()) == 0:
                return
            if len(event.mimeData().urls()) > 1:
                QtWidgets.QMessageBox.critical(self, "Project files", "Please drop only one file")
                return
            path = event.mimeData().urls()[0].toLocalFile()
            if os.path.isfile(path):
                self._main_window.loadPath(path)
            event.acceptProposedAction()
        else:
            event.ignore()

    def _showDeviceContextualMenu(self, pos):
        """
        Create and display the device contextual menu on the view.

        :param pos: position where to display the menu
        """

        menu = QtWidgets.QMenu(parent=self)
        self.populateDeviceContextualMenu(menu)
        menu.exec(pos)
        menu.clear()
        # Make sure to deselect all items.
        # This is to prevent a bug on Windows
        # see https://github.com/GNS3/gns3-gui/issues/2986
        for it in self.scene().items():
            it.setSelected(False)

    def populateDeviceContextualMenu(self, menu):
        """
        Adds device actions to the device contextual menu.

        :param menu: QMenu instance
        """

        items = self.scene().selectedItems()
        if not items:
            return

        if True in list(map(lambda item: isinstance(item, NodeItem) and hasattr(item.node(), "configPage"), items)):
            # Action: Configure node
            configure_action = QtGui.QAction("Configure", menu)
            configure_action.setIcon(get_icon("configuration.svg"))
            configure_action.triggered.connect(self.configureActionSlot)
            menu.addAction(configure_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and item.node().console() is not None, items)):
            console_action = QtGui.QAction("Console", menu)
            console_action.setIcon(get_icon("console.svg"))
            console_action.triggered.connect(self.consoleActionSlot)
            menu.addAction(console_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and hasattr(item.node(), "auxConsole"), items)):
            aux_console_action = QtGui.QAction("Auxiliary console", menu)
            aux_console_action.setIcon(get_icon("aux-console.svg"))
            aux_console_action.triggered.connect(self.auxConsoleActionSlot)
            menu.addAction(aux_console_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and not item.node().isAlwaysOn(), items)):
            start_action = QtGui.QAction("Start", menu)
            start_action.setIcon(get_icon("start.svg"))
            start_action.triggered.connect(self.startActionSlot)
            menu.addAction(start_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and not item.node().isAlwaysOn(), items)):
            suspend_action = QtGui.QAction("Suspend", menu)
            suspend_action.setIcon(get_icon("pause.svg"))
            suspend_action.triggered.connect(self.suspendActionSlot)
            menu.addAction(suspend_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and not item.node().isAlwaysOn(), items)):
            stop_action = QtGui.QAction("Stop", menu)
            stop_action.setIcon(get_icon("stop.svg"))
            stop_action.triggered.connect(self.stopActionSlot)
            menu.addAction(stop_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and not item.node().isAlwaysOn(), items)):
            reload_action = QtGui.QAction("Reload", menu)
            reload_action.setIcon(get_icon("reload.svg"))
            reload_action.triggered.connect(self.reloadActionSlot)
            menu.addAction(reload_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and item.node().console() is not None, items)):
            console_edit_action = QtGui.QAction("Custom console", menu)
            console_edit_action.setIcon(get_icon("console_edit.svg"))
            console_edit_action.triggered.connect(self.customConsoleActionSlot)
            menu.addAction(console_edit_action)

        if True in list(map(lambda item: isinstance(item, NodeItem), items)):
            isolate_action = QtGui.QAction("Isolate", menu)
            isolate_action.setIcon(get_icon("link-pause.svg"))
            isolate_action.triggered.connect(self.isolateActionSlot)
            menu.addAction(isolate_action)

        if True in list(map(lambda item: isinstance(item, NodeItem), items)):
            unisolate_action = QtGui.QAction("Un-isolate", menu)
            unisolate_action.setIcon(get_icon("link-start.svg"))
            unisolate_action.triggered.connect(self.unisolateActionSlot)
            menu.addAction(unisolate_action)

        if True in list(map(lambda item: isinstance(item, NodeItem), items)):
            # Action: Change hostname
            change_hostname_action = QtGui.QAction("Change hostname", menu)
            change_hostname_action.setIcon(get_icon("show-hostname.svg"))
            change_hostname_action.triggered.connect(self.changeHostnameActionSlot)
            menu.addAction(change_hostname_action)

        if True in list(map(lambda item: isinstance(item, NodeItem), items)):
            # Action: Change symbol
            change_symbol_action = QtGui.QAction("Change symbol", menu)
            change_symbol_action.setIcon(get_icon("node_conception.svg"))
            change_symbol_action.triggered.connect(self.changeSymbolActionSlot)
            menu.addAction(change_symbol_action)

        if True in list(map(lambda item: isinstance(item, DrawingItem) or isinstance(item, NodeItem), items)):
            duplicate_action = QtGui.QAction("Duplicate", menu)
            duplicate_action.setIcon(get_icon("duplicate.svg"))
            duplicate_action.triggered.connect(self.duplicateActionSlot)
            menu.addAction(duplicate_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and hasattr(item.node(), "info"), items)):
            # Action: Show node information
            show_node_info_action = QtGui.QAction("Show node information", menu)
            show_node_info_action.setIcon(get_icon("help.svg"))
            show_node_info_action.triggered.connect(self.showNodeInfoSlot)
            menu.addAction(show_node_info_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and hasattr(item.node(), "nodeDir"), items)):
            # Action: Show in file manager
            show_in_file_manager_action = QtGui.QAction("Show in file manager", menu)
            show_in_file_manager_action.setIcon(get_icon("open.svg"))
            show_in_file_manager_action.triggered.connect(self.showInFileManagerSlot)
            menu.addAction(show_in_file_manager_action)

        if not sys.platform.startswith("darwin") and True in list(map(lambda item: isinstance(item, NodeItem) and hasattr(item.node(), "bringToFront"), items)):
            # Action: bring console or window to front (Windows and Linux only)
            bring_to_front_action = QtGui.QAction("Bring to front", menu)
            bring_to_front_action.setIcon(get_icon("front.svg"))
            bring_to_front_action.triggered.connect(self.bringToFrontSlot)
            menu.addAction(bring_to_front_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and bool(item.node().configFiles()), items)):
            import_config_action = QtGui.QAction("Import config", menu)
            import_config_action.setIcon(get_icon("import.svg"))
            import_config_action.triggered.connect(self.importConfigActionSlot)
            menu.addAction(import_config_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and bool(item.node().configFiles()), items)):
            export_config_action = QtGui.QAction("Export config", menu)
            export_config_action.setIcon(get_icon("export.svg"))
            export_config_action.triggered.connect(self.exportConfigActionSlot)
            menu.addAction(export_config_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and bool(item.node().configTextFiles()), items)):
            export_config_action = QtGui.QAction("Edit config", menu)
            export_config_action.setIcon(get_icon("edit.svg"))
            export_config_action.triggered.connect(self.editConfigActionSlot)
            menu.addAction(export_config_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and hasattr(item.node(), "idlepc"), items)):
            idlepc_action = QtGui.QAction("Idle-PC", menu)
            idlepc_action.setIcon(get_icon("calculate.svg"))
            idlepc_action.triggered.connect(self.idlepcActionSlot)
            menu.addAction(idlepc_action)

        if True in list(map(lambda item: isinstance(item, NodeItem) and hasattr(item.node(), "idlepc"), items)):
            auto_idlepc_action = QtGui.QAction("Auto Idle-PC", menu)
            auto_idlepc_action.setIcon(get_icon("calculate.svg"))
            auto_idlepc_action.triggered.connect(self.autoIdlepcActionSlot)
            menu.addAction(auto_idlepc_action)

        if True in list(map(lambda item: isinstance(item, LabelItem), items)):
            text_edit_action = QtGui.QAction("Text edit", menu)
            text_edit_action.setIcon(get_icon("show-hostname.svg"))
            text_edit_action.triggered.connect(self.textEditActionSlot)
            menu.addAction(text_edit_action)

        if True in list(map(lambda item: isinstance(item, TextItem), items)):
            text_edit_action = QtGui.QAction("Text edit", menu)
            text_edit_action.setIcon(get_icon("edit.svg"))
            text_edit_action.triggered.connect(self.textEditActionSlot)
            menu.addAction(text_edit_action)

        if True in list(map(lambda item: isinstance(item, ShapeItem) or isinstance(item, LineItem), items)):
            style_action = QtGui.QAction("Style", menu)
            style_action.setIcon(get_icon("node_conception.svg"))
            style_action.triggered.connect(self.styleActionSlot)
            menu.addAction(style_action)

        if True in list(map(lambda item: isinstance(item, LabelItem), items)) and False in list(map(lambda item: item.parentItem() is None, items)):
            # action only for port labels
            reset_label_position_action = QtGui.QAction("Reset position", menu)
            reset_label_position_action.setIcon(get_icon("reset.svg"))
            reset_label_position_action.triggered.connect(self.resetLabelPositionActionSlot)
            menu.addAction(reset_label_position_action)

        if self._containers.selectedItems():
            create_container_action = QtGui.QAction("Create container", menu)
            create_container_action.setIcon(self._main_window.uiCreateContainerAction.icon())
            create_container_action.triggered.connect(self._containers.createFromSelection)
            menu.addAction(create_container_action)

        containers = [item for item in items if isinstance(item, ContainerItem)]
        if len(containers) == 1:
            enter_container_action = QtGui.QAction("Enter container", menu)
            enter_container_action.setIcon(get_icon("container-enter.svg"))
            enter_container_action.triggered.connect(lambda: self._containers.enter(containers[0]))
            menu.addAction(enter_container_action)

            edit_container_action = QtGui.QAction("Edit container", menu)
            edit_container_action.setIcon(get_icon("edit.svg"))
            edit_container_action.triggered.connect(lambda: self._containers.edit(containers[0]))
            menu.addAction(edit_container_action)

        if containers:
            unpack_container_action = QtGui.QAction("Unpack container", menu)
            unpack_container_action.setIcon(self._main_window.uiUnpackContainerAction.icon())
            unpack_container_action.triggered.connect(self._containers.unpack)
            menu.addAction(unpack_container_action)

        # item must be a node or a drawing
        if True in list(map(lambda item: itemReference(item) is not None, items)):

            if len(items) > 1:
                horizontal_align_action = QtGui.QAction("Align horizontally", menu)
                horizontal_align_action.setIcon(get_icon("horizontally.svg"))
                horizontal_align_action.triggered.connect(self.horizontalAlignmentSlot)
                menu.addAction(horizontal_align_action)

                vertical_align_action = QtGui.QAction("Align vertically", menu)
                vertical_align_action.setIcon(get_icon("vertically.svg"))
                vertical_align_action.triggered.connect(self.verticalAlignmentSlot)
                menu.addAction(vertical_align_action)

            raise_layer_action = QtGui.QAction("Raise one layer", menu)
            raise_layer_action.setIcon(get_icon("raise_z_value.svg"))
            raise_layer_action.triggered.connect(self.raiseLayerActionSlot)
            menu.addAction(raise_layer_action)

            lower_layer_action = QtGui.QAction("Lower one layer", menu)
            lower_layer_action.setIcon(get_icon("lower_z_value.svg"))
            lower_layer_action.triggered.connect(self.lowerLayerActionSlot)
            menu.addAction(lower_layer_action)

            if len(items) > 1:
                lock_action = QtGui.QAction("Lock or unlock items", menu)
                lock_action.setIcon(get_icon("lock.svg"))
            else:
                item = items[0]
                if item.flags() & QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsMovable:
                    lock_action = QtGui.QAction("Lock item", menu)
                    lock_action.setIcon(get_icon("lock.svg"))
                else:
                    lock_action = QtGui.QAction("Unlock item", menu)
                    lock_action.setIcon(get_icon("unlock.svg"))
            lock_action.triggered.connect(self.lockActionSlot)
            menu.addAction(lock_action)

            delete_action = QtGui.QAction("Delete", menu)
            delete_action.setIcon(get_icon("delete.svg"))
            delete_action.triggered.connect(self.deleteActionSlot)
            menu.addAction(delete_action)

    def startActionSlot(self):
        """
        Slot to receive events from the start action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and hasattr(item.node(), "start") and item.node().initialized():
                item.node().start()

    def stopActionSlot(self):
        """
        Slot to receive events from the stop action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and hasattr(item.node(), "stop") and item.node().initialized():
                item.node().stop()

    def suspendActionSlot(self):
        """
        Slot to receive events from the suspend action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and hasattr(item.node(), "suspend") and item.node().initialized():
                item.node().suspend()

    def reloadActionSlot(self):
        """
        Slot to receive events from the reload action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and hasattr(item.node(), "reload") and item.node().initialized():
                item.node().reload()

    def isolateActionSlot(self):
        """
        Slot to receive events from the isolate action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and hasattr(item.node(), "isolate") and item.node().initialized():
                item.node().isolate()

    def unisolateActionSlot(self):
        """
        Slot to receive events from the unisolate action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and hasattr(item.node(), "unisolate") and item.node().initialized():
                item.node().unisolate()

    def configureActionSlot(self):
        """
        Slot to receive events from the configure action in the
        contextual menu.
        """

        items = []
        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and item.node().initialized() and hasattr(item.node(), "configPage"):
                items.append(item)

        if items:
            self.configureSlot(items)

    def changeHostnameActionSlot(self):
        """
        Slot to receive events from the change hostname action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and item.node().initialized():
                new_hostname, ok = QtWidgets.QInputDialog.getText(self, "Change hostname", "Hostname:", QtWidgets.QLineEdit.EchoMode.Normal, item.node().name())
                if ok:
                    if not new_hostname.strip():
                        QtWidgets.QMessageBox.critical(self, "Change hostname", "Hostname cannot be blank")
                        continue
                    item.node().update({"name": new_hostname})

    def changeSymbolActionSlot(self):
        """
        Slot to receive events from the change symbol action in the
        contextual menu.
        """

        items = []
        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and item.node().initialized():
                items.append(item)
        if items:
            dialog = SymbolSelectionDialog(self, items)
            dialog.show()
            dialog.exec()

    def showInFileManagerSlot(self):
        """
        Slot to receive events from the show in file manager action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and hasattr(item.node(), "nodeDir") and item.node().initialized():
                node = item.node()
                node_dir = node.nodeDir()
                if node_dir is None:
                    QtWidgets.QMessageBox.critical(self, "Show in file manager", "This node has no working directory")
                    break

                if os.path.exists(node_dir):
                    log.debug(f"Open {node_dir} in file manager")
                    if QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(node_dir)) is False:
                        QtWidgets.QMessageBox.critical(self, "Show in file manager", "Failed to open {}".format(node_dir))
                        break
                else:
                    reply = QtWidgets.QMessageBox.information(self, "Show in file manager", "The device directory is located in {} on {}\n\nCopy path to clipboard?".format(node_dir, node.compute().name()), QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
                    if reply == QtWidgets.QMessageBox.StandardButton.Yes:
                        QtWidgets.QApplication.clipboard().setText(node_dir)
                    break

    def consoleToNode(self, node, aux=False):
        """
        Start a console application to connect to a node.

        :param node: Node instance
        :param aux: auxiliary console mode

        :returns: False if the console application could not be started
        """

        if not hasattr(node, "console") or not node.initialized() or node.status() != Node.started:
            # returns True to ignore this node.
            return True

        if aux and not hasattr(node, "auxConsole"):
            # returns True to ignore this node.
            return True

        # TightVNC has lack support of IPv6 host at this moment
        if "vncviewer" in node.consoleCommand() and ":" in node.consoleHost():
            QtWidgets.QMessageBox.warning(self, "TightVNC", "TightVNC (vncviewer) may not start because of lack of IPv6 support.")

        try:
            node.openConsole(aux=aux)
        except (OSError, ValueError) as e:
            QtWidgets.QMessageBox.critical(self, "Console", "Cannot start console application: {}".format(e))
            return False
        return True

    def consoleFromItems(self, items):
        """
        Console from scene items.

        :param items: Item instances
        """

        nodes = {}
        node_initialized = False
        for item in items:
            if isinstance(item, NodeItem) and item.node().console() is not None and item.node().initialized():
                node_initialized = True
                if item.node().status() == Node.started:
                    node = item.node()
                    nodes[node.name()] = node

        if not nodes and node_initialized:
            if len(items) > 1:
                QtWidgets.QMessageBox.warning(self, "Console", "At least one node must be started before a console can be opened")
            else:
                QtWidgets.QMessageBox.warning(self, "Console", "This node must be started before a console can be opened")

        delay = self._main_window.settings()["delay_console_all"]
        counter = 0
        for name in sorted(nodes.keys(), key=str.casefold):
            node = nodes[name]
            callback = qpartial(self.consoleToNode, node)
            self._main_window.run_later(counter, callback)
            counter += delay

    def consoleFromAllItems(self):
        """
        Console from all scene items with console type different than "none"
        """

        items = [item for item in self.scene().items()
                 if isinstance(item, NodeItem) and item.node().consoleType() != "none"]
        nb_items = len(items)
        if nb_items > 10:
            proceed = QtWidgets.QMessageBox.question(self,
                                                     "Console to all nodes",
                                                     "You are about to open console windows to {} nodes. Are you sure?".format(nb_items),
                                                     QtWidgets.QMessageBox.StandardButton.Yes,
                                                     QtWidgets.QMessageBox.StandardButton.No)

            if proceed == QtWidgets.QMessageBox.StandardButton.No:
                return
        self.consoleFromItems(items)

    def consoleActionSlot(self):
        """
        Slot to receive events from the console action in the
        contextual menu.
        """

        self.consoleFromItems(self.scene().selectedItems())

    def customConsoleActionSlot(self):
        """
        Allow user to use a custom console for this VM
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and item.node().console() is not None and item.node().initialized():
                if item.node().consoleType() not in ("telnet", "serial", "vnc", "spice", "spice+agent"):
                    continue
                current_cmd = item.node().consoleCommand()
                console_type = item.node().consoleType()

                (ok, cmd) = ConsoleCommandDialog.getCommand(self, console_type=console_type, current=current_cmd)
                if ok:
                    try:
                        if item.node().status() != Node.started:
                            QtWidgets.QMessageBox.warning(self, "Console", "This node must be started before a console can be opened")
                            continue
                        item.node().openConsole(command=cmd)
                    except (OSError, ValueError) as e:
                        QtWidgets.QMessageBox.critical(self, "Console", "Cannot start console application: {}".format(e))

    def auxConsoleFromItems(self, items):
        """
        Aux console from scene items.

        :param items: Item instances
        """

        nodes = {}
        node_initialized = False
        for item in items:
            if isinstance(item, NodeItem) and hasattr(item.node(), "auxConsole") and item.node().initialized():
                node_initialized = True
                if item.node().status() == Node.started:
                    node = item.node()
                    nodes[node.name()] = node

        if not nodes and node_initialized:
            if len(items) > 1:
                QtWidgets.QMessageBox.warning(self, "Console", "At least one node must be started before a console can be opened")
            else:
                QtWidgets.QMessageBox.warning(self, "Console", "This node must be started before a console can be opened")

        delay = self._main_window.settings()["delay_console_all"]
        counter = 0
        for name in sorted(nodes.keys(), key=str.casefold):
            node = nodes[name]
            callback = qpartial(self.consoleToNode, node, aux=True)
            self._main_window.run_later(counter, callback)
            counter += delay

    def auxConsoleActionSlot(self):
        """
        Slot to receive events from the auxiliary console action in the
        contextual menu.
        """

        self.auxConsoleFromItems(self.scene().selectedItems())

    def importConfigActionSlot(self):
        """
        Slot to receive events from the import config action in the
        contextual menu.
        """

        items = []
        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and item.node().configFiles() and item.node().initialized():
                items.append(item)

        if not items:
            return

        for item in items:
            if len(item.node().configFiles()) == 1:
                config_file = item.node().configFiles()[0]
            else:
                config_file, ok = QtWidgets.QInputDialog.getItem(self, "Import file", "File to import?", item.node().configFiles(), 0, False)
                if not ok:
                    continue

            path, _ = QtWidgets.QFileDialog.getOpenFileName(self,
                                                            "Import {}".format(os.path.basename(config_file)),
                                                            self._import_config_directory,
                                                            "All files (*);;Config files (*.cfg)",
                                                            "Config files (*.cfg)")
            if not path:
                continue
            self._import_config_directory = os.path.dirname(path)
            item.node().importFile(config_file, path)

    def editConfigActionSlot(self):
        """
        Slot to receive event to edit the configuration file
        """

        items = []
        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and item.node().configTextFiles() and item.node().initialized():
                items.append(item)

        if not items:
            return

        for item in items:
            if len(item.node().configTextFiles()) == 1:
                config_file = item.node().configTextFiles()[0]
            else:
                config_file, ok = QtWidgets.QInputDialog.getItem(self, "Edit file", "File to edit?", item.node().configTextFiles(), 0, False)
                if not ok:
                    continue
            dialog = FileEditorDialog(item.node(), config_file, parent=self)
            dialog.show()
            dialog.exec()

    def exportConfigActionSlot(self):
        """
        Slot to receive events from the export config action in the
        contextual menu.
        """

        items = []
        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and item.node().configFiles() and item.node().initialized():
                items.append(item)

        if not items:
            return

        for item in items:
            for config_file in item.node().configFiles():
                path, ok = QtWidgets.QFileDialog.getSaveFileName(self, "Export file", os.path.join(self._export_config_directory, item.node().name() + "_" + os.path.basename(config_file)), "All files (*);;Config files (*.cfg)")
                if not path:
                    continue
                self._export_config_directory = os.path.dirname(path)
                item.node().exportFile(config_file, path)

    def showNodeInfoSlot(self):
        """
        Slot to receive events from the show node info action in the
        contextual menu.
        """

        items = self.scene().selectedItems()
        if len(items) != 1:
            QtWidgets.QMessageBox.critical(self, "Show node information", "Please select only one node")
            return
        item = items[0]
        if isinstance(item, NodeItem):
            dialog = NodeInfoDialog(item.node(), parent=self)
            dialog.show()
            dialog.exec()

    def bringToFrontSlot(self):
        """
        Slot to receive events from the bring to front action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, NodeItem) and hasattr(item.node(), "bringToFront"):
                item.node().bringToFront()

    def idlepcActionSlot(self):
        """
        Slot to receive events from the idlepc action in the
        contextual menu.
        """

        items = self.scene().selectedItems()
        if len(items) != 1:
            QtWidgets.QMessageBox.critical(self, "Idle-PC", "Please select only one router")
            return
        item = items[0]
        if isinstance(item, NodeItem) and hasattr(item.node(), "idlepc") and item.node().initialized():
            router = item.node()
            router.computeIdlepcs(self._idlepcCallback)

    def _idlepcCallback(self, result, error=False, context={}, **kwargs):
        """
        Slot to allow the user to select an idle-pc value.
        """

        if error:
            QtWidgets.QMessageBox.critical(self, "Idle-PC", "Error: {}".format(result["message"]))
        else:
            router = context["router"]
            log.debug("{} has received Idle-PC proposals".format(router.name()))
            idlepcs = result
            if idlepcs and idlepcs[0] != "0x0":
                dialog = IdlePCDialog(router, idlepcs, parent=self)
                dialog.show()
                dialog.exec()
            else:
                QtWidgets.QMessageBox.critical(self, "Idle-PC", "Sorry no Idle-PC values could be computed, please check again with Cisco IOS in a different state")

    def autoIdlepcActionSlot(self):
        """
        Slot to receive events from the auto idlepc action in the
        contextual menu.
        """

        items = self.scene().selectedItems()
        if len(items) != 1:
            QtWidgets.QMessageBox.critical(self, "Auto Idle-PC", "Please select only one router")
            return
        item = items[0]
        if isinstance(item, NodeItem) and hasattr(item.node(), "idlepc") and item.node().initialized():
            router = item.node()
            router.computeAutoIdlepc(self._autoIdlepcCallback)

    def _autoIdlepcCallback(self, result, error=False, context={}, **kwargs):
        """
        Slot to allow the user to select an idlepc value.
        """

        if error:
            QtWidgets.QMessageBox.critical(self, "Auto Idle-PC", "Error: {}".format(result["message"]))
        else:
            router = context["router"]
            idlepc = result["idlepc"]
            log.debug("{} has received the auto idle-pc value: {}".format(router.name(), idlepc))
            router.setIdlepc(idlepc)
            # apply Idle-PC to all routers with the same IOS image
            ios_image = os.path.basename(router.settings()["image"])
            for node in Topology.instance().nodes():
                if hasattr(node, "idlepc") and node.settings()["image"] == ios_image:
                    node.setIdlepc(idlepc)
            # apply the idle-pc to templates with the same IOS image
            router.module().updateImageIdlepc(ios_image, idlepc)
            QtWidgets.QMessageBox.information(self, "Auto Idle-PC", "Idle-PC value {} has been applied on {} and all templates with IOS image {}".format(idlepc,
                                                                                                                                                         router.name(),
                                                                                                                                                         ios_image))

    @staticmethod
    def drawingType(item):
        """
        Returns the type of a drawing, see createDrawingItem().

        :param item: DrawingItem instance
        """

        for drawing_type, drawing_class in (("container", ContainerItem), ("ellipse", EllipseItem), ("text", TextItem),
                                            ("rect", RectangleItem), ("line", LineItem)):
            if isinstance(item, drawing_class):
                return drawing_type
        return "image"

    def duplicateActionSlot(self):
        """
        Slot to receive events from the duplicate action in the
        contextual menu.
        """

        items = self._containers.selectedItems()
        if items:
            self._containers.duplicate(items)

    def styleActionSlot(self):
        """
        Slot to receive events from the style action in the
        contextual menu.
        """

        items = []
        for item in self.scene().selectedItems():
            if isinstance(item, ShapeItem) or isinstance(item, LineItem):
                items.append(item)
        if items:
            self._editStyle(items)

    def _editStyle(self, items):
        """
        Opens the style editor.

        :param items: list of ShapeItem and LineItem instances
        :returns: boolean (accepted or rejected)
        """

        style_dialog = StyleEditorDialog(self, items)
        # on the other side of the view, the changes are shown on the items
        position = QtCore.QPoint(10, 10)
        if self.mapFromScene(items[0].sceneBoundingRect().center()).x() < self.viewport().width() / 2:
            position.setX(max(10, self.viewport().width() - style_dialog.width() - 10))
        style_dialog.move(self.viewport().mapToGlobal(position))
        style_dialog.show()
        accepted = bool(style_dialog.exec())
        style_dialog.deleteLater()
        return accepted

    def textEditActionSlot(self):
        """
        Slot to receive events from the text edit action in the
        contextual menu.
        """

        items = []
        for item in self.scene().selectedItems():
            if isinstance(item, LabelItem) or isinstance(item, TextItem):
                items.append(item)
        if items:
            text_edit_dialog = TextEditorDialog(self._main_window, items)
            text_edit_dialog.show()
            text_edit_dialog.exec()

    def resetLabelPositionActionSlot(self):
        """
        Slot to receive events from the reset label position action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if isinstance(item, LabelItem) and item.parentItem():
                links = item.parentItem().links()
                for port in item.parentItem().node().ports():
                    # find the correct port associated with the label
                    if port.label() == item:
                        port.deleteLabel()
                        break
                # adjust all node links to force to re-display the label
                for link in links:
                    link.adjust()

    def _saveItem(self, item):
        """
        Saves an item, with its content if it is a container.

        :param item: item on the scene
        """

        if isinstance(item, ContainerItem):
            self._containers.save([item])
        elif itemReference(item):
            item.updateNode()

    def _alignableItems(self):
        """
        Returns the selected items that can be aligned: their positions are
        relative to the container they are in.

        :returns: list of items
        """

        items = self._containers.selectedItems()
        return [item for item in items if item.parentItem() is items[0].parentItem()]

    def horizontalAlignmentSlot(self):
        """
        Slot to receive events from the horizontal align action in the
        contextual menu.
        """

        horizontal_pos = None
        for item in self._alignableItems():
            if horizontal_pos is None:
                horizontal_pos = item.y() + item.boundingRect().height() / 2
            item.setX(item.x())
            item.setY(horizontal_pos - item.boundingRect().height() / 2)
            self._saveItem(item)

    def verticalAlignmentSlot(self):
        """
        Slot to receive events from the vertical align action in the
        contextual menu.
        """

        vertical_position = None
        for item in self._alignableItems():
            if vertical_position is None:
                vertical_position = item.x() + item.boundingRect().width() / 2
            item.setX(vertical_position - item.boundingRect().width() / 2)
            item.setY(item.y())
            self._saveItem(item)

    def raiseLayerActionSlot(self):
        """
        Slot to receive events from the raise one layer action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if item.parentItem() is None:
                if not (item.flags() & QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsMovable):
                    log.error("Cannot move object to a upper layer because it is locked")
                    continue
                item.setZValue(item.zValue() + 1)
                self._saveItem(item)
                item.update()

    def lowerLayerActionSlot(self):
        """
        Slot to receive events from the lower one layer action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if item.parentItem() is None:
                if not (item.flags() & QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsMovable):
                    log.error("Cannot move object to a lower layer because it is locked")
                    continue
                item.setZValue(item.zValue() - 1)
                self._saveItem(item)
                item.update()

    def lockActionSlot(self):
        """
        Slot to receive events from the lock action in the
        contextual menu.
        """

        for item in self.scene().selectedItems():
            if not isinstance(item, LinkItem) and not isinstance(item, LabelItem) and not isinstance(item, SvgIconItem):
                if item.locked() is True:
                    item.setLocked(False)
                else:
                    item.setLocked(True)
                if itemReference(item):
                    item.updateNode()
                item.update()

    def deleteActionSlot(self):
        """
        Slot to receive events from the delete action in the
        contextual menu.
        """

        selected_nodes = []
        selected_items = self._containers.withContent(self._containers.selectedItems())
        for item in selected_items:
            if isinstance(item, NodeItem):
                node = item.node()
                if node.locked():
                    QtWidgets.QMessageBox.critical(self, "Delete", "Cannot delete node '{}' because it is locked".format(node.name()))
                    return
                selected_nodes.append(node)
            if isinstance(item, DrawingItem) and item.locked():
                QtWidgets.QMessageBox.critical(self, "Delete", "Cannot delete drawing because it is locked")
                return
        if selected_nodes:
            if len(selected_nodes) > 1:
                question = "Do you want to permanently delete these {} nodes?".format(len(selected_nodes))
            else:
                question = "Do you want to permanently delete {}?".format(selected_nodes[0].name())
            reply = QtWidgets.QMessageBox.question(self, "Delete", question,
                                                   QtWidgets.QMessageBox.StandardButton.Yes, QtWidgets.QMessageBox.StandardButton.No)
            if reply == QtWidgets.QMessageBox.StandardButton.No:
                return
        parents = [item.parentItem() for item in selected_items if item.parentItem() and item.parentItem() not in selected_items]
        for item in selected_items:
            # Qt removes the children of an item with it
            setContainer(item, None)
        for item in selected_items:
            if isinstance(item, NodeItem):
                item.node().delete()
                self._topology.removeNode(item.node())
            else:
                item.delete()
        if parents:
            self._containers.save(parents)

        self.scene().clearSelection()
        self.toggleUiDeviceMenu()

    def allocateCompute(self, node_data, module_instance):
        """
        Allocates a server.
        :returns: allocated compute node
        """

        from .main_window import MainWindow
        mainwindow = MainWindow.instance()

        if "compute_id" in node_data:
            try:
                return ComputeManager.instance().getCompute(node_data["compute_id"])
            except KeyError:
                raise ModuleError("Compute {} doesn't exists".format(node_data["compute_id"]))

        server = server_select(mainwindow, node_data.get("node_type"))
        if server is None:
            raise ModuleError("Please select a server")
        return server

    def createNodeFromTemplateId(self, template_id, pos, container=None):
        """
        Ask the server to create a node using this template

        :param template_id: template ID
        :param pos: position in the view
        :param container: ContainerItem instance where the node is added
        """
        pos = self.mapToScene(pos.toPoint())
        callback = None
        if container:
            # the container can be moved before the server has created the node
            callback = qpartial(self._nodeCreatedInContainerCallback, container, container.mapFromScene(pos))
        return TemplateManager().instance().createNodeFromTemplateId(self._topology.project(), template_id, pos.x(), pos.y(), callback=callback)

    def _nodeCreatedInContainerCallback(self, container, position, result, error=False, **kwargs):
        """
        Callback to add a new node to a container.

        :param container: ContainerItem instance
        :param position: position relative to the container
        :param result: server response
        :param error: indicates an error (boolean)
        """

        if error or sip.isdeleted(container) or container.scene() is None:
            return
        item = self.nodeItemFromServer(result)
        if item:
            setContainer(item, container)
            setPosWithoutSnapping(item, container.mapToScene(position))
            self._containers.save([item])

    def nodeItemFromServer(self, node_data):
        """
        Returns the item of a new node. The notification that creates it can be
        received after the server response.

        :param node_data: node as returned by the server
        :returns: NodeItem instance or None
        """

        if self._topology.getNodeFromUuid(node_data["node_id"]) is None:
            self._topology.createNode(node_data)
        for item in self.scene().items():
            if isinstance(item, NodeItem) and item.node().node_id() == node_data["node_id"]:
                return item
        return None

    def createNodeItem(self, node, symbol, x, y):
        node.setSymbol(symbol)
        node.setPos(x, y)
        node_item = NodeItem(node)

        self.scene().addItem(node_item)
        self._topology.addNode(node)

        node.error_signal.connect(self._displayNodeErrorSlot)
        node.server_error_signal.connect(self._displayNodeErrorSlot)

        return node_item

    @qslot
    def _displayNodeErrorSlot(self, node_id, message, *args):
        """
        Show error send by a node to the user
        """
        node = Topology.instance().getNode(node_id)
        name = "Node"
        if node and node.name():
            name = node.name()
        if self._main_window and not sip.isdeleted(self._main_window):
            QtWidgets.QMessageBox.critical(self._main_window, name, message.strip())

    def createDrawingItem(self, type, x, y, z, locked=False, rotation=0, svg=None, drawing_id=None, create=True):

        if type == "container":
            item = ContainerItem(pos=QtCore.QPointF(x, y), z=z, locked=locked, project=self._topology.project(), drawing_id=drawing_id, svg=svg)
        elif type == "ellipse":
            item = EllipseItem(pos=QtCore.QPointF(x, y), z=z, locked=locked, rotation=rotation, project=self._topology.project(), drawing_id=drawing_id, svg=svg)
        elif type == "rect":
            item = RectangleItem(pos=QtCore.QPointF(x, y), z=z, locked=locked, rotation=rotation, project=self._topology.project(), drawing_id=drawing_id, svg=svg)
        elif type == "line":
            item = LineItem(pos=QtCore.QPointF(x, y), dst=QtCore.QPoint(200, 0), z=z, locked=locked, rotation=rotation, project=self._topology.project(), drawing_id=drawing_id, svg=svg)
        elif type == "image":
            item = ImageItem(pos=QtCore.QPointF(x, y), z=z, rotation=rotation, locked=locked, project=self._topology.project(), drawing_id=drawing_id, svg=svg)
        elif type == "text":
            item = TextItem(pos=QtCore.QPointF(x, y), z=z, rotation=rotation, locked=locked, project=self._topology.project(), drawing_id=drawing_id, svg=svg)

        if drawing_id is not None and type != "container":
            # changed by the import of a project
            item.setIdentity(drawingIdentity(svg) or drawing_id)
        if drawing_id is None and create:
            item.create()

        self.scene().addItem(item)
        self._topology.addDrawing(item)
        return item

    @QtCore.Property(QtGui.QColor)
    def drawingGridColor(self):
        """Returns the drawing grid color"""
        return self._drawing_grid_color

    @drawingGridColor.setter
    def drawingGridColor(self, color):
        """Sets the drawing grid color"""
        self._drawing_grid_color = color
        self.viewport().update()

    @QtCore.Property(QtGui.QColor)
    def nodeGridColor(self):
        """Returns the node grid color"""
        return self._node_grid_color

    @nodeGridColor.setter
    def nodeGridColor(self, color):
        """Sets the node grid color"""
        self._node_grid_color = color
        self.viewport().update()

    def resetGridColors(self):
        """Reset grid colors to defaults"""
        self._drawing_grid_color = self.DEFAULT_DRAWING_GRID_COLOR
        self._node_grid_color = self.DEFAULT_NODE_GRID_COLOR
        self.viewport().update()

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        self._containers.drawGuides(painter)

    def focusOutEvent(self, event):
        # A context menu or dialog steals focus: drop any unfinished gesture.
        if self._selection_origin is not None:
            self._endSelectionRectangle(restore=True)
        if self._drawing_preview is not None:
            self._cancelDrawing()
        if self._dragging:
            self._dragging = False
            self._pan_origin = None
            self._restoreNavigationCursor()
        self._containers.clearDrag()
        self._containers.finishResize()
        super().focusOutEvent(event)

    def drawBackground(self, painter, rect):
        super().drawBackground(painter, rect)
        if self._main_window.uiShowGridAction.isChecked():
            grids = [(self.drawingGridSize(), self._drawing_grid_color),
                     (self.nodeGridSize(), self._node_grid_color)]
            painter.save()
            for (grid, colour) in grids:
                if not grid:
                    continue
                painter.setPen(QtGui.QPen(colour))

                left = int(rect.left()) - (int(rect.left()) % grid)
                top = int(rect.top()) - (int(rect.top()) % grid)

                x = left
                while x < rect.right():
                    painter.drawLine(x, int(rect.top()), x, int(rect.bottom()))
                    x += grid
                y = top
                while y < rect.bottom():
                    painter.drawLine(int(rect.left()), y, int(rect.right()), y)
                    y += grid
            painter.restore()

    def toggleUiDeviceMenu(self):
        """ Hook which enables/disables uiDeviceMenu based on the current items selection"""
        items = self.scene().selectedItems()
        if len(items) > 0:
            self._main_window.uiDeviceMenu.setEnabled(True)
        else:
            self._main_window.uiDeviceMenu.setEnabled(False)
