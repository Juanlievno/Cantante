"""Qt Designer form binding; engines remain outside the window."""
from types import SimpleNamespace

from PySide6.QtCore import QFile, QIODevice, QObject, QEvent, QTimer, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QApplication, QWidget

from .assets_panel import AssetsPanel
from .midi_panel import MidiPanel
from .show_panel import ShowPanel
from .conversation_panel import ConversationPanel
from .daily_panel import DailyPanel
from .runtime import Runtime, DEFAULT_PROMPT
from .stage import Stage, compose, live_character
from cantante.face.animator import FaceAnimator
from cantante.face.animator import RuntimeState

from .presentation import STYLE



class ControlWindow(QObject):
    def __init__(self, project, *, runtime=None, enable_midi=True):
        super().__init__()
        self.project = project
        # Offscreen platforms do not enumerate system fonts by themselves.
        # Windows uses Segoe UI; Linux falls back to a common system font.
        import os
        from pathlib import Path
        font_candidates = [Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/segoeui.ttf']
        font_candidates += [
            Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
            Path('/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf'),
            Path('/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf'),
        ]
        if not QFontDatabase.families():
            for candidate in font_candidates:
                if candidate.exists():
                    QFontDatabase.addApplicationFont(str(candidate))
                    break
        self.runtime = runtime or Runtime(project)
        source = QFile(str(project.root / 'app/cantante/desktop/control.ui'))
        if not source.open(QIODevice.OpenModeFlag.ReadOnly):
            raise ValueError('No se pudo abrir control.ui')
        loader = QUiLoader()
        self.widget = loader.load(source)
        source.close()
        if self.widget is None:
            raise ValueError(loader.errorString())
        show_source = QFile(str(project.root / 'app/cantante/desktop/show.ui'))
        if not show_source.open(QIODevice.OpenModeFlag.ReadOnly):
            raise ValueError('No se pudo abrir show.ui')
        self.show_widget = loader.load(show_source)
        show_source.close()
        if self.show_widget is None:
            raise ValueError(loader.errorString())
        from PySide6.QtWidgets import QTabWidget
        self.widget.findChild(QTabWidget, 'tabs').insertTab(1, self.show_widget, 'SHOW')
        self.ui = SimpleNamespace(**{w.objectName(): w for w in self.widget.findChildren(QWidget) if w.objectName()})
        self.widget.setStyleSheet(STYLE)
        self.widget.setFont(QFont('Segoe UI', 10))
        self.widget.installEventFilter(self)
        self.ui.logEdit.document().setMaximumBlockCount(500)
        self.preview = Stage(preview=True)
        self.ui.previewHost.layout().addWidget(self.preview)
        self.stage = Stage()
        self.stage.setWindowTitle('Cantante 0.4.8 · Escenario')
        self.active_state = project.character.get('default_state')
        self.visual_animator = FaceAnimator()
        self._closed = False
        self._last_error = None
        self._last_text = ('', '')
        self._last_frame = None
        self._midi_layers = set()
        self._setting_midi = False
        self.midi = None
        self.populate_controls()
        self.daily = DailyPanel(self)
        self.conversation_panel = ConversationPanel(self)
        self.assets = AssetsPanel(self)
        self.show_panel = ShowPanel(self)
        self.ui.tabs.currentChanged.connect(self.refresh_editors)
        self.connect('stageButton', lambda:self.lab.open_stage())
        self.connect('fullScreenButton', lambda:self.lab.open_stage(True))
        self.connect('releaseButton', self.release_all)
        self.connect('refreshDevicesButton', self.refresh_devices)
        self.connect('applyAudioButton', self.apply_audio)
        self.connect('testMicButton', self.test_mic)
        self.connect('testOutputButton', self.runtime.test_output)
        self.connect('saveVoiceButton', self.save_voice)
        self.connect('stopTalkButton', self.interrupt)
        self.connect('sendButton', self.send)
        self.ui.messageEdit.returnPressed.connect(lambda: self.run(self.send))
        self.ui.talkButton.pressed.connect(self.daily.press)
        self.ui.talkButton.released.connect(self.daily.release)
        self.stage.talkPressed.connect(lambda: self.run(self.press_talk))
        self.stage.talkReleased.connect(lambda: self.run(self.runtime.release))
        self.ui.modeCombo.currentIndexChanged.connect(lambda: self.run(self.change_mode))
        self.ui.liveStateCombo.currentIndexChanged.connect(
            lambda: self.run(lambda: self.activate_visual_state(self.ui.liveStateCombo.currentData())))
        self.ui.eyePreviewCombo.currentIndexChanged.connect(lambda: self.change_overrides('eyes'))
        self.ui.mouthPreviewCombo.currentIndexChanged.connect(lambda: self.change_overrides('mouth'))
        if enable_midi:
            self.run(self.init_midi)
        else:
            self.ui.midiGroup.setEnabled(False)
        from .lab_panel import LabPanel
        self.lab = LabPanel(self)
        from .presentation import Presentation
        self.presentation = Presentation(self)
        self.run(self.refresh_devices)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)
        self.log(f'Personaje: {project.character["name"]} · {len(project.records)} assets · {project.canvas[0]} × {project.canvas[1]} px')
        self.log('Cantante 0.4.8 · Pulsa Conectar voz para conversar. Audio / MIDI y editores están en Configuración.')
        self.tick()

    def populate_controls(self):
        for label, mode in [('Biblioteca · inactivo', 'face'), ('Conversación', 'conversation'), ('SHOW · audio y/o MIDI', 'show')]:
            self.ui.modeCombo.addItem(label, mode)
        self.runtime.mode = 'face'
        for combo, items in [(self.ui.eyePreviewCombo, [('Centro', 'center'), ('Izquierda', 'left'), ('Derecha', 'right'), ('Cerrados', 'closed')]),
                             (self.ui.mouthPreviewCombo, [('Cerrada', 'closed'), ('Media', 'base'), ('Abierta', 'open')])]:
            combo.addItem('Automático', None)
            for label, value in items:
                combo.addItem(label, value)
        settings = self.project.settings
        for combo, key in [(self.ui.micChannelCombo, 'conversation_channel_mode'), (self.ui.showChannelCombo, 'show_channel_mode')]:
            for label, value in [('Mezcla', 'mix'), ('Mono / primer canal', 'mono'), ('Izquierdo', 'left'), ('Derecho', 'right')]:
                combo.addItem(label, value)
            combo.setCurrentIndex(max(0, combo.findData(settings.get(key, 'mix'))))
        self.ui.gainSpin.setValue(settings.get('show_sensitivity', 1.0))
        self.ui.modelEdit.setText(settings.get('groq_model', 'openai/gpt-oss-20b'))
        self.ui.voiceEdit.setText(settings.get('tts_voice', 'es-CO-SalomeNeural'))
        self.ui.rateSpin.setValue(settings.get('tts_rate', -5))
        self.ui.promptEdit.setPlainText(settings.get('system_prompt', DEFAULT_PROMPT))

    def refresh_visual_controls(self):
        from .project import slots_for, LABELS
        state = self.project.character.get('states', {}).get(self.active_state, {})
        character = dict(self.project.character)
        character.update({key: state[key] for key in ('eyes', 'mouths') if key in state})
        for combo, category in ((self.ui.eyePreviewCombo, 'eyes'), (self.ui.mouthPreviewCombo, 'mouths')):
            selected = combo.currentData()
            combo.blockSignals(True)
            combo.clear(); combo.addItem('Automático · seguir estado', None)
            for slot in slots_for(character, category):
                combo.addItem(LABELS.get(slot, slot), slot)
            if category == 'mouths':
                for record in sorted(self.project.records.values(), key=lambda r: r['label'].casefold()):
                    if record['category'] == 'mouths':
                        combo.addItem('Imagen · ' + record['label'], 'asset:' + record['id'])
            combo.setCurrentIndex(max(0, combo.findData(selected)))
            combo.blockSignals(False)
        self.change_overrides()

    def init_midi(self):
        self.midi = MidiPanel(self)

    def connect(self, name, callback):
        getattr(self.ui, name).clicked.connect(lambda checked=False: self.run(callback))

    def run(self, callback):
        try:
            return callback()
        except Exception as error:
            self.log(f'ERROR · {error}')
            self.ui.runtimeLabel.setText('Revisa el diagnóstico')

    def log(self, message):
        # Groq errors are already sanitized; protect local logs at the final boundary too.
        import os
        secret = os.environ.get('GROQ_API_KEY')
        if secret:
            message = message.replace(secret, '[CLAVE OCULTA]')
        from cantante.conversation.credentials import load_key
        try:
            key = load_key(self.project.root)
        except ValueError:
            key = ''
        for secret in (key, self.ui.geminiKeyEdit.text()):
            if secret:
                message = message.replace(secret, '[CLAVE OCULTA]')
        self.ui.logEdit.appendPlainText(message)

    def refresh_devices(self, *, preserve_choices=True):
        from cantante.audio.channels import channel_options
        devices = self.runtime.devices()
        for combo, key, input_device in [(self.ui.micCombo, 'conversation_input_device', True),
                                         (self.ui.showCombo, 'show_input_device', True),
                                         (self.ui.outputCombo, 'voice_output_device', False)]:
            if preserve_choices and combo.count():
                saved, saved_label = combo.currentData(), combo.currentText()
                if saved == '__missing__':
                    missing = combo.currentData(Qt.ItemDataRole.UserRole + 1)
                    saved, saved_label = missing['id'], missing['label']
            else:
                saved = self.project.settings.get(key, '__none__')
                saved_label = self.project.settings.get(key+'_label')
            combo.blockSignals(True)
            combo.clear()
            combo.addItem('Sin entrada · solo MIDI' if key == 'show_input_device' else 'Sin seleccionar', '__none__')
            for device, device_label in devices:
                if device.is_input if input_device else device.is_output:
                    combo.addItem(device_label, device.id)
            if saved_label and saved not in ('default', '__none__'):
                matches = [i for i in range(1, combo.count()) if combo.itemText(i) == saved_label]
                index = matches[0] if len(matches) == 1 else -1
            else:
                index = combo.findData(saved)
            if saved == 'default':
                try:
                    device=self.runtime.audio_backend().device('default',input=input_device,output=not input_device)
                    index=combo.findData(device.id)
                except Exception:
                    index=-1
            if index < 0:
                self.log(f'Dispositivo no disponible o ambiguo: {saved_label or saved}. Elige uno conectado.')
                combo.addItem(f'No disponible · {saved_label or saved}', '__missing__')
                index = combo.count() - 1
                combo.setItemData(index, {'id': saved, 'label': saved_label}, Qt.ItemDataRole.UserRole + 1)
                combo.model().item(index).setEnabled(False)
            combo.setCurrentIndex(index)
            combo.setToolTip(combo.currentText())
            combo.blockSignals(False)
        for route, channel, key in ((self.ui.micCombo,self.ui.micChannelCombo,'conversation_channel_mode'),
                                    (self.ui.showCombo,self.ui.showChannelCombo,'show_channel_mode')):
            if hasattr(route,'_channel_handler'):
                route.currentIndexChanged.disconnect(route._channel_handler)
            def update(*_, route=route, channel=channel, key=key):
                device=next((d for d,label in devices if d.id==route.currentData()),None)
                saved=channel.currentData() or self.project.settings.get(key,'mix')
                saved={'mono':'channels:0','left':'channels:0','right':'channels:1'}.get(saved,saved)
                channel.clear()
                for label,value in channel_options(device.max_input_channels if device else 0):
                    channel.addItem(label,value)
                index=channel.findData(saved)
                channel.setCurrentIndex(index if index >= 0 else (0 if saved=='mix' else -1))
            if not preserve_choices:
                channel.setCurrentIndex(channel.findData(self.project.settings.get(key,'mix')))
            update()
            route.currentIndexChanged.connect(update)
            route._channel_handler=update
        if self.midi:
            selected = self.ui.midiCombo.currentData() if preserve_choices else self.project.settings.get('midi_input')
            service = self.midi.service
            active = getattr(service, 'selector', None) if service.is_open else None
            service.refresh(active or '__none__')
            self.midi._received = False
            self.midi.populate(selected)
            if active and not service.is_open:
                self.midi.release_controls()
                self.log(service.error or 'La entrada MIDI activa ya no está disponible.')
        if hasattr(self,'lab'):
            self.lab.refresh_screens()


    def apply_audio(self):
        if self.runtime.conversation and getattr(self.runtime.conversation, 'has_failed_turn', False):
            raise ValueError('Hay una intervención conservada. Reintenta o descarta antes de cambiar dispositivos.')
        if self.runtime.conversation and self.runtime.conversation.state != RuntimeState.IDLE:
            raise ValueError('Interrumpe la conversación antes de cambiar dispositivos.')
        routes = [(self.ui.micCombo, 'conversation_input_device'), (self.ui.showCombo, 'show_input_device'), (self.ui.outputCombo, 'voice_output_device')]
        if any(combo.currentData() in (None, '__missing__') for combo, key in routes):
            raise ValueError('Selecciona dispositivos disponibles antes de aplicar.')
        for route,channel in ((self.ui.micCombo,self.ui.micChannelCombo),(self.ui.showCombo,self.ui.showChannelCombo)):
            if route.currentData() != '__none__' and channel.currentData() is None:
                raise ValueError('Elige un canal disponible para la entrada seleccionada.')
        if self.midi:
            self.midi.release_controls()
        self.runtime.stop_level()
        self.runtime.reset_conversation()
        for combo, key in routes:
            self.project.settings[key] = combo.currentData()
            self.project.settings[key + '_label'] = combo.currentText()
        self.project.settings['conversation_channel_mode'] = self.ui.micChannelCombo.currentData() or 'mix'
        self.project.settings['show_channel_mode'] = self.ui.showChannelCombo.currentData() or 'mix'
        self.project.settings['show_sensitivity'] = self.ui.gainSpin.value()
        if self.midi:
            self.midi.apply()
        self.project.save_settings()
        self.ui.testMicButton.setChecked(False)
        self.log('Audio / MIDI guardados. Usa Probar micrófono y Probar salida para verificar las rutas.')

    def test_mic(self):
        if self.ui.testMicButton.isChecked():
            if self.runtime.conversation and self.runtime.conversation.state != RuntimeState.IDLE:
                self.ui.testMicButton.setChecked(False)
                raise ValueError('Interrumpe la conversación antes de probar el micrófono.')
            try:
                self.runtime.start_level(microphone=True)
            except Exception:
                self.ui.testMicButton.setChecked(False)
                raise
        else:
            self.runtime.stop_level()

    def change_mode(self):
        self.daily.release()
        if hasattr(self,'lab'):
            self.lab.release_keys()
        self.release_all()
        self.runtime.set_mode(self.ui.modeCombo.currentData())
        self.ui.testMicButton.setChecked(False)
        self.daily.poll()
        if self.runtime.mode == 'face':
            self.daily.settings_button.setChecked(True)

    def change_overrides(self, layer=None):
        if layer and not self._setting_midi:
            self._midi_layers.discard(layer)
        eyes, mouth = self.ui.eyePreviewCombo.currentData(), self.ui.mouthPreviewCombo.currentData()
        if eyes:
            self.runtime.animator.set_eyes_override(eyes)
        else:
            self.runtime.animator.clear_eyes_override()
        if mouth:
            self.runtime.animator.set_mouth_override(mouth)
        else:
            self.runtime.animator.clear_mouth_override()

    def set_midi_layer(self, layer, name):
        self._setting_midi = True
        try:
            combo = self.ui.eyePreviewCombo if layer == 'eyes' else self.ui.mouthPreviewCombo
            combo.setCurrentIndex(max(0, combo.findData(name)))
            if name:
                self._midi_layers.add(layer)
            else:
                self._midi_layers.discard(layer)
        finally:
            self._setting_midi = False

    def clear_preview_layers(self):
        for layer, combo in [('eyes', self.ui.eyePreviewCombo), ('mouth', self.ui.mouthPreviewCombo)]:
            if layer not in self._midi_layers:
                combo.setCurrentIndex(0)

    def release_layers(self):
        self._midi_layers.clear()
        if self.midi:
            self.midi._held_mouths.clear()
            self.midi._held_eyes.clear()
        self.ui.eyePreviewCombo.setCurrentIndex(0)
        self.ui.mouthPreviewCombo.setCurrentIndex(0)
        self.runtime.animator.clear_override()

    def release_all(self):
        if self.midi:
            # Release visual triggers without touching a voice recording.
            self.midi.store.reset_triggers(keep_actions=('conversation_push_to_talk',))
            for action in tuple(self.midi._sources):
                if action != 'conversation_push_to_talk':
                    self.midi._sources.pop(action)
        if self.midi and self.midi._state_returns:
            original = next(iter(self.midi._state_returns.values()))
            self.midi._state_returns.clear()
            self.activate_visual_state(original, persist=False)
        self.release_layers()
        self.assets.refresh_states()

    def activate_visual_state(self, name, *, persist=True):
        if name is not None and name not in self.project.character.get('states', {}):
            raise ValueError('Estado global desconocido')
        if persist:
            previous = self.project.character.get('default_state')
            if previous != name:
                self.project.character['default_state'] = name
                try:
                    self.project.save_character()
                except Exception:
                    self.project.character['default_state'] = previous
                    raise
            if self.midi:
                self.midi._state_returns.clear()
        self.active_state = name
        self.release_layers()
        self.refresh_visual_controls()
        if hasattr(self, 'assets'):
            self.assets.refresh_states()

    def save_voice(self):
        self.conversation_panel.save()

    def press_talk(self):
        self.runtime.press()
        self.ui.testMicButton.setChecked(False)

    def send(self):
        text = self.ui.messageEdit.text().strip()
        if text:
            self.runtime.send(text)
            self.clear_preview_layers()
            self.ui.messageEdit.clear()

    def interrupt(self):
        if self.runtime.conversation:
            self.runtime.conversation.interrupt()

    def tick(self):
        if self._closed:
            return
        try:
            self.conversation_panel.poll()
            self.daily.poll()
            if self.midi:
                self.midi.poll()
            face, status, error, level, busy = self.runtime.tick()
            self.ui.runtimeLabel.setText(status)
            self.ui.vuMeter.setValue(round(level * 100))
            show_active = self.runtime.mode == 'show' and self.runtime.level_input is not None and not self.runtime.monitoring_mic
            self.ui.showLevelMeter.setValue(round(level * 100) if show_active else 0)
            route = self.project.settings.get('show_input_device_label', 'Windows predeterminado')
            self.ui.showRouteLabel.setText(('Entrada SHOW activa: ' if show_active else 'Entrada SHOW inactiva: ') + route)
            if error and error != self._last_error:
                self.log('ERROR · ' + error)
            self._last_error = error
            if self.runtime.conversation:
                text = (self.runtime.conversation.last_user, self.runtime.conversation.last_answer)
                if text[0] and text[0] != self._last_text[0]:
                    self.log('Tú: ' + text[0])
                if text[1] and text[1] != self._last_text[1]:
                    self.log('Synthia: ' + text[1])
                self._last_text = text
            self.render_frames(face, busy)
        except Exception as error:
            message = str(error)
            if message != self._last_error:
                self.log('ERROR · ' + message)
            self._last_error = message
            self.ui.runtimeLabel.setText('Revisa el diagnóstico')

    def refresh_editors(self, *_):
        self.assets.refresh()
        self.show_panel.refresh()

    def render_frames(self, face, busy):
        character = live_character(self.project, self.runtime.mode, busy)
        state = self.project.character.get('states', {}).get(self.active_state)
        if state and 'eyes_mode' in state:
            import time
            from cantante.face.renderer import FaceState
            eyes = self.visual_animator.update(int(time.monotonic() * 1000), RuntimeState.IDLE).eyes
            face = FaceState(eyes, face.mouth)
        # Explicit eyes/mouth controls retain priority over saved visual states.
        if state or self.ui.eyePreviewCombo.currentData() or self.ui.mouthPreviewCombo.currentData():
            state = dict(state or {})
            if self.ui.eyePreviewCombo.currentData():
                selected = self.ui.eyePreviewCombo.currentData()
                state['eyes_mode'] = 'fixed'
                state['eyes_asset'] = state.get('eyes', character['eyes']).get(selected)
                state['blink'] = False
            if self.ui.mouthPreviewCombo.currentData():
                selected = self.ui.mouthPreviewCombo.currentData()
                state['mouth_mode'] = 'fixed'
                state['mouth_asset'] = (selected[6:] if selected.startswith('asset:') else
                                        state.get('mouths', character['mouths']).get(selected))
        frame = compose(self.project, face, state, speaking=busy, character=character,
                        audio_level=getattr(self.runtime, 'visual_level', None))
        if self.ui.tabs.currentWidget() is self.show_widget and self.ui.showLegacyGroup.isVisible() and not self.active_state:
            self.ui.previewTitle.setText('VISTA PREVIA SHOW · edición')
            preview = self.show_panel.preview_face(face)
            if character is self.project.show.character and preview == face:
                self.preview.set_frame(frame)
            else:
                self.preview.set_frame(compose(self.project, preview, character=self.project.show.character))
        else:
            self.ui.previewTitle.setText('PERSONAJE · ' + self.project.character['name'])
            self.preview.set_frame(frame)
        self.stage.set_frame(frame)
        manual = [label for combo, label in ((self.ui.eyePreviewCombo, 'ojos'), (self.ui.mouthPreviewCombo, 'boca')) if combo.currentData()]
        self.ui.stateLabel.setText('Estado global: ' + (self.active_state or 'apariencia base del perfil') +
                                  (' · control manual/MIDI: ' + ', '.join(manual) if manual else ''))
        temporary = bool(manual or (self.midi and self.midi._state_returns))
        self.ui.releaseButton.setEnabled(temporary)
        self.ui.releaseButton.setToolTip('Restaura los controles visuales anteriores sin cambiar el perfil.'
                                        if temporary else 'No hay controles visuales temporales activos.')

    def eventFilter(self, watched, event):
        if hasattr(self, 'lab') and self.lab.event(watched, event):
            return True
        if hasattr(self, 'daily') and self.daily.event(watched, event):
            return True
        if watched is self.widget and event.type() == QEvent.Type.Close:
            try:
                self.close()
            except Exception as error:
                event.ignore()
                self.log('No se pudo cerrar todavía: ' + str(error) + ' Vuelve a cerrar en un momento.')
                return True
        return super().eventFilter(watched, event)

    def close(self):
        if self._closed:
            return
        # Keep the timer/window alive if an audio driver rejects timely closure.
        # A later Close can finish joining the same thread and owned server.
        self.runtime.close()
        self._closed = True
        self.daily.close()
        self.widget.removeEventFilter(self)
        self.timer.stop()
        self.conversation_panel.close()
        self.stage.close()
        if self.midi:
            self.midi.close()

    def show(self):
        self.widget.show()
