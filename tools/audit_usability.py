"""Short offline usability probes on disposable data; never opens audio or APIs."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
os.environ.update(QT_QPA_PLATFORM='offscreen', PYGAME_HIDE_SUPPORT_PROMPT='1')
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from cantante.desktop.project import Project
from cantante.desktop.runtime import Runtime
from cantante.desktop.window import ControlWindow
from cantante.desktop.midi_panel import MidiPanel
from cantante.face.renderer import FaceState
from cantante.midi.messages import MidiMessage

class Backend:
    sd = SimpleNamespace(query_devices=lambda: [], query_hostapis=lambda: [])
    def list_devices(self): return ()
    def level_input(self, device, mode):
        return SimpleNamespace(start=lambda: None, stop=lambda: None,
            level=lambda: .9 if device.startswith('conversation') else 0., error=None)

class Midi:
    input_ports = ()
    error = ''
    port = None
    is_open = False
    def poll(self): return []
    def refresh(self, selector): self.port = None; self.is_open = False
    def select_port(self, selector): self.port = selector; self.is_open = bool(selector)
    def close(self): self.is_open = False

def fingerprints():
    paths = [p for folder in ('app', 'config', 'characters', 'assets') for p in (ROOT / folder).rglob('*') if p.is_file()]
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}

def main():
    started = time.monotonic()
    before = fingerprints()
    app = QApplication.instance() or QApplication([])
    report = {'scope': 'Qt offscreen, temporary assets, simulated device signals; no API or physical audio/MIDI', 'checks': {}}
    checks = report['checks']
    output = ROOT / 'docs/usability'
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ui-audit-', dir=ROOT / 'runtime') as temp:
        root = Path(temp)
        for folder in ('assets/library', 'characters/cantante', 'config', 'app/cantante/desktop'):
            (root / folder).mkdir(parents=True, exist_ok=True)
        character = dict(id='cantante', name='Prueba', base_asset=None, background_asset=None,
                         eyes={}, mouths={}, states={}, show_levels=[])
        (root / 'characters/cantante/character.json').write_text(json.dumps(character))
        (root / 'assets/library/library.json').write_text('{"assets": []}')
        for name in ('control.ui', 'show.ui'):
            shutil.copy2(ROOT / 'app/cantante/desktop' / name, root / 'app/cantante/desktop' / name)
        project = Project(root)
        window = ControlWindow(project, runtime=Runtime(project, Backend()), enable_midi=False)
        window.timer.stop()
        window.show(); app.processEvents()
        ui = window.ui
        paths = []
        for index in range(8):
            image = QImage(320, 180, QImage.Format.Format_ARGB32)
            image.fill(QColor('red') if index == 0 else QColor('blue') if index == 1 else QColor(index * 25, 100, 80))
            path = root / f'boca-{index}.png'; image.save(str(path)); paths.append(str(path))
        ui.categoryCombo.setCurrentIndex(ui.categoryCombo.findData('mouths'))
        with patch('cantante.desktop.assets_panel.QFileDialog.getOpenFileNames', return_value=(paths, '')):
            QTest.mouseClick(ui.importButton, Qt.MouseButton.LeftButton)
        checks['library'] = {'imported': ui.assetList.count(), 'mouth_slots': ui.slotCombo.count(),
                             'viewport_height': ui.assetList.viewport().height(), 'row_height': ui.assetList.sizeHintForRow(0)}
        assert ui.assetList.count() == 8
        ids = {r['label']: r['id'] for r in project.records.values()}
        project.assign('mouths', 'open', ids['boca-0'])
        project.assign('mouths', 'closed', ids['boca-1'])
        project.show.assign('mouths', 'closed', ids['boca-1'])
        ui.mouthPreviewCombo.setCurrentIndex(ui.mouthPreviewCombo.findData('open'))
        with patch('cantante.desktop.assets_panel.QInputDialog.getText', return_value=('Auditado', True)):
            QTest.mouseClick(ui.saveStateButton, Qt.MouseButton.LeftButton)
        saved = Project(root).character['states']['Auditado']
        checks['state_saved'] = {'survives_reload': saved['mouth_asset'] == ids['boca-0'],
                                 'selected_after_save': ui.stateCombo.currentData()}
        assert checks['state_saved']['survives_reload']
        ui.stateCombo.setCurrentIndex(ui.stateCombo.findData('Auditado'))
        QTest.mouseClick(ui.activateStateButton, Qt.MouseButton.LeftButton)
        face = FaceState('center', 'closed')
        window.render_frames(face, False)
        checks['state_activation'] = {'conversation_pixel': window.stage.frame.pixelColor(0, 0).name()}
        assert checks['state_activation']['conversation_pixel'] == '#ff0000'
        window.runtime.mode = 'show'
        window.render_frames(face, False)
        checks['state_activation'].update(show_pixel=window.stage.frame.pixelColor(0, 0).name(),
            visible_state_label=ui.stateLabel.text(), exists_in_show='Auditado' in project.show.character['states'])
        assert checks['state_activation']['show_pixel'] == '#0000ff'
        window.runtime.mode = 'conversation'
        ui.mouthPreviewCombo.setCurrentIndex(ui.mouthPreviewCombo.findData('closed'))
        window.render_frames(face, False)
        checks['manual_override'] = {'pixel': window.stage.frame.pixelColor(0, 0).name(), 'label': ui.stateLabel.text()}
        window.release_layers(); window.render_frames(face, True)
        checks['busy_override'] = {'pixel': window.stage.frame.pixelColor(0, 0).name()}
        checks['restart'] = {'state_exists': 'Auditado' in Project(root).character['states'],
                             'initial_active_state': Project(root).character.get('default_state')}
        with patch('cantante.desktop.midi_panel.MidiService', return_value=Midi()):
            window.midi = MidiPanel(window)
        actions = [ui.midiActionCombo.itemData(i) for i in range(ui.midiActionCombo.count())]
        checks['midi_state_actions'] = [a for a in actions if a.startswith('state:')]
        window.midi.dispatch('mouth_open_full', True)
        checks['midi_dispatch'] = {'pressed': ui.mouthPreviewCombo.currentData()}
        window.midi.dispatch('mouth_open_full', False)
        checks['midi_dispatch']['released'] = ui.mouthPreviewCombo.currentData()
        assert checks['midi_dispatch'] == {'pressed': 'open', 'released': None}
        window.midi.service.select_port('audit-port')
        window.refresh_devices()
        checks['refresh_disconnects_midi'] = not window.midi.service.is_open
        window.release_all()
        window.runtime.device_id = lambda key: key
        window.runtime.set_mode('show')
        checks['mic_test_in_show'] = {'before': window.runtime.tick()[0].mouth}
        ui.testMicButton.setChecked(True); window.test_mic()
        checks['mic_test_in_show'].update(after=window.runtime.tick()[0].mouth,
                                         mode=window.runtime.mode, mic_source=window.runtime.monitoring_mic)
        assert checks['mic_test_in_show'] == {'before': 'closed', 'after': 'open', 'mode': 'show', 'mic_source': True}
        window.runtime.stop_level(); window.runtime.mode = 'conversation'
        ui.midiGroup.setEnabled(True)
        ui.tabs.setCurrentIndex(0); window.render_frames(face, False); app.processEvents()
        window.widget.grab().save(str(output / 'library-eight.png'))
        window.widget.resize(1024, 700); app.processEvents()
        checks['small_window'] = {'requested': [1024, 700], 'actual': [window.widget.width(), window.widget.height()]}
        window.widget.grab().save(str(output / 'small-window.png'))
        window.close(); window.widget.close(); app.processEvents()
    checks['working_data_unchanged'] = before == fingerprints()
    assert checks['working_data_unchanged']
    report['seconds'] = round(time.monotonic() - started, 3)
    (output / 'functional-probes.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True, indent=2))

if __name__ == '__main__': main()
