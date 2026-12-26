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
Dialog to edit a container.
"""

import math

from ..qt import QtCore, QtGui, QtWidgets
from ..ui.container_dialog_ui import Ui_uiContainerDialog


class ContainerDialog(QtWidgets.QDialog, Ui_uiContainerDialog):

    """
    Container dialog.

    :param parent: parent widget
    :param name: name of the container
    :param width: width of the container
    :param height: height of the container
    :param style: style of the container, see ContainerItem.style()
    """

    # new name, width, height and style
    changed = QtCore.Signal(str, int, int, dict)

    def __init__(self, parent, name, width, height, style):

        super().__init__(parent)
        self.setupUi(self)

        self._color = QtGui.QColor(style["color"])
        self._border_color = QtGui.QColor(style["border_color"])
        self._updateButtonColor(self.uiColorPushButton, self._color)
        self._updateButtonColor(self.uiBorderColorPushButton, self._border_color)

        for shape in ("rectangle", "ellipse", "triangle"):
            self.uiShapeComboBox.addItem(shape.capitalize(), shape)
        self.uiShapeComboBox.setCurrentIndex(self.uiShapeComboBox.findData(style["shape"]))
        self.uiBorderStyleComboBox.addItem("Solid", QtCore.Qt.PenStyle.SolidLine.value)
        self.uiBorderStyleComboBox.addItem("Dash", QtCore.Qt.PenStyle.DashLine.value)
        self.uiBorderStyleComboBox.addItem("Dot", QtCore.Qt.PenStyle.DotLine.value)
        self.uiBorderStyleComboBox.addItem("Dash Dot", QtCore.Qt.PenStyle.DashDotLine.value)
        self.uiBorderStyleComboBox.addItem("Dash Dot Dot", QtCore.Qt.PenStyle.DashDotDotLine.value)
        self.uiBorderStyleComboBox.addItem("No border", QtCore.Qt.PenStyle.NoPen.value)
        self.uiBorderStyleComboBox.setCurrentIndex(self.uiBorderStyleComboBox.findData(style["border_style"]))
        self.uiBorderWidthSpinBox.setValue(style["border_width"])
        self.uiWidthSpinBox.setValue(round(width))
        self.uiHeightSpinBox.setValue(round(height))
        self.uiNameLineEdit.setText(name)
        self.uiNameLineEdit.selectAll()
        self.uiNameLineEdit.setFocus()

        self.uiColorPushButton.clicked.connect(self._setColorSlot)
        self.uiBorderColorPushButton.clicked.connect(self._setBorderColorSlot)
        self.uiNameLineEdit.textChanged.connect(self._changedSlot)
        self.uiShapeComboBox.currentIndexChanged.connect(self._changedSlot)
        self.uiBorderStyleComboBox.currentIndexChanged.connect(self._changedSlot)
        self.uiBorderWidthSpinBox.valueChanged.connect(self._changedSlot)
        self.uiWidthSpinBox.valueChanged.connect(self._changedSlot)
        self.uiHeightSpinBox.valueChanged.connect(self._changedSlot)

    def setMinimumDimensions(self, width, height):
        """
        Sets the smallest size that can be chosen.

        :param width: minimum width
        :param height: minimum height
        """

        self.uiWidthSpinBox.setMinimum(max(1, math.ceil(width)))
        self.uiHeightSpinBox.setMinimum(max(1, math.ceil(height)))

    def setMaximumDimensions(self, width, height):
        """
        Sets the largest size that can be chosen.

        :param width: maximum width
        :param height: maximum height
        """

        self.uiWidthSpinBox.setMaximum(math.floor(width))
        self.uiHeightSpinBox.setMaximum(math.floor(height))

    def _updateButtonColor(self, button, color):
        """
        Shows a color on its button.

        :param button: QPushButton instance
        :param color: QColor instance
        """

        button.setStyleSheet("background-color: rgba({}, {}, {}, {});".format(color.red(), color.green(), color.blue(), color.alpha()))

    def _setColorSlot(self):
        """
        Slot to select the filling color.
        """

        color = QtWidgets.QColorDialog.getColor(self._color, self, "Select Color", QtWidgets.QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if color.isValid():
            self._color = color
            self._updateButtonColor(self.uiColorPushButton, color)
            self._changedSlot()

    def _setBorderColorSlot(self):
        """
        Slot to select the border color.
        """

        color = QtWidgets.QColorDialog.getColor(self._border_color, self, "Select Color", QtWidgets.QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if color.isValid():
            self._border_color = color
            self._updateButtonColor(self.uiBorderColorPushButton, color)
            self._changedSlot()

    def _changedSlot(self, *args):
        """
        Slot called when a value has changed.
        """

        name = self.uiNameLineEdit.text().strip()
        self.uiButtonBox.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setEnabled(bool(name))
        self.changed.emit(*self.values())

    def values(self):
        """
        Returns the values of the dialog.

        :returns: (name, width, height, style)
        """

        style = {"shape": self.uiShapeComboBox.currentData(),
                 "color": self._color.name(QtGui.QColor.NameFormat.HexArgb),
                 "border_color": self._border_color.name(QtGui.QColor.NameFormat.HexArgb),
                 "border_width": self.uiBorderWidthSpinBox.value(),
                 "border_style": self.uiBorderStyleComboBox.currentData()}
        return self.uiNameLineEdit.text().strip(), self.uiWidthSpinBox.value(), self.uiHeightSpinBox.value(), style
