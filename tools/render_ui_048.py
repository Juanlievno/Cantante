"""Render the real Qt UI with the existing disposable, offline test fixture."""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
from pathlib import Path
from PySide6.QtCore import QEvent
from tests import test_qt_integration as qt

root = Path(__file__).resolve().parents[1]
output = root / 'docs/ui-048'
output.mkdir(exist_ok=True)
fixture = qt.QtIntegrationTests()
fixture.setUp()
w = fixture.window
w.timer.stop()
try:
    w.widget.resize(1280, 800)
    w.ui.categoryCombo.setCurrentIndex(w.ui.categoryCombo.findData('mouths'))
    qt.APP.processEvents()
    w.widget.grab().save(str(output / 'biblioteca.png'))
    w.ui.tabs.setCurrentIndex(2)
    w.widget.resize(1024, 768)
    qt.APP.processEvents()
    w.widget.grab().save(str(output / 'audio-midi-1024.png'))
    w.ui.modeCombo.setCurrentIndex(w.ui.modeCombo.findData('conversation'))
    w.daily.settings_button.setChecked(False)
    w.daily.poll()
    w.tick()
    qt.APP.processEvents()
    w.widget.grab().save(str(output / 'operacion.png'))
    print('Tres capturas Qt offline; sin dispositivos ni proveedor.')
finally:
    fixture.tearDown()
    w.stage.deleteLater()
    w.widget.deleteLater()
    w.deleteLater()
    qt.APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
