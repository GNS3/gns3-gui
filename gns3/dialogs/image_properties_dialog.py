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
Dialog to choose the size of an image before it is added to the topology.
"""

from ..qt import QtCore, QtWidgets
from ..ui.image_properties_dialog_ui import Ui_uiImagePropertiesDialog


class ImagePropertiesDialog(QtWidgets.QDialog, Ui_uiImagePropertiesDialog):

    """
    Image properties dialog.

    :param parent: parent widget
    :param width: image width
    :param height: image height
    """

    # new width and height
    dimensionsChanged = QtCore.Signal(int, int)

    def __init__(self, parent, width, height):

        super().__init__(parent)
        self.setupUi(self)

        self._ratio = width / max(height, 1)
        self.uiWidthSpinBox.setValue(max(1, round(width)))
        self.uiHeightSpinBox.setValue(max(1, round(height)))
        self.uiWidthSpinBox.valueChanged.connect(self._widthSpinBoxValueChangedSlot)
        self.uiHeightSpinBox.valueChanged.connect(self._heightSpinBoxValueChangedSlot)

    def _widthSpinBoxValueChangedSlot(self, value):
        """
        Slot called when the width changes, updates the height
        when the aspect ratio is kept.

        :param value: new width
        """

        if self.uiKeepAspectRatioCheckBox.isChecked():
            self._updateOtherSpinBox(self.uiHeightSpinBox, value / self._ratio)
        self.dimensionsChanged.emit(*self.dimensions())

    def _heightSpinBoxValueChangedSlot(self, value):
        """
        Slot called when the height changes, updates the width
        when the aspect ratio is kept.

        :param value: new height
        """

        if self.uiKeepAspectRatioCheckBox.isChecked():
            self._updateOtherSpinBox(self.uiWidthSpinBox, value * self._ratio)
        self.dimensionsChanged.emit(*self.dimensions())

    def _updateOtherSpinBox(self, spin_box, value):
        """
        Updates the field that is not being edited. The edited one is never
        changed, it would replace what the user is typing.

        :param spin_box: QSpinBox instance
        :param value: new value
        """

        blocker = QtCore.QSignalBlocker(spin_box)
        spin_box.setValue(round(min(value, spin_box.maximum())))
        blocker.unblock()

    def dimensions(self):
        """
        Returns the chosen size.

        :returns: (width, height)
        """

        return self.uiWidthSpinBox.value(), self.uiHeightSpinBox.value()
