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

        if not self.uiKeepAspectRatioCheckBox.isChecked():
            return

        # keep both values inside their range without breaking the ratio
        width = max(self.uiWidthSpinBox.minimum(), self.uiHeightSpinBox.minimum() * self._ratio,
                    min(value, self.uiWidthSpinBox.maximum(), self.uiHeightSpinBox.maximum() * self._ratio))
        width_blocker = QtCore.QSignalBlocker(self.uiWidthSpinBox)
        height_blocker = QtCore.QSignalBlocker(self.uiHeightSpinBox)
        self.uiWidthSpinBox.setValue(round(width))
        self.uiHeightSpinBox.setValue(max(1, round(width / self._ratio)))
        width_blocker.unblock()
        height_blocker.unblock()

    def _heightSpinBoxValueChangedSlot(self, value):
        """
        Slot called when the height changes, updates the width
        when the aspect ratio is kept.

        :param value: new height
        """

        if self.uiKeepAspectRatioCheckBox.isChecked():
            self._widthSpinBoxValueChangedSlot(value * self._ratio)

    def dimensions(self):
        """
        Returns the chosen size.

        :returns: (width, height)
        """

        return self.uiWidthSpinBox.value(), self.uiHeightSpinBox.value()

    def keepAspectRatio(self):
        """
        Returns whether the aspect ratio is kept.

        :returns: boolean
        """

        return self.uiKeepAspectRatioCheckBox.isChecked()
