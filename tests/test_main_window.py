# -*- coding: utf-8 -*-
#
# Copyright (C) 2018 GNS3 Technologies Inc.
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
import sys

from unittest.mock import MagicMock, patch


@pytest.fixture
def real_main_window():
    from gns3.main_window import MainWindow
    with patch.object(MainWindow, "run_later"):
        window = MainWindow()
    yield window
    window._local_config_timer.stop()
    window.deleteLater()


# Windows GUI doesn't support a local server starting with v3.0
@pytest.mark.skipif(sys.platform.startswith('win') is True, reason='Not for windows')
def test_main_window_settings_changed_signal(real_main_window):
    settings = real_main_window.settings()
    signal = MagicMock()
    real_main_window.settings_updated_signal = signal
    real_main_window.setSettings(settings)
    assert signal.emit.called


# Windows GUI doesn't support a local server starting with v3.0
@pytest.mark.skipif(sys.platform.startswith('win') is True, reason='Not for windows')
def test_main_window_settings_changed_slot(real_main_window):
    instance = MagicMock()
    manager = MagicMock()
    manager.instance.return_value = instance
    real_main_window._appliance_manager = manager
    real_main_window.settingsChangedSlot()
    assert instance.refresh.called


def test_navigation_toolbar_tracks_view_mode(real_main_window):
    window = real_main_window
    assert window.uiHandAction.isChecked()
    for action in (window.uiHandAction, window.uiSelectionAction):
        assert not action.icon().isNull()
        assert action.statusTip()
        button = window.uiAnnotationToolBar.widgetForAction(action)
        assert button.statusTip() == action.statusTip()
    window.uiSelectionAction.trigger()
    assert window.uiGraphicsView._navigation_mode == 'selection'
    assert not window.uiHandAction.isChecked()
    window.uiGraphicsView.setNavigationMode('hand')
    assert window.uiHandAction.isChecked()
    assert not window.uiSelectionAction.isChecked()


def test_line_toolbar_switches_between_authoring_tools(real_main_window):
    window = real_main_window
    window.uiDrawLineAction.trigger()
    assert window.uiGraphicsView._adding_line
    assert window.uiDrawLineAction.isChecked()
    window.uiDrawRectangleAction.trigger()
    assert window.uiGraphicsView._adding_rectangle
    assert not window.uiGraphicsView._adding_line
    assert not window.uiDrawLineAction.isChecked()


def test_drawing_tools_are_exclusive(real_main_window):
    window = real_main_window
    window.uiDrawRectangleAction.trigger()
    window.uiDrawEllipseAction.trigger()
    assert window.uiGraphicsView._adding_ellipse
    assert not window.uiGraphicsView._adding_rectangle
    assert window.uiDrawEllipseAction.isChecked()
    assert not window.uiDrawRectangleAction.isChecked()
