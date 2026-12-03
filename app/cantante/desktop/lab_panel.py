"""Profiles, displays and keyboard bindings around the reused Qt editors."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel, QPushButton,
    QInputDialog, QKeySequenceEdit, QVBoxLayout, QLineEdit, QTextEdit, QPlainTextEdit,
    QAbstractSpinBox, QMessageBox, QWidget)
from .profiles import Profiles
from .project import read_json
from cantante.midi.mappings import MappingStore


class LabPanel:
    def __init__(self, window):
        self.window=window
        self.project=window.project
        self.profiles=Profiles(self.project)
        self.held={}
        self.profile=QComboBox()
        self.profile.setMinimumWidth(170)
        row=QHBoxLayout()
        row.addWidget(QLabel('Perfil'))
        row.addWidget(self.profile,1)
        for label, fn in [('Cargar',self.load),('Guardar',self.save),('Guardar como…',self.save_as)]:
            button=QPushButton(label)
            button.clicked.connect(lambda checked=False,fn=fn:window.run(fn))
            row.addWidget(button)
        self.profile_panel = QWidget()
        self.profile_panel.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        window.widget.findChild(QVBoxLayout,'mainLayout').insertWidget(1,self.profile_panel)
        self.screen=QComboBox()
        self.screen.setMinimumWidth(180)
        display=QHBoxLayout()
        display.addWidget(QLabel('Pantalla del escenario'))
        display.addWidget(self.screen,1)
        self.screen_panel = QWidget()
        self.screen_panel.setLayout(display)
        display.setContentsMargins(0, 0, 0, 0)
        window.widget.findChild(QVBoxLayout,'mainLayout').insertWidget(2,self.screen_panel)
        self.screen.activated.connect(self.choose_screen)
        app=QApplication.instance()
        app.screenAdded.connect(self.refresh_screens)
        app.screenRemoved.connect(self.refresh_screens)
        self.refresh_screens()
        self.audience=QComboBox()
        self.audience.addItem('Conversación directa','direct')
        self.audience.addItem('Hablar al público · indicaciones al oído','public')
        self.audience.setToolTip('Elige antes de conectar. Estas instrucciones forman parte de la personalidad de la sesión.')
        self.audience.setCurrentIndex(max(0,self.audience.findData(self.project.settings.get('audience','direct'))))
        self.audience.currentIndexChanged.connect(self.choose_audience)
        window.widget.findChild(QVBoxLayout,'previewColumn').insertWidget(0,self.audience)
        defaults=read_json(self.project.root/'config/audience-defaults.json',{})
        self.project.settings.setdefault('audience_instructions',defaults)
        self.instructions={}
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        self.instruction_dialog=QDialog(window.widget)
        self.instruction_dialog.setWindowTitle('Instrucciones de destinatario · editables')
        editor_layout=QVBoxLayout(self.instruction_dialog)
        for key,label in [('direct','Conversación directa'),('public','Hablar al público')]:
            editor_layout.addWidget(QLabel(label))
            field=QPlainTextEdit(self.project.settings['audience_instructions'].get(key,''))
            self.instructions[key]=field
            editor_layout.addWidget(field)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.instruction_dialog.accept)
        buttons.rejected.connect(self.instruction_dialog.reject)
        editor_layout.addWidget(buttons)
        edit_instructions=QPushButton('Editar instrucciones directa / público')
        self.instructions_button = edit_instructions
        edit_instructions.clicked.connect(lambda:window.run(self.edit_instructions))
        window.widget.findChild(QVBoxLayout,'previewColumn').insertWidget(1,edit_instructions)
        self.midi_status=QLabel('MIDI desconectado · aplica una entrada para probar')
        self.midi_status.setWordWrap(True)
        window.widget.findChild(QVBoxLayout,'audioLayout').insertWidget(1,self.midi_status)
        self.midi_channel=QComboBox()
        self.midi_channel.addItem('Todos los canales MIDI · cada asignación conserva su canal',None)
        for channel in range(16):
            self.midi_channel.addItem(f'Escuchar solo canal MIDI {channel+1}',channel)
        self.midi_channel.setCurrentIndex(max(0,self.midi_channel.findData(self.project.settings.get('midi_channel'))))
        self.midi_channel.activated.connect(self.choose_midi_channel)
        window.widget.findChild(QVBoxLayout,'audioLayout').insertWidget(2,self.midi_channel)
        keys=QHBoxLayout()
        self.key=QKeySequenceEdit()
        self.key.setMaximumSequenceLength(1)
        self.key.setToolTip('Elige una acción MIDI arriba y asigna una tecla. Mantener aplica; soltar restaura.')
        keys.addWidget(QLabel('Tecla para la acción'))
        keys.addWidget(self.key)
        for label,fn in [('Asignar tecla',self.assign_key),('Quitar tecla',self.remove_key)]:
            button=QPushButton(label)
            button.clicked.connect(lambda checked=False,fn=fn:window.run(fn))
            keys.addWidget(button)
        window.widget.findChild(QVBoxLayout,'midiLayout').addLayout(keys)
        self.key_label=QLabel()
        window.widget.findChild(QVBoxLayout,'midiLayout').addWidget(self.key_label)
        window.ui.midiActionCombo.currentIndexChanged.connect(self.describe_key)
        self.refresh_profiles()
        self.describe_key()
        window.daily.settings_button.setChecked(True)
        window.ui.tabs.setCurrentIndex(0)
        window.ui.releaseButton.setText('Soltar controles temporales')
        window.ui.releaseButton.setToolTip('Devuelve ojos y boca al estado base; no borra el perfil.')
        window.ui.stateCombo.setToolTip('Estado para editar. Activar lo aplica al escenario.')
        window.ui.liveStateCombo.setToolTip('Estado aplicado al escenario. Cambiarlo no corta la voz.')
        # Scrolling/layout are owned by the presentation layer, not routing.

    def choose_midi_channel(self,*_):
        if self.window.midi:
            self.window.midi.release_controls()
        self.project.settings['midi_channel']=self.midi_channel.currentData()

    def require_inactive(self):
        if self.window.runtime.mode != 'face':
            raise ValueError('Pulsa Detener y preparar antes de cargar o guardar un perfil.')

    def edit_instructions(self):
        self.require_inactive()
        for key,field in self.instructions.items():
            field.setPlainText(self.project.settings.get('audience_instructions',{}).get(key,''))
        if self.instruction_dialog.exec():
            self.project.settings['audience_instructions']={key:field.toPlainText().strip() for key,field in self.instructions.items()}
            self.project.save_settings()

    def refresh_profiles(self):
        self.profile.clear()
        self.profile.addItem('Configuración de trabajo · sin perfil',None)
        for identity,value in self.profiles.data['profiles'].items():
            self.profile.addItem(value['name'],identity)
        self.profile.setCurrentIndex(max(0,self.profile.findData(self.profiles.data.get('selected'))))

    def save(self):
        self.require_inactive()
        identity=self.profile.currentData()
        if not identity:
            return self.save_as()
        self.window.apply_audio()
        self.window.conversation_panel.save()
        self.profiles.save(self.profile.currentText(),identity)
        self.window.log('Perfil guardado. Los controles momentáneos no modifican esta copia.')

    def save_as(self):
        self.require_inactive()
        name,ok=QInputDialog.getText(self.window.widget,'Guardar perfil','Nombre:')
        if ok and name.strip():
            self.window.apply_audio()
            self.window.conversation_panel.save()
            self.profiles.save(name)
            self.refresh_profiles()

    def load(self):
        self.require_inactive()
        identity=self.profile.currentData()
        if not identity:
            return
        if QMessageBox.question(self.window.widget,'Cargar perfil','¿Reemplazar la configuración de trabajo por el perfil guardado?') != QMessageBox.StandardButton.Yes:
            return
        self.release_keys()
        self.window.release_all()
        self.window.runtime.stop_level()
        self.window.runtime.reset_conversation()
        self.profiles.load(identity)
        w=self.window
        w.active_state=self.project.character.get('default_state')
        w.show_panel.store=self.project.show
        w.show_panel.refresh_characters()
        w.conversation_panel.refresh()
        w.ui.promptEdit.setPlainText(self.project.settings.get('system_prompt',''))
        w.ui.gainSpin.setValue(self.project.settings.get('show_sensitivity',1))
        if w.midi:
            w.midi.service.select_port('__none__')
            w.midi.reload_store()
        w.refresh_devices(preserve_choices=False)
        w.refresh_visual_controls()
        w.assets.refresh()
        w.show_panel.refresh()
        self.refresh_screens()
        self.audience.setCurrentIndex(max(0,self.audience.findData(self.project.settings.get('audience','direct'))))
        self.midi_channel.setCurrentIndex(max(0,self.midi_channel.findData(self.project.settings.get('midi_channel'))))
        self.refresh_profiles()
        w.log('Perfil cargado · comprueba las conexiones antes de activar.')

    @staticmethod
    def screen_id(screen):
        return '|'.join((screen.name(),screen.manufacturer(),screen.model(),screen.serialNumber()))

    def refresh_screens(self,*_):
        self.screen.clear()
        for screen in QApplication.screens():
            size=screen.size()
            self.screen.addItem(f'{screen.name()} · {size.width()} × {size.height()}',self.screen_id(screen))
        saved=self.project.settings.get('stage_screen')
        index=self.screen.findData(saved)
        if saved and index < 0:
            self.window.log('Pantalla del perfil no disponible; el escenario puede abrirse en la pantalla actual.')
        if index < 0 and QApplication.primaryScreen():
            index=self.screen.findData(self.screen_id(QApplication.primaryScreen()))
        self.screen.setCurrentIndex(index)

    def choose_screen(self,*_):
        self.project.settings['stage_screen']=self.screen.currentData()

    def open_stage(self,fullscreen=False):
        stage=self.window.stage
        target=next((s for s in QApplication.screens() if self.screen_id(s)==self.screen.currentData()),None)
        stage.showNormal()
        if target:
            stage.windowHandle().setScreen(target)
            rect=target.availableGeometry()
            stage.move(rect.x(),rect.y())
            stage.resize(min(960,rect.width()),min(540,rect.height()))
        if fullscreen:
            stage.showFullScreen()

    def choose_audience(self,*_):
        value=self.audience.currentData()
        self.project.settings['audience']=value
        self.window.log('Destinatario al conectar la voz: '+self.audience.currentText())

    def assign_key(self):
        self.require_inactive()
        key=self.key.keySequence().toString()
        action=self.window.ui.midiActionCombo.currentData()
        if not key or not action:
            raise ValueError('Selecciona una acción y una tecla.')
        if key in ('Space','Esc','F11'):
            raise ValueError('Espacio, Escape y F11 ya tienen una función de escenario.')
        bindings=self.project.settings.setdefault('key_bindings',{})
        if key in bindings and bindings[key]!=action:
            raise ValueError('Esta tecla ya tiene otra acción; quítala primero.')
        bindings[key]=action
        self.project.save_settings()
        self.describe_key()

    def remove_key(self):
        self.require_inactive()
        action=self.window.ui.midiActionCombo.currentData()
        bindings=self.project.settings.setdefault('key_bindings',{})
        for key in list(bindings):
            if bindings[key]==action:
                del bindings[key]
        self.project.save_settings()
        self.describe_key()

    def describe_key(self,*_):
        action=self.window.ui.midiActionCombo.currentData()
        keys=[key for key,value in self.project.settings.get('key_bindings',{}).items() if value==action]
        self.key_label.setText('Teclas: '+(', '.join(keys) or 'sin asignar'))

    def release_keys(self):
        held,self.held=self.held,{}
        if self.window.midi:
            for key,action in held.items():
                self.window.midi.dispatch(action,False,source=('key',key))

    def event(self,watched,event):
        if event.type()==QEvent.Type.WindowDeactivate and watched in (self.window.widget,self.window.stage):
            self.release_keys()
        if event.type() not in (QEvent.Type.KeyPress,QEvent.Type.KeyRelease):
            return False
        if not hasattr(watched,'window') or watched.window() not in (self.window.widget,self.window.stage):
            return False
        if event.isAutoRepeat():
            return False
        if event.type()==QEvent.Type.KeyRelease and event.key() in self.held:
            action=self.held.pop(event.key())
            self.window.run(lambda:self.window.midi.dispatch(action,False,source=('key',event.key())))
            return True
        if self.window.runtime.mode=='face' or not self.window.midi:
            return False
        if isinstance(QApplication.focusWidget(),(QLineEdit,QTextEdit,QPlainTextEdit,QComboBox,QKeySequenceEdit,QAbstractSpinBox)):
            return False
        if event.type()==QEvent.Type.KeyPress:
            key=QKeySequence(event.keyCombination()).toString()
            action=self.project.settings.get('key_bindings',{}).get(key)
            if action and event.key() not in self.held:
                self.held[event.key()]=action
                self.window.run(lambda:self.window.midi.dispatch(action,True,source=('key',event.key())))
                return True
        return False
