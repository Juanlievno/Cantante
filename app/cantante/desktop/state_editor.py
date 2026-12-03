"""Edit a global visual state without changing live audio or the active state."""
from copy import deepcopy
import time
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSlider, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QHeaderView)
from cantante.face.renderer import FaceState
from cantante.face.animator import FaceAnimator, RuntimeState
from .stage import Stage, compose


class StateEditor(QDialog):
    def __init__(self, project, state=None, *, name='', parent=None, midi=None):
        super().__init__(parent)
        self.project = project
        self.midi = midi
        self._learning_row = None
        self.seed = deepcopy(state or {})
        self.value = None
        self.animator = FaceAnimator()
        self.setWindowTitle('Estado global · Conversación y SHOW')
        self.resize(840, 700)
        layout = QVBoxLayout(self)
        self.name_edit = QLineEdit(name)
        self.name_edit.setReadOnly(bool(name))
        form = QFormLayout()
        form.addRow('Nombre', self.name_edit)
        self.base = self.asset_combo('bases', self.seed.get('base_asset', project.character.get('base_asset')))
        self.background = self.asset_combo('backgrounds', self.seed.get('background_asset', project.character.get('background_asset')))
        form.addRow('Base', self.base); form.addRow('Fondo', self.background)
        self.eye_mode = QComboBox()
        self.eye_mode.addItem('Automáticos', 'auto'); self.eye_mode.addItem('Imagen fija', 'fixed')
        self.eye_mode.setCurrentIndex(max(0, self.eye_mode.findData(self.seed.get('eyes_mode', 'fixed' if self.seed.get('eyes_asset') else 'auto'))))
        self.eye = self.asset_combo('eyes', self.seed.get('eyes_asset'))
        self.blink = QCheckBox('Permitir parpadeo')
        self.blink.setChecked(self.seed.get('blink', True))
        eye_row = QHBoxLayout(); eye_row.addWidget(self.eye_mode); eye_row.addWidget(self.eye); eye_row.addWidget(self.blink)
        form.addRow('Ojos', eye_row)
        self.mouth_mode = QComboBox()
        self.mouth_mode.addItem('Por volumen + notas MIDI opcionales', 'audio'); self.mouth_mode.addItem('Imagen fija', 'fixed')
        self.mouth_mode.setCurrentIndex(max(0, self.mouth_mode.findData(self.seed.get('mouth_mode', 'audio'))))
        self.mouth = self.asset_combo('mouths', self.seed.get('mouth_asset'))
        mouth_row = QHBoxLayout(); mouth_row.addWidget(self.mouth_mode); mouth_row.addWidget(self.mouth)
        form.addRow('Boca', mouth_row)
        layout.addLayout(form)
        hint = QLabel('Cada fila comienza en el volumen indicado y termina donde empieza la siguiente. '
                      '0% incluye el silencio; 100% es el máximo. Puedes añadir las bocas que necesites. '
                      'Nota MIDI es opcional: mientras la mantienes, muestra esa boca; al soltar, vuelve al volumen. '
                      'Se usa la entrada elegida en Audio / MIDI. La nota de esta tabla tiene prioridad sobre otras asignaciones de esa misma nota y canal.')
        hint.setWordWrap(True); layout.addWidget(hint)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['Desde (%)', 'Hasta (%)', 'Boca', 'Nota MIDI', 'Canal MIDI'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column, width in ((0, 100), (1, 105), (3, 110), (4, 105)):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(column, width)
        self.table.setMinimumHeight(140)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        add = QPushButton('Añadir rango'); remove = QPushButton('Quitar rango')
        self.learn_button = QPushButton('Aprender MIDI de esta fila')
        self.learn_button.setObjectName('learnRangeMidiButton')
        self.learn_button.setCheckable(True)
        self.learn_button.clicked.connect(self.toggle_midi_learn)
        buttons.addWidget(add); buttons.addWidget(remove); buttons.addWidget(self.learn_button); buttons.addStretch()
        layout.addLayout(buttons)
        self.learn_status = QLabel('Selecciona una fila y pulsa Aprender MIDI para capturar su nota y canal.')
        self.learn_status.setWordWrap(True)
        layout.addWidget(self.learn_status)
        self.table.currentCellChanged.connect(lambda *_: self.stop_midi_learn())
        add.clicked.connect(lambda: self.add_range())
        remove.clicked.connect(self.remove_range)
        preview_row = QHBoxLayout()
        self.preview = Stage(preview=True); self.preview.setFixedSize(240, 135)
        self.volume = QSlider(Qt.Orientation.Horizontal); self.volume.setRange(0, 100)
        self.volume_label = QLabel('Probar volumen: 0%')
        volume_box = QVBoxLayout(); volume_box.addWidget(self.volume_label); volume_box.addWidget(self.volume)
        volume_box.addWidget(QLabel('Vista previa · no afecta al escenario'))
        preview_row.addWidget(self.preview); preview_row.addLayout(volume_box)
        layout.addLayout(preview_row)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText('Guardar estado')
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Cancelar')
        layout.addWidget(self.buttons)
        self.buttons.accepted.connect(self.accept); self.buttons.rejected.connect(self.reject)
        levels = self.seed.get('mouth_levels')
        if levels is None:
            palette = self.seed.get('mouths', project.character['mouths'])
            levels = [{'min': threshold, 'asset': palette[slot]} for slot, threshold in
                      [('closed', 0), ('base', .15), ('open', .55)] if palette.get(slot)]
            if levels:
                levels[0]['min'] = 0
        for row in levels:
            self.add_range(row['min'], row['asset'], midi_note=row.get('midi_note'), midi_channel=row.get('midi_channel', 0))
        for widget in (self.base, self.background, self.eye_mode, self.eye, self.mouth_mode, self.mouth):
            widget.currentIndexChanged.connect(self.update_preview)
        self.blink.toggled.connect(self.update_preview)
        self.volume.valueChanged.connect(self.update_preview)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_preview)
        self.timer.start(80)
        self.finished.connect(self.timer.stop)
        self.finished.connect(self.stop_midi_learn)
        self.update_preview()

    def toggle_midi_learn(self):
        if not self.learn_button.isChecked():
            self.stop_midi_learn()
            return
        row = self.table.currentRow()
        if row < 0 or self.mouth_mode.currentData() != 'audio':
            self.stop_midi_learn()
            self.learn_status.setText('Selecciona un rango de boca para aprender su nota.')
            return
        if not self.midi or not self.midi.service.is_open:
            self.stop_midi_learn()
            self.learn_status.setText('Selecciona una entrada en Audio / MIDI y pulsa Aplicar audio / MIDI antes de aprender.')
            return
        self._learning_row = row
        self.midi.begin_note_learn(self.receive_learned_note)
        self.learn_button.setText('Cancelar aprendizaje')
        self.learn_status.setText(f'Fila {row + 1}: pulsa una nota en tu dispositivo o DAW…')

    def stop_midi_learn(self, *_):
        if self.midi:
            self.midi.cancel_note_learn(self.receive_learned_note)
        if self._learning_row is not None:
            self.learn_status.setText('Aprendizaje cancelado. Las asignaciones no han cambiado.')
        self._learning_row = None
        self.learn_button.setChecked(False)
        self.learn_button.setText('Aprender MIDI de esta fila')

    def receive_learned_note(self, message):
        row = self._learning_row
        self.stop_midi_learn()
        if row is None:
            return
        self.table.cellWidget(row, 3).setValue(message.number)
        self.table.cellWidget(row, 4).setValue(message.channel + 1)
        self.learn_status.setText(f'Fila {row + 1}: nota {message.number}, canal {message.channel + 1}. Guarda el estado para conservarla.')

    def asset_combo(self, category, selected=None):
        combo = QComboBox(); combo.addItem('Sin imagen', None)
        for record in sorted(self.project.records.values(), key=lambda r: r['label'].casefold()):
            if record['category'] == category:
                combo.addItem(record['label'], record['id'])
        combo.setCurrentIndex(max(0, combo.findData(selected)))
        return combo

    def add_range(self, minimum=None, asset=None, *, midi_note=None, midi_channel=0):
        row = self.table.rowCount()
        if minimum is None:
            minimum = min(.99, self.table.cellWidget(row - 1, 0).value() / 100 + .1) if row else 0
        self.table.insertRow(row)
        threshold = QDoubleSpinBox(); threshold.setRange(0, 100); threshold.setDecimals(2)
        threshold.setValue(minimum * 100)
        self.table.setCellWidget(row, 0, threshold)
        end = QTableWidgetItem(); end.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.table.setItem(row, 1, end)
        combo = self.asset_combo('mouths', asset)
        self.table.setCellWidget(row, 2, combo)
        note = QSpinBox(); note.setRange(-1, 127); note.setSpecialValueText('Sin nota')
        note.setValue(-1 if midi_note is None else midi_note)
        note.setToolTip('Número MIDI 0–127. Sin nota deja esta boca controlada solo por volumen.')
        channel = QSpinBox(); channel.setRange(1, 16); channel.setValue(midi_channel + 1)
        self.table.setCellWidget(row, 3, note); self.table.setCellWidget(row, 4, channel)
        note.valueChanged.connect(self.update_preview); channel.valueChanged.connect(self.update_preview)
        threshold.valueChanged.connect(self.update_preview); combo.currentIndexChanged.connect(self.update_preview)
        self.table.setCurrentCell(row, 0)
        self.update_preview()

    def remove_range(self):
        self.stop_midi_learn()
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self.update_preview()

    def read_value(self, *, validate=True):
        name = self.name_edit.text().strip()
        levels = [{'min': self.table.cellWidget(i, 0).value() / 100,
                   'asset': self.table.cellWidget(i, 2).currentData()} for i in range(self.table.rowCount())]
        for i, level in enumerate(levels):
            note = self.table.cellWidget(i, 3).value()
            if note >= 0:
                level.update(midi_note=note, midi_channel=self.table.cellWidget(i, 4).value() - 1)
        levels.sort(key=lambda row: row['min'])
        if validate:
            if not name:
                raise ValueError('Escribe un nombre para el estado.')
            if self.eye_mode.currentData() == 'fixed' and not self.eye.currentData():
                raise ValueError('Selecciona una imagen de ojos o usa ojos automáticos.')
            if self.mouth_mode.currentData() == 'fixed' and not self.mouth.currentData():
                raise ValueError('Selecciona una boca fija.')
            if self.mouth_mode.currentData() == 'audio':
                if not levels or levels[0]['min'] != 0 or any(not row['asset'] for row in levels):
                    raise ValueError('Asigna una boca a cada rango y empieza en 0% para incluir el silencio.')
                if len({row['min'] for row in levels}) != len(levels):
                    raise ValueError('Dos rangos no pueden comenzar en el mismo volumen.')
                bindings = [(row['midi_channel'], row['midi_note']) for row in levels if 'midi_note' in row]
                if len(set(bindings)) != len(bindings):
                    raise ValueError('Dos bocas no pueden compartir la misma nota MIDI y canal dentro del estado.')
        state = deepcopy(self.seed)
        state.update(id=name, label=name, base_asset=self.base.currentData(), background_asset=self.background.currentData(),
                     eyes=deepcopy(self.seed.get('eyes', self.project.character['eyes'])),
                     mouths=deepcopy(self.seed.get('mouths', self.project.character['mouths'])),
                     eyes_mode=self.eye_mode.currentData(), eyes_asset=self.eye.currentData(), blink=self.blink.isChecked(),
                     mouth_mode=self.mouth_mode.currentData(), mouth_asset=self.mouth.currentData(), mouth_levels=levels)
        return state

    def update_preview(self, *_):
        if not hasattr(self, 'volume'):
            return
        state = self.read_value(validate=False)
        values = sorted(row['min'] for row in state['mouth_levels'])
        for i in range(self.table.rowCount()):
            start = self.table.cellWidget(i, 0).value() / 100
            end = next((value for value in values if value > start), 1.)
            self.table.item(i, 1).setText(f'{end * 100:g}' + (' (excl.)' if any(v > start for v in values) else ''))
            self.table.cellWidget(i, 4).setEnabled(self.table.cellWidget(i, 3).value() >= 0)
        self.eye.setEnabled(self.eye_mode.currentData() == 'fixed')
        self.mouth.setEnabled(self.mouth_mode.currentData() == 'fixed')
        self.table.setEnabled(self.mouth_mode.currentData() == 'audio')
        if self._learning_row is not None and (self.mouth_mode.currentData() != 'audio' or not self.midi.service.is_open):
            self.stop_midi_learn()
        self.learn_button.setEnabled(self.mouth_mode.currentData() == 'audio' and self.table.currentRow() >= 0)
        self.volume_label.setText(f'Probar volumen: {self.volume.value()}%')
        face = self.animator.update(int(time.monotonic() * 1000), RuntimeState.IDLE)
        self.preview.set_frame(compose(self.project, face, state,
                                       audio_level=self.volume.value() / 100))

    def accept(self):
        try:
            self.value = self.read_value()
        except ValueError as error:
            QMessageBox.warning(self, 'Revisa el estado', str(error))
            return
        super().accept()
