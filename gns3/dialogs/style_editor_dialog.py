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
Style editor to edit Shape items.
"""

from ..qt import QtCore, QtWidgets, QtGui, sip_is_deleted
from ..ui.style_editor_dialog_ui import Ui_StyleEditorDialog
from ..items.shape_item import ShapeItem
from ..items.line_item import LineItem
from ..items.rectangle_item import RectangleItem


class StyleEditorDialog(QtWidgets.QDialog, Ui_StyleEditorDialog):

    """
    Style editor dialog. The changes are shown on the items right away
    and reverted if the dialog is cancelled.

    :param parent: parent widget
    :param items: list of items
    """

    def __init__(self, parent, items):

        super().__init__(parent)
        self.setupUi(self)

        self._items = items
        self._original_styles = [self._itemStyle(item) for item in items]
        # the form is shared with the link style editor, which has an apply button
        self.uiButtonBox.setStandardButtons(QtWidgets.QDialogButtonBox.StandardButton.Cancel | QtWidgets.QDialogButtonBox.StandardButton.Ok)
        for button in self.uiButtonBox.buttons():
            # share the whole width
            size_policy = button.sizePolicy()
            size_policy.setHorizontalPolicy(QtWidgets.QSizePolicy.Policy.Expanding)
            size_policy.setHorizontalStretch(1)
            button.setSizePolicy(size_policy)
        self.uiRotationSpinBox.setMinimum(-359)  # like the server
        self.uiWidthSpinBox.setRange(1, 1000000)
        self.uiHeightSpinBox.setRange(1, 1000000)
        self.uiColorPushButton.clicked.connect(self._setColorSlot)
        self.uiBorderColorPushButton.clicked.connect(self._setBorderColorSlot)

        self.uiBorderStyleComboBox.addItem("Solid", QtCore.Qt.PenStyle.SolidLine)
        self.uiBorderStyleComboBox.addItem("Dash", QtCore.Qt.PenStyle.DashLine)
        self.uiBorderStyleComboBox.addItem("Dot", QtCore.Qt.PenStyle.DotLine)
        self.uiBorderStyleComboBox.addItem("Dash Dot", QtCore.Qt.PenStyle.DashDotLine)
        self.uiBorderStyleComboBox.addItem("Dash Dot Dot", QtCore.Qt.PenStyle.DashDotDotLine)
        if True not in list(map(lambda item: isinstance(item, LineItem), items)):
            self.uiBorderStyleComboBox.addItem("No border", QtCore.Qt.PenStyle.NoPen)
            self.uiBorderWidthSpinBox.setMinimum(0)

        # use the first item in the list as the model
        first_item = items[0]
        pen = first_item.pen()
        if hasattr(first_item, "brush"):  # Line don't have brush
            brush = first_item.brush()
            self._color = brush.color()
            self.uiColorPushButton.setStyleSheet("background-color: rgba({}, {}, {}, {});".format(self._color.red(),
                                                                                                  self._color.green(),
                                                                                                  self._color.blue(),
                                                                                                  self._color.alpha()))
        else:
            self.uiColorLabel.hide()
            self.uiColorPushButton.hide()
            self._color = None

        self._border_color = pen.color()
        self.uiBorderColorPushButton.setStyleSheet("background-color: rgba({}, {}, {}, {});".format(self._border_color.red(),
                                                                                                    self._border_color.green(),
                                                                                                    self._border_color.blue(),
                                                                                                    self._border_color.alpha()))
        if isinstance(first_item, RectangleItem):
            # use the horizontal corner radius first and then the vertical one if it's not set
            # maybe we allow configuring them separately in the future
            corner_radius = first_item.horizontalCornerRadius()
            if not corner_radius:
                corner_radius = first_item.verticalCornerRadius()
            self.uiCornerRadiusSpinBox.setValue(corner_radius)
        else:
            self.uiCornerRadiusLabel.hide()
            self.uiCornerRadiusSpinBox.hide()
        self.uiRotationSpinBox.setValue(int(first_item.rotation()))
        self.uiBorderWidthSpinBox.setValue(pen.width())
        if isinstance(first_item, ShapeItem):
            rect = first_item.rect()
            self.uiWidthSpinBox.setValue(int(rect.width()))
            self.uiHeightSpinBox.setValue(int(rect.height()))
        else:
            self.uiWidthSpinBox.hide()
            self.uiWidthLabel.hide()
            self.uiHeightSpinBox.hide()
            self.uiHeightLabel.hide()
            self.uiKeepAspectRatioCheckBox.hide()
        index = self.uiBorderStyleComboBox.findData(pen.style())
        if index != -1:
            self.uiBorderStyleComboBox.setCurrentIndex(index)
        self._updateAspectRatioSlot()

        self.uiBorderWidthSpinBox.valueChanged.connect(self._applyBorderSlot)
        self.uiBorderStyleComboBox.currentIndexChanged.connect(self._applyBorderSlot)
        self.uiWidthSpinBox.valueChanged.connect(self._widthSpinBoxValueChangedSlot)
        self.uiHeightSpinBox.valueChanged.connect(self._heightSpinBoxValueChangedSlot)
        self.uiKeepAspectRatioCheckBox.toggled.connect(self._updateAspectRatioSlot)
        self.uiCornerRadiusSpinBox.valueChanged.connect(self._applyCornerRadiusSlot)
        self.uiRotationSpinBox.valueChanged.connect(self._applyRotationSlot)
        self.adjustSize()

    def _setColorSlot(self):
        """
        Slot to select the filling color.
        """

        color = QtWidgets.QColorDialog.getColor(self._color, self, "Select Color", QtWidgets.QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if color.isValid():
            self._color = color
            self.uiColorPushButton.setStyleSheet("background-color: rgba({}, {}, {}, {});".format(self._color.red(),
                                                                                                  self._color.green(),
                                                                                                  self._color.blue(),
                                                                                                  self._color.alpha()))
            self._applyColor()

    def _setBorderColorSlot(self):
        """
        Slot to select the border color.
        """

        color = QtWidgets.QColorDialog.getColor(self._border_color, self, "Select Color", QtWidgets.QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if color.isValid():
            self._border_color = color
            self.uiBorderColorPushButton.setStyleSheet("background-color: rgba({}, {}, {}, {});".format(self._border_color.red(),
                                                                                                        self._border_color.green(),
                                                                                                        self._border_color.blue(),
                                                                                                        self._border_color.alpha()))
            self._applyBorderSlot()

    def _updateAspectRatioSlot(self, *args):
        """
        Slot called when the aspect ratio is kept or not, the one to keep
        is the current one.
        """

        self._ratio = self.uiWidthSpinBox.value() / self.uiHeightSpinBox.value()

    def _widthSpinBoxValueChangedSlot(self, value):
        """
        Slot called when the width changes, updates the height
        when the aspect ratio is kept.

        :param value: new width
        """

        if self.uiKeepAspectRatioCheckBox.isChecked():
            self._updateOtherSpinBox(self.uiHeightSpinBox, value / self._ratio)
        self._applyDimensions()

    def _heightSpinBoxValueChangedSlot(self, value):
        """
        Slot called when the height changes, updates the width
        when the aspect ratio is kept.

        :param value: new height
        """

        if self.uiKeepAspectRatioCheckBox.isChecked():
            self._updateOtherSpinBox(self.uiWidthSpinBox, value * self._ratio)
        self._applyDimensions()

    def _updateOtherSpinBox(self, spin_box, value):
        """
        Updates the field that is not being edited. The edited one is never
        changed, it would replace what the user is typing.

        :param spin_box: QSpinBox instance
        :param value: new value
        """

        spin_box.blockSignals(True)
        spin_box.setValue(round(min(value, spin_box.maximum())))
        spin_box.blockSignals(False)

    def _editedItems(self, item_type=object):
        """
        Returns the items to update. On multi-selection it's possible to
        select many type of items.

        :param item_type: only return the items of this type
        """

        # the scene is cleared if the project is closed while the dialog is open
        return [item for item in self._items if not sip_is_deleted(item) and isinstance(item, item_type)]

    def _applyColor(self):
        """
        Applies the filling color.
        """

        for item in self._editedItems(ShapeItem):
            item.setBrush(QtGui.QBrush(self._color))

    def _applyBorderSlot(self, *args):
        """
        Applies the border color, width and style.
        """

        border_width = self.uiBorderWidthSpinBox.value()
        border_style = QtCore.Qt.PenStyle(self.uiBorderStyleComboBox.currentData())
        if border_width == 0:
            # Qt draws a pen without width as a thin line
            border_style = QtCore.Qt.PenStyle.NoPen
        pen = QtGui.QPen(self._border_color, border_width, border_style, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin)
        for item in self._editedItems():
            item.setPen(pen)

    def _applyDimensions(self):
        """
        Applies the width and height.
        """

        for item in self._editedItems(ShapeItem):
            item.setWidthAndHeight(self.uiWidthSpinBox.value(), self.uiHeightSpinBox.value())

    def _applyCornerRadiusSlot(self, corner_radius):
        """
        Applies the corner radius.

        :param corner_radius: new corner radius
        """

        for item in self._editedItems(RectangleItem):
            # use the corner radius for both horizontal (rx) and vertical (ry)
            # maybe we support setting them separately in the future
            item.setHorizontalCornerRadius(corner_radius)
            item.setVerticalCornerRadius(corner_radius)
            item.update()

    def _applyRotationSlot(self, rotation):
        """
        Applies the rotation.

        :param rotation: new rotation
        """

        for item in self._editedItems():
            item.rotateAroundCenter(rotation)

    @staticmethod
    def _itemStyle(item):
        """
        Returns the current style of an item.

        :param item: ShapeItem or LineItem instance
        :returns: list of (method, arguments) to call to get this style back
        """

        style = [(item.setPen, (item.pen(),)), (item.setRotation, (item.rotation(),)), (item.setPosWithoutSnapping, (item.pos(),))]
        if isinstance(item, ShapeItem):
            style.append((item.setBrush, (item.brush(),)))
            style.append((item.setWidthAndHeight, (item.rect().width(), item.rect().height())))
        if isinstance(item, RectangleItem):
            style.append((item.setHorizontalCornerRadius, (item.horizontalCornerRadius(),)))
            style.append((item.setVerticalCornerRadius, (item.verticalCornerRadius(),)))
        return style

    def done(self, result):
        """
        Called when the dialog is closed.

        :param result: boolean (accepted or rejected)
        """

        if not result:
            for item, style in zip(self._items, self._original_styles):
                if not sip_is_deleted(item):
                    for method, arguments in style:
                        method(*arguments)
                    item.update()
        super().done(result)
