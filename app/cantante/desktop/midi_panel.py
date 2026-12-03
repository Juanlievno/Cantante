"""MIDI adapter keeps the existing PortMidi engine, isolated from the Qt UI."""
from PySide6.QtWidgets import QMessageBox, QLabel, QVBoxLayout
from cantante.midi.service import MidiService
from cantante.midi.mappings import MappingStore, MidiMapping

_SAVED_SELECTION = object()

ACTIONS = {
    'set_mode_conversation': 'Modo conversación', 'set_mode_show': 'Modo SHOW',
    'conversation_push_to_talk': 'Mantener para hablar', 'eyes_center': 'Ojos al centro', 'eyes_closed': 'Cerrar ojos',
    'eyes_left': 'Mirar izquierda', 'eyes_right': 'Mirar derecha', 'mouth_closed': 'Cerrar boca',
    'mouth_open_1': 'Boca media', 'mouth_open_full': 'Boca abierta',
}

BEHAVIORS = {
    'momentary': ('Mientras se mantiene', 'Note On / Off o CC distinto de cero / cero. Program Change necesita un segundo mensaje para soltar.'),
    'fixed': ('Activar y dejar aplicado', 'Aplica cada mensaje recibido. Se mantiene hasta otra acción o Soltar controles temporales; no guarda el perfil.'),
    'one-shot': ('Una vez por pulsación', 'Dispara la acción al recibir PC o el valor CC aprendido; para notas, una vez hasta Note Off. No implica soltar automáticamente.'),
    'toggle': ('Alternar · activar / soltar', 'Una pulsación activa; la siguiente suelta. Con notas, Note Off prepara la siguiente pulsación.'),
    'paired': ('Dos mensajes · activar / soltar', 'Aprende primero el mensaje que activa y después el que suelta: dos PC, dos CC o Note On / Off.'),
}


class MidiPanel:
    def __init__(self, window):
        self.window, self.ui = window, window.ui
        self.path = window.project.root / 'config/midi-map.json'
        self.reload_store()
        self.service = MidiService(selected_port='__none__')
        self._held_mouths = {}
        self._held_eyes = {}
        self._sources = {}
        self._received = False
        self._state_returns = {}
        self._note_learner = None
        self._learned_notes = set()
        self._pending_activation = None
        self.refresh_actions()
        self.ui.midiBehaviorCombo.clear()
        for mode, (label, _) in BEHAVIORS.items():
            self.ui.midiBehaviorCombo.addItem(label, mode)
        self.behavior_help = QLabel()
        self.behavior_help.setWordWrap(True)
        window.widget.findChild(QVBoxLayout, 'midiLayout').insertWidget(3, self.behavior_help)
        self.ui.midiBehaviorCombo.currentIndexChanged.connect(self.describe_behavior)
        self.ui.midiActionCombo.currentIndexChanged.connect(self.describe)
        window.connect('removeMidiButton', self.remove)
        window.connect('learnMidiButton', self.learn)
        self.populate()
        self.describe()

    def refresh_actions(self):
        combo = self.ui.midiActionCombo
        selected = combo.currentData()
        combo.blockSignals(True); combo.clear()
        for action, label in ACTIONS.items():
            combo.addItem(label, action)
        for name, state in self.window.project.character.get('states', {}).items():
            combo.addItem('Estado global · ' + state.get('label', name), 'state:' + name)
        for record in sorted(self.window.project.records.values(), key=lambda r: r['label'].casefold()):
            if record['category'] == 'mouths':
                combo.addItem('Boca · ' + record['label'], 'mouth_asset:' + record['id'])
        combo.setCurrentIndex(max(0, combo.findData(selected)))
        combo.blockSignals(False)
        self.describe()

    def populate(self, selected_port=_SAVED_SELECTION):
        self.ui.midiCombo.clear()
        self.ui.midiCombo.addItem('Desactivado', None)
        saved = self.window.project.settings.get('midi_input') if selected_port is _SAVED_SELECTION else selected_port
        for port in self.service.input_ports:
            self.ui.midiCombo.addItem(port.label, port.selector)
        index = self.ui.midiCombo.findData(saved)
        self.ui.midiCombo.setCurrentIndex(max(0, index))
        if saved and index < 0:
            self.window.log('La entrada MIDI guardada no está disponible. Selecciona una entrada al conectarla.')

    def apply(self):
        self.release_controls()
        old_port = self.service.port
        if old_port is None:
            previous_ports = {item.message.port for item in self.store.mappings}
            if len(previous_ports) == 1:
                old_port = next(iter(previous_ports))
        selector = self.ui.midiCombo.currentData()
        self.service.select_port(selector)
        if self.service.error:
            raise ValueError(self.service.error)
        if old_port and self.service.port and old_port != self.service.port:
            self.store.retarget_port(old_port, self.service.port)
            self.store.save(self.path)
        self.window.project.settings['midi_input'] = selector
        self.describe()

    def reload_store(self):
        self.store = MappingStore.load(self.path)

    def release_controls(self):
        self.window.runtime.release()
        self.window.release_all()
        self._sources.clear()
        self.store.reset_triggers()
        self.end_learn()
        self._received=False
        if hasattr(self.window,'lab'):
            self.window.lab.held.clear()
            self.window.lab.midi_status.setText('MIDI · esperando apertura y señal de la entrada elegida')

    def learn(self):
        self._pending_activation = None
        if self.ui.learnMidiButton.isChecked() and not self.service.is_open:
            self.ui.learnMidiButton.setChecked(False)
            raise ValueError('Selecciona una entrada MIDI y pulsa Aplicar antes de aprender.')
        if self.ui.learnMidiButton.isChecked():
            self._note_learner = None
            self.window.log('Envía el mensaje que activa la acción. En Dos mensajes, después envía el que la suelta. Pulsa Aprender control otra vez para cancelar.')
        else:
            self.describe()
        self.ui.midiActionCombo.setEnabled(not self.ui.learnMidiButton.isChecked())
        self.ui.midiBehaviorCombo.setEnabled(not self.ui.learnMidiButton.isChecked())

    def end_learn(self):
        self.ui.learnMidiButton.setChecked(False)
        self._pending_activation = None
        self.ui.midiActionCombo.setEnabled(True)
        self.ui.midiBehaviorCombo.setEnabled(True)

    def learn_message(self, message):
        behavior = self.ui.midiBehaviorCombo.currentData()
        action = self.ui.midiActionCombo.currentData()
        if self._pending_activation is None:
            if behavior == 'momentary' and message.type != 'program' and not message.value:
                return
            if behavior == 'momentary' and message.type == 'program':
                behavior = 'paired'
                self.ui.midiBehaviorCombo.setCurrentIndex(self.ui.midiBehaviorCombo.findData(behavior))
            if behavior == 'paired':
                self._pending_activation = message
                self.window.log('Activación recibida. Ahora envía el mensaje para soltar la acción (puede ser otro PC, CC o Note Off).')
                self.ui.midiMappingLabel.setText('Activar: ' + self.message_label(message) + ' · esperando mensaje para soltar')
                return
        try:
            mapping = MidiMapping(action, behavior, self._pending_activation or message,
                                  message if self._pending_activation else None,
                                  match_value=behavior != 'momentary')
        except ValueError:
            self.window.log('Activar y soltar deben ser mensajes distintos. Envía el de soltar o cancela Aprender control.')
            return
        if not self.store.assign(mapping):
            if QMessageBox.question(self.window.widget, 'Control ya asignado', '¿Reemplazar su asignación anterior?') != QMessageBox.StandardButton.Yes:
                self.end_learn()
                self.describe()
                return
            self.store.assign(mapping, replace=True)
        self.store.save(self.path)
        self.end_learn()
        self.describe()
        self.window.log('Control MIDI guardado.')

    def remove(self):
        self.store.delete(self.ui.midiActionCombo.currentData())
        self.store.save(self.path)
        self.describe()

    def describe(self, *_):
        mapping = self.store.mapping_for(self.ui.midiActionCombo.currentData())
        if mapping:
            text = self.message_label(mapping.message)
            if mapping.release_message:
                text = 'Activar: ' + text + '\nSoltar: ' + self.message_label(mapping.release_message)
            text += ' · ' + BEHAVIORS[mapping.behavior][0]
            self.ui.midiBehaviorCombo.setCurrentIndex(self.ui.midiBehaviorCombo.findData(mapping.behavior))
        else:
            text = 'Sin asignar'
        self.ui.midiMappingLabel.setText(text)
        if hasattr(self, 'behavior_help'):
            self.describe_behavior()

    @staticmethod
    def message_label(message):
        kind = {'program': 'PC', 'cc': 'CC', 'note': 'Note On' if message.value else 'Note Off'}.get(message.type, message.type)
        value = f' · valor {message.value}' if message.type != 'program' else ''
        return f'{message.port} · {kind} {message.number}{value} · canal {message.channel + 1}'

    def describe_behavior(self, *_):
        behavior = self.ui.midiBehaviorCombo.currentData()
        if behavior in BEHAVIORS:
            self.behavior_help.setText(BEHAVIORS[behavior][1] + ' Para guardar, pulsa Aprender control.')

    def poll(self):
        try:
            messages = self.service.poll()
        except Exception:
            self.release_controls()
            self.service.select_port(None)
            raise
        if hasattr(self.window,'lab'):
            if not self.service.is_open:
                self.window.lab.midi_status.setText('MIDI desconectado · aplica una entrada para probar')
            elif not messages and not getattr(self,'_received',False):
                self.window.lab.midi_status.setText('MIDI abierto · esperando señal')
        for message in messages:
            self._received = True
            if hasattr(self.window,'lab'):
                self.window.lab.midi_status.setText(f'MIDI recibido · canal {message.channel+1} · {message.type} {message.number} · valor {message.value}')
            key = (message.port, message.channel, message.number)
            if message.type == 'note' and key in self._learned_notes:
                if not message.value:
                    self._learned_notes.discard(key)
                continue
            if self._note_learner is not None:
                if message.type == 'note' and message.value:
                    callback = self._note_learner
                    self._note_learner = None
                    self._learned_notes.add(key)
                    callback(message)
                    continue
                if message.type != 'note' or message.value:
                    continue
            if self.ui.learnMidiButton.isChecked():
                self.learn_message(message)
                continue
            channel = self.window.project.settings.get('midi_channel')
            if channel is not None and message.channel != channel:
                continue
            if self.window.runtime.mode == 'face':
                continue
            if self.dispatch_range_note(message):
                continue
            # Every learned binding owns its MIDI channel, including when there
            # is no additional global channel filter.
            for action,pressed in self.store.dispatch(message):
                mapping = self.store.mapping_for(action)
                self.dispatch(action, pressed, source=('midi', action),
                              retrigger=mapping.behavior in ('fixed', 'one-shot'))

    def begin_note_learn(self, callback):
        """Use the existing input poller; never open a competing MIDI port."""
        self.end_learn()
        self._note_learner = callback

    def cancel_note_learn(self, callback):
        if self._note_learner == callback:
            self._note_learner = None

    def dispatch_range_note(self, message):
        """Active-state notes temporarily override amplitude on the selected port."""
        if self.window.runtime.mode == 'face':
            return False
        if message.type != 'note':
            return False
        key = ('range', message.port, message.channel, message.number)
        if not message.value and key in self._held_mouths:
            self._held_mouths.pop(key)
            self.window.set_midi_layer('mouth', next(reversed(self._held_mouths.values()), None))
            return True
        state = self.window.project.character.get('states', {}).get(self.window.active_state, {})
        if state.get('mouth_mode') != 'audio':
            return False
        for row in state.get('mouth_levels', []):
            if row.get('midi_note') != message.number or row.get('midi_channel', 0) != message.channel:
                continue
            if message.value and row.get('asset') in self.window.project.records:
                self._held_mouths.pop(key, None)
                self._held_mouths[key] = 'asset:' + row['asset']
                self.window.set_midi_layer('mouth', self._held_mouths[key])
            return True  # Do not dispatch a conflicting global assignment.
        return False

    def dispatch(self, action, pressed, *, source=None, retrigger=False):
        if self.window.runtime.mode == 'face':
            return
        source = source or ('legacy',action)
        owners=self._sources.setdefault(action,set())
        if pressed:
            if source in owners and not retrigger:
                return
            first=not owners
            owners.add(source)
            if not first and not retrigger:
                return
        else:
            owners.discard(source)
            if owners:
                return
            self._sources.pop(action,None)
        ui = self.ui
        if action == 'conversation_push_to_talk':
            self.window.runtime.press() if pressed else self.window.runtime.release()
        elif action.startswith('set_mode_') and pressed:
            mode = action.removeprefix('set_mode_')
            if mode == 'face':
                mode = 'conversation'  # Compatibility with earlier saved maps.
            ui.modeCombo.setCurrentIndex(max(0, ui.modeCombo.findData(mode)))
        elif action.startswith('eyes_'):
            if pressed:
                self._held_eyes.pop(action,None)
                self._held_eyes[action]=action.removeprefix('eyes_')
            else:
                self._held_eyes.pop(action,None)
            self.window.set_midi_layer('eyes', next(reversed(self._held_eyes.values()),None))
        elif action.startswith('mouth_'):
            name = ('asset:' + action.removeprefix('mouth_asset:') if action.startswith('mouth_asset:') else
                    {'mouth_closed': 'closed', 'mouth_open_1': 'base', 'mouth_open_full': 'open'}.get(action))
            if pressed:
                self._held_mouths.pop(action, None)
                self._held_mouths[action] = name
            else:
                self._held_mouths.pop(action, None)
            self.window.set_midi_layer('mouth', next(reversed(self._held_mouths.values()), None))
        elif action.startswith('state:'):
            name = action[6:]
            if name not in self.window.project.character['states']:
                return
            if pressed:
                if action not in self._state_returns:
                    self._state_returns[action] = self.window.active_state
                self.window.activate_visual_state(name, persist=False)
            elif action in self._state_returns:
                previous = self._state_returns.pop(action)
                # Releasing an older note must not replace a newer selected state.
                for held, target in tuple(self._state_returns.items()):
                    if target == name:
                        self._state_returns[held] = previous
                if self.window.active_state == name:
                    self.window.activate_visual_state(previous, persist=False)

    def close(self):
        self.service.close()
