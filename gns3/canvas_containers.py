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
Manages the containers of the topology: selection, mouse gestures, content and duplication.
"""

import math

from .qt import QtCore, QtGui, QtWidgets, sip
from .dialogs.container_dialog import ContainerDialog
from .items.container_item import ContainerItem, itemReference, visibleRect
from .items.drawing_item import DrawingItem
from .items.label_item import LabelItem
from .items.node_item import NodeItem
from .items.utils import sceneZValue, setContainer, setPosWithoutSnapping


class CanvasContainers:

    """
    Containers of a graphics view.

    :param view: GraphicsView instance
    """

    # Distance (in screen pixels) from an edge where resizing starts
    RESIZE_MARGIN = 7

    # Distance (in screen pixels) from the center where an item is attracted to it
    CENTER_MARGIN = 6

    # Delay in milliseconds before trying again to use a server update during a drag
    RETRY_DELAY = 50

    def __init__(self, view):

        self._view = view
        self._editing = None
        # Waiting for the user to select the items of a new container
        self._selection_pending = False
        self._selection_started = False
        # Updates from the server received during a drag
        self._synchronize_scheduled = False
        self._restore_needed = False
        self._delayed_updates = {}
        self._clearGesture()

    def _clearGesture(self):
        """
        Forgets about the current drag or resize.
        """

        self._resize = None
        # Items being dragged and their position at the start
        self._dragged = {}
        self._dragged_labels = {}
        # Dragged items that can change of container, and the one they would be in
        self._drag_item = None
        self._drag_candidates = []
        self._drag_targets = {}
        self._highlighted = []
        self._unclipped = []
        # Container showing its center
        self._guide = None

    def reset(self):
        """
        Forgets about everything, when the scene is cleared.
        """

        self._editing = None
        self._selection_pending = False
        self._selection_started = False
        self._restore_needed = False
        self._delayed_updates = {}
        self._clearGesture()

    # --- content ---

    def containers(self):
        """
        Returns all the containers on the scene.

        :returns: list of ContainerItem
        """

        return [item for item in self._view.scene().items() if isinstance(item, ContainerItem)]

    def selectedItems(self):
        """
        Returns the selected nodes and drawings, without the content of the
        containers that are also selected.

        :returns: list of items
        """

        items = [item for item in self._view.scene().selectedItems() if itemReference(item)]
        return [item for item in items if not any(other.isAncestorOf(item) for other in items)]

    @staticmethod
    def withContent(items):
        """
        Adds the content of the containers to a list of items.

        :param items: list of items
        :returns: list of items
        """

        result = []
        for item in items:
            result.append(item)
            if isinstance(item, ContainerItem):
                result.extend(item.descendants())
        return result

    @staticmethod
    def isLocked(container):
        """
        Returns either a container, or one of those it is in, is locked.

        :param container: ContainerItem instance or None
        """

        while container:
            if container.locked():
                return True
            container = container.parentItem()
        return False

    def checkUnlocked(self, items):
        """
        Shows a message if one of the items, or something inside it, is locked.

        :param items: list of items
        :returns: False if something is locked
        """

        if any(item.locked() for item in self.withContent(items)):
            QtWidgets.QMessageBox.critical(self._view, "Locked items", "Unlock the selected items and their content first")
            return False
        return True

    def save(self, items):
        """
        Saves items with their content and the containers they are in.

        :param items: list of items
        """

        to_save = []
        for item in items:
            if sip.isdeleted(item) or item.scene() is not self._view.scene():
                continue
            to_save.extend(self.withContent([item]))
            parent = item.parentItem()
            while parent:
                to_save.append(parent)
                parent = parent.parentItem()
        to_save = list(dict.fromkeys(to_save))
        # The containers refer to the other items
        for item in to_save:
            if not isinstance(item, ContainerItem):
                item.updateNode()
        for item in to_save:
            if isinstance(item, ContainerItem):
                item.updateDrawing()
        self._view.topology().containers_changed_signal.emit()

    # --- updates from the server ---

    def delayUpdate(self, container, result):
        """
        Delays an update from the server if the container is being dragged.

        :param container: ContainerItem instance
        :param result: server response
        :returns: True if the update is delayed
        """

        if not self.isDragging(container):
            return False
        self._delayed_updates[container] = result
        self._synchronizeLater(self.RETRY_DELAY)
        return True

    def restoreLater(self):
        """
        Updates the content of the containers, once all the pending
        notifications have been processed.
        """

        self._restore_needed = True
        self._synchronizeLater(0)

    def _synchronizeLater(self, delay):
        """
        Schedules _synchronize().

        :param delay: delay in milliseconds
        """

        if not self._synchronize_scheduled:
            self._synchronize_scheduled = True
            QtCore.QTimer.singleShot(delay, self._synchronize)

    def _synchronize(self):
        """
        Uses the updates from the server, after the end of the current drag.
        """

        self._synchronize_scheduled = False
        if sip.isdeleted(self._view):
            return
        if self._dragged or self._resize:
            if self._restore_needed or self._delayed_updates:
                self._synchronizeLater(self.RETRY_DELAY)
            return
        updates, self._delayed_updates = self._delayed_updates, {}
        for container, result in updates.items():
            container.updateDrawingCallback(result)
        if self._restore_needed:
            self._restore_needed = False
            self.restore()

    def restore(self):
        """
        Puts the items in their container, as known by the server.

        What is not found (e.g. a node deleted by another client) is ignored.
        """

        containers = self.containers()
        items = {itemReference(item): item for item in self._view.scene().items() if itemReference(item)}
        owners = {}
        for container in containers:
            for member in container.savedMembers():
                item = items.get((member["type"], member["id"]))
                if item is None and container.isImported():
                    item = self._findImported(items, member)
                if item is None:
                    continue
                # It can be in two containers when another client moves it, until
                # the second update is received: it leaves its current container
                if item not in owners or item.parentItem() is owners[item]:
                    owners[item] = container

        for container in containers:
            # Two clients could move a container into each other
            visited = [container]
            while visited[-1] in owners:
                owner = owners[visited[-1]]
                if owner in visited:
                    del owners[visited[-1]]
                    break
                visited.append(owner)

        for item in items.values():
            if item.parentItem() and item.parentItem() is not owners.get(item):
                setContainer(item, None)
        for item, container in owners.items():
            if item.parentItem() is not container:
                setContainer(item, container)
        for container in containers:
            if container.isImported():
                container.updateDrawing()
        self._view.topology().containers_changed_signal.emit()

    @staticmethod
    def _findImported(items, member):
        """
        Finds an item whose ID has changed.

        :param items: dictionary of items
        :param member: saved member of a container
        :returns: item or None
        """

        candidates = []
        for (item_type, _), item in items.items():
            if item_type == member["type"]:
                key = item.node().name() if item_type == "node" else item.identity()
                if key == member["key"]:
                    candidates.append(item)
        return candidates[0] if len(candidates) == 1 else None

    # --- selection ---

    def editing(self):
        """
        Returns the container whose content is being edited.

        :returns: ContainerItem instance or None
        """

        return self._editing

    def enter(self, container):
        """
        Edits the content of a container.

        :param container: ContainerItem instance
        """

        self.leave()
        self._view.scene().clearSelection()
        parent = container.parentItem()
        while parent:
            parent.setEditing(False, open=True)
            parent = parent.parentItem()
        container.setEditing(True)
        self._editing = container
        self._view.showMessage("Editing {}, press Escape to leave the container".format(container.name()))

    def leave(self):
        """
        Stops to edit the content of a container.
        """

        self.clearDrag()
        for container in self.containers():
            container.setEditing(False)
        self._editing = None

    def target(self, item):
        """
        Returns what is selected and moved by the mouse: the outermost closed
        container of an item, or the item itself.

        :param item: item on the scene or None
        """

        target = item
        parent = item.parentItem() if item else None
        while parent:
            if isinstance(parent, ContainerItem) and not parent.editing() \
                    and (self._editing is None or not parent.isAncestorOf(self._editing)):
                target = parent
            parent = parent.parentItem()
        return target

    def containerAt(self, position):
        """
        Returns the innermost container under the mouse, if nothing else is above it.

        :param position: position in the view
        :returns: ContainerItem instance or None
        """

        item = self._view.itemAt(position)
        while item and not isinstance(item, ContainerItem):
            item = item.parentItem()
        if item is None:
            return None
        point = self._view.mapToScene(position)
        for container in self.containers():
            if item.isAncestorOf(container) and container.shape().contains(container.mapFromScene(point)):
                item = container
        return item

    def updateSelection(self):
        """
        Selects the closed containers as a whole instead of their content.
        """

        for item in self._view.scene().selectedItems():
            if not itemReference(item):
                continue
            target = item
            while target.parentItem() and self._editing not in (target, target.parentItem()):
                target = target.parentItem()
            if target is not item:
                item.setSelected(False)
                target.setSelected(True)

    # --- creation and edition ---

    def selectionPending(self):
        """
        Returns either the user has to select the items of a new container.
        """

        return self._selection_pending

    def cancelSelection(self):
        """
        Stops to wait for the items of a new container.
        """

        if self._selection_pending:
            self._view.showMessage("")
        self._selection_pending = False
        self._selection_started = False

    def startSelection(self):
        """
        Called when the user starts to select items.
        """

        self._selection_started = self._selection_pending

    def finishSelection(self):
        """
        Creates the container once the user has selected its items.
        """

        if self._selection_started:
            self._selection_started = False
            if self.selectedItems():
                self.cancelSelection()
                self.createFromSelection()

    def createFromSelection(self):
        """
        Creates a container with the selected items, or with the next ones to
        be selected.
        """

        items = self.selectedItems()
        if not items:
            self._selection_pending = True
            self._view.setFocus()  # to receive the escape key
            self._view.showMessage("Select the items to put in the container, press Escape to cancel")
            return
        if len({item.parentItem() for item in items}) > 1:
            QtWidgets.QMessageBox.critical(self._view, "Container", "The selected items must be in the same container")
            return

        container = self.add("Container", items)
        # so it is not changed by the updates from the server
        container.saveMembers()
        accepted = self._edit(container)
        if sip.isdeleted(container) or container.scene() is None:
            return
        if accepted:
            container.create()
            self.save([container])
        else:
            for item in container.members():
                setContainer(item, container.parentItem())
                item.setSelected(True)
            # the topology summary shows what is on the scene when a drawing is removed
            self._view.scene().removeItem(container)
            self._view.topology().removeDrawing(container)

    def add(self, name, items):
        """
        Adds a container around some items, without creating it on the server.

        :param name: name of the container
        :param items: list of items, in the same container
        :returns: ContainerItem instance
        """

        bounds = QtCore.QRectF()
        for item in items:
            bounds |= item.mapRectToScene(visibleRect(item))
        margin = QtCore.QPointF(max(2, bounds.width() * 0.15), max(2, bounds.height() * 0.15))
        bounds = QtCore.QRectF(bounds.topLeft() - margin - QtCore.QPointF(0, ContainerItem.TITLE_HEIGHT), bounds.bottomRight() + margin)
        rect = QtCore.QRectF(math.floor(bounds.x()), math.floor(bounds.y()),
                             max(20, math.ceil(bounds.width()) + 1), max(20, math.ceil(bounds.height()) + 1))
        parent = items[0].parentItem()
        if parent:
            # not larger than the container it is in
            rect = rect.intersected(parent.mapRectToScene(parent.rect())) or rect
        container = ContainerItem(name=name, project=self._view.topology().project(), width=rect.width(), height=rect.height())
        self._view.scene().addItem(container)
        self._view.topology().addDrawing(container)
        setContainer(container, parent)
        setPosWithoutSnapping(container, rect.topLeft())
        for item in items:
            item.setSelected(False)
            setContainer(item, container)
        container.setSelected(True)
        return container

    def edit(self, container):
        """
        Edits the name, size and style of a container.

        :param container: ContainerItem instance
        """

        if self._edit(container):
            self.save([container])

    def _edit(self, container):
        """
        Shows the dialog to edit a container, with a preview on the scene.

        :param container: ContainerItem instance
        :returns: True if the user accepted the changes
        """

        original = (container.name(), container.rect().width(), container.rect().height(), container.style())
        positions = {item: item.scenePos() for item in container.members()}
        rect = container.mapRectToScene(container.rect())

        def limit(width, height):
            return self._limitToParent(container, "br", rect, width, height)

        def preview(name, width, height, style):
            # the scene is cleared if the project is closed while the dialog is open
            if sip.isdeleted(container):
                return
            container.setName(name)
            container.setStyle(style)
            container.setDimensions(*limit(width, height))
            for item, position in positions.items():
                if not sip.isdeleted(item) and item.parentItem() is container:
                    setPosWithoutSnapping(item, position)
            smaller = width < original[1] or height < original[2]
            if style["shape"] != original[3]["shape"] or (smaller and style["shape"] != "rectangle"):
                container.fitMembers(limit)

        dialog = ContainerDialog(self._view, *original)
        content = container.contentRect()
        dialog.setMinimumDimensions(min(original[1], content.right()), min(original[2], content.bottom()))
        dialog.setMaximumDimensions(limit(container.MAX_SIZE, original[2])[0], limit(original[1], container.MAX_SIZE)[1])
        dialog.changed.connect(preview)
        dialog.show()
        accepted = bool(dialog.exec())
        values = dialog.values() if accepted else original
        dialog.changed.disconnect(preview)
        dialog.deleteLater()
        preview(*values)
        return accepted and not sip.isdeleted(container)

    def unpack(self):
        """
        Deletes the selected containers, their content stays on the scene.
        """

        containers = [item for item in self.selectedItems() if isinstance(item, ContainerItem)]
        if not self.checkUnlocked(containers):
            return
        self.leave()
        for container in containers:
            items = container.members()
            container.delete()
            for item in items:
                item.setSelected(True)
            self.save(items)

    def duplicate(self, items):
        """
        Duplicates nodes, drawings and containers with their content. The links
        are only duplicated inside the containers.

        :param items: list of items
        """

        view = self._view
        topology = view.topology()
        project = topology.project()
        offset = QtCore.QPointF(20, 20)
        originals = self.withContent(items)
        parents = {item: item.parentItem() for item in originals}
        contained = [item.node() for item in originals if isinstance(item, NodeItem) and item not in items]
        links = [link for link in topology.links() if link.sourceNode() in contained and link.destinationNode() in contained]
        nodes = [item for item in originals if isinstance(item, NodeItem)]
        copies = {}
        failed = []

        for item in originals:
            if isinstance(item, ContainerItem):
                name = self._copyName(item.name()) if item in items else item.name()
                copies[item] = ContainerItem(name=name, width=item.rect().width(), height=item.rect().height(),
                                             pos=item.scenePos() + offset, z=sceneZValue(item), locked=item.locked(), project=project)
                copies[item].setStyle(item.style())
                view.scene().addItem(copies[item])
                topology.addDrawing(copies[item])
            elif isinstance(item, DrawingItem):
                position = item.scenePos() + offset
                copies[item] = view.createDrawingItem(view.drawingType(item), int(position.x()), int(position.y()), sceneZValue(item),
                                                      locked=item.locked(), rotation=item.rotation(), svg=item.toSvg(), create=False)

        def finish():
            if topology.project() is not project:
                return
            if failed:
                for copy in copies.values():
                    if isinstance(copy, NodeItem):
                        copy.node().delete()
                        topology.removeNode(copy.node())
                    else:
                        view.scene().removeItem(copy)
                        topology.removeDrawing(copy)
                QtWidgets.QMessageBox.critical(view, "Duplicate", "Could not duplicate all the nodes, nothing has been duplicated")
                return
            for item, copy in copies.items():
                parent = copies.get(parents[item], parents[item])
                if parent and not sip.isdeleted(parent) and parent.scene():
                    setContainer(copy, parent)
            for copy in copies.values():
                if isinstance(copy, DrawingItem):
                    copy.create()
            for link in links:
                self._duplicateLink(link, {item.node(): copy.node() for item, copy in copies.items() if isinstance(item, NodeItem)})
            view.scene().clearSelection()
            for item in items:
                copies[item].setSelected(True)
            if any(isinstance(item, ContainerItem) or parents[item] for item in items):
                self.save([copies[item] for item in items])

        def duplicated(item, result, error=False):
            if topology.project() is not project:
                return
            nodes.remove(item)
            copy = None if error else view.nodeItemFromServer(result)
            if copy:
                copies[item] = copy
            else:
                failed.append(item)
            if not nodes:
                finish()

        if not nodes:
            finish()
        for item in list(nodes):
            position = item.scenePos() + offset
            item.node().duplicate(position.x(), position.y(), sceneZValue(item),
                                  callback=lambda result, error=False, item=item: duplicated(item, result, error))

    def _copyName(self, name):
        """
        Returns a name for the copy of a container.

        :param name: name of the container
        """

        names = [container.name() for container in self.containers()]
        copy_name = "Copy of {}".format(name)
        number = 2
        while copy_name in names:
            copy_name = "Copy {} of {}".format(number, name)
            number += 1
        return copy_name

    def _duplicateLink(self, link, nodes):
        """
        Connects the copies of two nodes.

        :param link: Link instance
        :param nodes: dictionary with the copy of each node
        """

        ends = []
        for node, original_port in ((link.sourceNode(), link.sourcePort()), (link.destinationNode(), link.destinationPort())):
            for port in nodes[node].ports():
                if port.adapterNumber() == original_port.adapterNumber() and port.portNumber() == original_port.portNumber():
                    ends.extend((nodes[node], port))
                    break
        if len(ends) == 4:
            self._view.addLink(*ends)

    # --- drag and drop ---

    def isDragging(self, item):
        """
        Returns either an item is being dragged, alone or with its container.

        :param item: item on the scene
        """

        return any(not sip.isdeleted(dragged) and (dragged is item or dragged.isAncestorOf(item)) for dragged in self._dragged)

    def startDrag(self, item):
        """
        Called when the mouse is pressed on an item.

        :param item: item on the scene or None
        """

        self.clearDrag()
        self._dragged_labels = {label: label.pos() for label in self._view.scene().selectedItems()
                                if isinstance(label, LabelItem) and isinstance(label.parentItem(), NodeItem) and label.parentItem().parentItem()}
        if item is None or not itemReference(item):
            return
        if isinstance(item, QtWidgets.QGraphicsTextItem) and item.textInteractionFlags() & QtCore.Qt.TextInteractionFlag.TextEditorInteraction:
            return  # selecting text in a note
        selected = [selected for selected in self._view.scene().selectedItems() if itemReference(selected)]
        self._dragged = {item: item.scenePos() for item in selected}
        parent = item.parentItem()
        if item.locked() or parent and not parent.editing():
            return
        self._drag_item = item
        # Everything can leave a container, but only the nodes are added to the
        # one they are dropped on
        self._drag_candidates = [candidate for candidate in selected if candidate.parentItem() is parent
                                 and (parent or isinstance(candidate, NodeItem))]

    def updateDrag(self):
        """
        Shows which containers would be changed if the items were dropped now.
        """

        self._clearFeedback()
        for item in self._drag_candidates:
            if sip.isdeleted(item) or item.scene() is None or item.scenePos() == self._dragged[item]:
                continue
            parent = item.parentItem()
            center = item.mapToScene(item.boundingRect().center())
            target = parent if self.isLocked(parent) else self._dropTarget(center, item)
            self._drag_targets[item] = target
            if parent and not parent.shape().contains(parent.mapFromScene(center)):
                self._setHighlight(parent, "leave")
                # show the item outside of its container
                while parent:
                    parent.setClipping(False)
                    self._unclipped.append(parent)
                    parent = parent.parentItem()
            if target and target is not item.parentItem():
                self._setHighlight(target, "enter")
            if item is self._drag_item:
                self._guide = target
        self._view.viewport().update()

    def finishDrag(self):
        """
        Puts the items that were dragged in their new container and saves them.
        """

        self.updateDrag()
        for label, position in self._dragged_labels.items():
            if sip.isdeleted(label) or label.pos() == position or label.parentItem().parentItem() is None:
                continue
            container = label.parentItem().parentItem()
            if not container.shape().contains(container.mapFromScene(label.mapToScene(label.boundingRect().center()))):
                # It would be hidden
                label.setPos(position)
        # The other nodes and drawings are saved by the view or when they are deselected
        to_save = [item for item, position in self._dragged.items() if not sip.isdeleted(item) and item.scenePos() != position
                   and (item.parentItem() or isinstance(item, ContainerItem))]
        for item, target in self._drag_targets.items():
            parent = item.parentItem()
            if self.isLocked(parent):
                if not parent.shape().contains(parent.mapFromScene(item.mapToScene(item.boundingRect().center()))):
                    # It would be hidden, and it cannot leave a locked container
                    setPosWithoutSnapping(item, self._dragged[item])
            elif target is not parent:
                setContainer(item, target)
                to_save.append(item)
                if parent:
                    to_save.append(parent)
        self.clearDrag()
        self.updateSelection()
        if to_save:
            self.save(to_save)

    def clearDrag(self):
        """
        Stops the current drag.
        """

        self._clearFeedback()
        self._dragged = {}
        self._dragged_labels = {}
        self._drag_item = None
        self._drag_candidates = []
        self._guide = None
        self._view.viewport().update()

    def _setHighlight(self, container, highlight):
        """
        Highlights a container until the next call to _clearFeedback().

        :param container: ContainerItem instance
        :param highlight: see ContainerItem.setHighlight()
        """

        container.setHighlight(highlight)
        self._highlighted.append(container)

    def _clearFeedback(self):
        """
        Removes what was shown by updateDrag() or showDropTarget().
        """

        for container in self._highlighted:
            if not sip.isdeleted(container):
                container.setHighlight(None)
        for container in self._unclipped:
            if not sip.isdeleted(container):
                container.setClipping(True)
        self._highlighted = []
        self._unclipped = []
        self._drag_targets = {}

    def _dropTarget(self, position, ignore=None):
        """
        Returns the container where something would be dropped.

        :param position: position on the scene
        :param ignore: item being dragged, it can be a container
        :returns: ContainerItem instance or None
        """

        for container in self._view.scene().items(position):
            if isinstance(container, ContainerItem) and not self.isLocked(container) and container is not ignore \
                    and not (ignore and ignore.isAncestorOf(container)):
                return container
        return None

    def showDropTarget(self, position):
        """
        Shows the container where a new node would be added.

        :param position: position on the scene, None to stop
        :returns: ContainerItem instance or None
        """

        self._clearFeedback()
        self._guide = self._dropTarget(position) if position is not None else None
        if self._guide:
            self._setHighlight(self._guide, "enter")
        self._view.viewport().update()
        return self._guide

    def snapToCenter(self, item, position):
        """
        Aligns the item being dragged with the center of its container.

        :param item: item being moved
        :param position: new position, relative to the container
        :returns: position, relative to the container
        """

        if item is not self._drag_item or self._guide is None or self._guide is not item.parentItem():
            return position
        center = item.mapRectToParent(item.boundingRect()).center() - item.pos()
        target = self._guide.rect().center() - center
        margin = self.CENTER_MARGIN / self._view.transform().m11()
        return QtCore.QPointF(target.x() if abs(position.x() - target.x()) <= margin else position.x(),
                              target.y() if abs(position.y() - target.y()) <= margin else position.y())

    def drawGuides(self, painter):
        """
        Draws the center lines of the container where something is dragged.

        :param painter: QPainter instance
        """

        if self._guide is None or sip.isdeleted(self._guide):
            return
        pen = QtGui.QPen(QtGui.QColor("red"), 1, QtCore.Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.save()
        painter.setClipPath(self._guide.mapToScene(self._guide.shape()), QtCore.Qt.ClipOperation.IntersectClip)
        painter.setPen(pen)
        rect = self._guide.mapRectToScene(self._guide.rect())
        painter.drawLine(QtCore.QPointF(rect.center().x(), rect.top()), QtCore.QPointF(rect.center().x(), rect.bottom()))
        painter.drawLine(QtCore.QPointF(rect.left(), rect.center().y()), QtCore.QPointF(rect.right(), rect.center().y()))
        painter.restore()

    # --- resize ---

    def resizeEdgeAt(self, position):
        """
        Returns which edge or corner of a selected container is under the mouse.

        :param position: position in the view
        :returns: (ContainerItem instance, edge), the edge is like in ImageItem.resizeEdgeAt(), or None
        """

        point = self._view.mapToScene(position)
        size = self.RESIZE_MARGIN / self._view.transform().m11()
        for container in self._view.scene().selectedItems():
            if not isinstance(container, ContainerItem) or container.locked():
                continue
            parent = container.parentItem()
            if parent and not parent.shape().contains(parent.mapFromScene(point)):
                continue  # this part is hidden
            rect = container.rect()
            local = container.mapFromScene(point)
            if not rect.adjusted(-size, -size, size, size).contains(local):
                continue
            # Leave the middle of a small container free so it can still be moved
            margin_x, margin_y = min(size, rect.width() / 4), min(size, rect.height() / 4)
            horizontal = "l" if local.x() <= margin_x else "r" if local.x() >= rect.width() - margin_x else ""
            vertical = "t" if local.y() <= margin_y else "b" if local.y() >= rect.height() - margin_y else ""
            if vertical + horizontal:
                return container, vertical + horizontal
        return None

    def resizing(self):
        """
        Returns either a container is being resized.
        """

        return self._resize is not None

    def startResize(self, position):
        """
        Starts to resize a container if its edge is under the mouse.

        :param position: position in the view
        :returns: True if the resize has started
        """

        found = self.resizeEdgeAt(position)
        if found is None:
            return False
        self.clearDrag()
        container, edge = found
        self._resize = (container, edge, self._view.mapToScene(position), container.mapRectToScene(container.rect()))
        return True

    def updateResize(self, position, keep_aspect_ratio=False):
        """
        Resizes the container up to the mouse, to the smallest size that shows
        all its content or to the edge of the container it is in.

        :param position: position in the view
        :param keep_aspect_ratio: boolean
        """

        container, edge, start, rect = self._resize
        delta = self._view.mapToScene(position) - start
        width = rect.width() + (-delta.x() if "l" in edge else delta.x() if "r" in edge else 0)
        height = rect.height() + (-delta.y() if "t" in edge else delta.y() if "b" in edge else 0)
        if keep_aspect_ratio:
            if len(edge) == 2:
                # Project the mouse onto the diagonal
                scale = (rect.width() * width + rect.height() * height) / (rect.width() ** 2 + rect.height() ** 2)
            elif edge in ("t", "b"):
                scale = height / rect.height()
            else:
                scale = width / rect.width()
            width, height = rect.width() * scale, rect.height() * scale
        width, height = self._limitSize(container, edge, rect, width, height, keep_aspect_ratio)
        width, height = self._limitToParent(container, edge, rect, width, height, keep_aspect_ratio)
        width = max(container.MIN_SIZE, min(container.MAX_SIZE, round(width)))
        height = max(container.MIN_SIZE, min(container.MAX_SIZE, round(height)))
        self._setGeometry(container, self._resizedRect(edge, rect, width, height))

    @staticmethod
    def _resizedRect(edge, rect, width, height):
        """
        Returns a rectangle with a new size, the sides opposite to the edge do
        not move.

        :param edge: edge or corner being dragged
        :param rect: QRectF before the resize
        :param width: new width
        :param height: new height
        :returns: QRectF
        """

        left = rect.right() - width if "l" in edge else rect.left()
        top = rect.bottom() - height if "t" in edge else rect.top()
        return QtCore.QRectF(left, top, width, height)

    def _limitSize(self, container, edge, rect, width, height, keep_aspect_ratio):
        """
        Limits the size of a container so it still shows all its content.

        :param container: ContainerItem instance
        :param edge: edge or corner being dragged
        :param rect: QRectF of the container on the scene, before the resize
        :param width: requested width
        :param height: requested height
        :param keep_aspect_ratio: boolean
        :returns: (width, height)
        """

        content = container.mapRectToScene(container.contentRect())
        if content.isEmpty():
            return width, height
        minimum_width = math.ceil(rect.right() - content.left() if "l" in edge else content.right() - rect.left())
        minimum_height = math.ceil(rect.bottom() - content.top() if "t" in edge else content.bottom() - rect.top())
        if keep_aspect_ratio:
            scale = max(width / rect.width(), minimum_width / rect.width(), minimum_height / rect.height())
            width, height = math.ceil(rect.width() * scale), math.ceil(rect.height() * scale)
        else:
            if "l" in edge or "r" in edge:
                width = max(width, minimum_width)
            if "t" in edge or "b" in edge:
                height = max(height, minimum_height)
        if container.style()["shape"] == "rectangle":
            return width, height

        # The corners of the frame are outside of the other shapes: what is
        # inside of the shape must not end up there
        shape = container.shape()
        frame = container.rect()
        points = []
        for item in container.members():
            bounds = item.sceneBoundingRect()
            points.extend((bounds.topLeft(), bounds.topRight(), bounds.bottomLeft(), bounds.bottomRight(), bounds.center()))

        def inside(size):
            resized = self._resizedRect(edge, rect, round(size[0]), round(size[1]))
            return {index for index, point in enumerate(points)
                    if shape.contains(QtCore.QPointF((point.x() - resized.left()) * frame.width() / resized.width(),
                                                     (point.y() - resized.top()) * frame.height() / resized.height()))}

        size = (max(width, rect.width()), max(height, rect.height()))
        expected = inside(size)
        return self._closestSize(size, (width, height), keep_aspect_ratio, lambda size: inside(size) >= expected)

    def _limitToParent(self, container, edge, rect, width, height, keep_aspect_ratio=False):
        """
        Limits the size of a container so it does not go past the frame of the
        container it is in.

        :param container: ContainerItem instance
        :param edge: edge or corner being dragged
        :param rect: QRectF of the container on the scene, before the resize
        :param width: requested width
        :param height: requested height
        :param keep_aspect_ratio: boolean
        :returns: (width, height)
        """

        parent = container.parentItem()
        if parent is None:
            return width, height
        frame = parent.mapRectToScene(parent.rect())
        maximum_width = max(rect.width(), math.floor(rect.right() - frame.left() if "l" in edge else frame.right() - rect.left()))
        maximum_height = max(rect.height(), math.floor(rect.bottom() - frame.top() if "t" in edge else frame.bottom() - rect.top()))
        if not keep_aspect_ratio:
            width, height = min(width, maximum_width), min(height, maximum_height)
        elif width > maximum_width or height > maximum_height:
            scale = min(maximum_width / rect.width(), maximum_height / rect.height())
            width, height = math.floor(rect.width() * scale), math.floor(rect.height() * scale)
        if parent.style()["shape"] == "rectangle":
            return width, height

        # The corners inside of the other shapes must stay there
        shape = parent.mapToScene(parent.shape())

        def inside(size):
            resized = self._resizedRect(edge, rect, round(size[0]), round(size[1]))
            corners = (resized.topLeft(), resized.topRight(), resized.bottomLeft(), resized.bottomRight())
            return {index for index, corner in enumerate(corners) if shape.contains(corner)}

        size = (min(width, rect.width()), min(height, rect.height()))
        expected = inside(size)
        return self._closestSize(size, (width, height), keep_aspect_ratio, lambda size: inside(size) >= expected)

    @staticmethod
    def _closestSize(size, target, keep_aspect_ratio, valid):
        """
        Changes a size as much as possible while it is valid.

        :param size: valid (width, height)
        :param target: requested (width, height)
        :param keep_aspect_ratio: False to change the width and the height one after the other
        :param valid: function that returns either a size is valid
        :returns: (width, height)
        """

        for step in ([(1, 1)] if keep_aspect_ratio else [(1, 0), (0, 1)]):
            change = [(end - start) * axis for start, end, axis in zip(size, target, step)]
            low, high = 0.0, 1.0
            if valid([start + delta for start, delta in zip(size, change)]):
                low = 1.0
            else:
                for _ in range(20):
                    middle = (low + high) / 2
                    if valid([start + delta * middle for start, delta in zip(size, change)]):
                        low = middle
                    else:
                        high = middle
            size = tuple(start + delta * low for start, delta in zip(size, change))
        return size

    def finishResize(self):
        """
        Saves the container that was resized.
        """

        if self._resize is not None:
            container, _, _, rect = self._resize
            self._resize = None
            if not sip.isdeleted(container) and container.mapRectToScene(container.rect()) != rect:
                self.save([container])

    def cancelResize(self):
        """
        Goes back to the size and position from before the resize.
        """

        container, _, _, rect = self._resize
        self._resize = None
        self._setGeometry(container, rect)

    @staticmethod
    def _setGeometry(container, rect):
        """
        Changes the size and position of a container, but not its content.

        :param container: ContainerItem instance
        :param rect: QRectF on the scene
        """

        positions = [(item, item.scenePos()) for item in container.members()]
        setPosWithoutSnapping(container, rect.topLeft())
        for item, position in positions:
            setPosWithoutSnapping(item, position)
        container.setDimensions(rect.width(), rect.height())
