"""Compact everyday controls, sharing the full editor's existing widgets."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (QApplication, QAbstractSpinBox, QComboBox, QHBoxLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTextEdit,
                               QVBoxLayout, QWidget)


class DailyPanel:
    def __init__(self, window):
        self.window = window
        self.ui = ui = window.ui
        self.held = False
        self.settings_button = QPushButton('Configuración')
        self.settings_button.setObjectName('settingsButton')
        self.settings_button.setCheckable(True)
        self.settings_button.toggled.connect(self.configure)
        window.widget.findChild(QHBoxLayout, 'header').addWidget(self.settings_button)
        ui.settingsButton = self.settings_button
        ui.tabs.hide()
        ui.logEdit.setMaximumHeight(85)
        ui.previewHost.setMinimumSize(360, 200)
        panel = QWidget()
        panel.setObjectName('dailyPanel')
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.connect_button = QPushButton('Conectar voz')
        self.connect_button.setObjectName('connectVoiceButton')
        self.connect_button.clicked.connect(lambda: window.run(self.connect_voice))
        ui.connectVoiceButton = self.connect_button
        self.latency = QLabel('Respuesta: —')
        self.latency.setObjectName('latencyLabel')
        ui.latencyLabel = self.latency
        top.addWidget(self.connect_button)
        top.addWidget(self.latency)
        layout.addLayout(top)
        ui.talkButton.setText('Mantener para hablar · Espacio')
        ui.talkButton.setToolTip('Suelta para enviar. Si Synthia habla, tu intervención espera su turno.')
        for name in ('pttLayout', 'textLayout'):
            existing = window.widget.findChild(QHBoxLayout, name)
            row = QHBoxLayout()
            while existing.count():
                row.addItem(existing.takeAt(0))
            layout.addLayout(row)
        self.hint = QLabel()
        self.hint.setObjectName('voiceHint')
        self.hint.setWordWrap(True)
        ui.voiceHint = self.hint
        layout.addWidget(self.hint)
        column = window.widget.findChild(QVBoxLayout, 'previewColumn')
        column.insertWidget(column.indexOf(ui.runtimeLabel), panel)
        ui.previewTitle.setText(window.project.character['name'])
        self.configure(True)
        QApplication.instance().installEventFilter(window)

    def configure(self, visible):
        self.ui.tabs.setVisible(visible)
        for widget in (self.ui.eyePreviewLabel, self.ui.eyePreviewCombo,
                       self.ui.mouthPreviewLabel, self.ui.mouthPreviewCombo):
            widget.setVisible(visible)
        self.settings_button.setText('Solo operación' if visible else 'Mostrar configuración')
        if hasattr(self.window, 'presentation'):
            self.window.presentation.configure(visible)
        self.window.widget.resize(1240 if visible else 1040, 800)

    def connect_voice(self):
        current = self.window.runtime.conversation
        if current is not None and (getattr(current,'ready',False) or (getattr(current,'_busy',False) and not getattr(current,'error',None))):
            self.release()
            self.window.runtime.reset_conversation()
        else:
            if current is not None:
                self.window.runtime.reset_conversation()
            self.window.runtime.connect_conversation()
        self.poll()

    def poll(self):
        conversation = self.window.runtime.conversation
        show = self.window.runtime.mode != 'conversation'
        self.connect_button.setEnabled(not show or bool(conversation and (getattr(conversation, 'ready', False) or getattr(conversation, '_busy', False))))
        self.connect_button.setText('Desconectar voz' if conversation and getattr(conversation,'ready',False) else 'Reconectar voz' if conversation and getattr(conversation,'error',None) else 'Cancelar conexión' if conversation and getattr(conversation,'_busy',False) else 'Conectar voz')
        ready = bool(conversation and getattr(conversation, 'ready', False))
        if hasattr(self.window, 'lab'):
            self.window.lab.audience.setEnabled(not ready and not getattr(conversation, '_busy', False))
        for widget in (self.ui.talkButton, self.ui.stopTalkButton, self.ui.messageEdit, self.ui.sendButton):
            widget.setEnabled(not show and ready)
        self.ui.talkButton.setEnabled(not show and ready and getattr(conversation, 'input_ready', True))
        value = getattr(conversation, 'latency', None)
        self.latency.setText(f'Respuesta: {value:.2f} s' if isinstance(value, (float, int)) else 'Respuesta: —')
        # Explain the actual gating condition without changing connection/PTT.
        mode = self.window.runtime.mode
        if mode == 'face':
            hint = 'Preparación. Elige Conversación o SHOW para activar un modo.'
        elif mode == 'show':
            hint = ('SHOW activo. Sesión de voz conectada; vuelve a Conversación para hablar.'
                    if ready else 'SHOW activo. La animación recibe la entrada de audio y/o MIDI configurada.')
        elif getattr(conversation, 'error', None):
            hint = 'La voz notificó un error. Revisa el diagnóstico; reconecta si la sesión se cerró.'
        elif not ready:
            hint = ('Conectando voz; espera la confirmación.' if getattr(conversation, '_busy', False)
                    else 'Voz desconectada. Pulsa Conectar voz para habilitar el micrófono.')
        elif not getattr(conversation, 'input_ready', True):
            hint = 'El micrófono no está disponible todavía. Revisa la entrada en Audio / MIDI y el diagnóstico.'
        elif getattr(conversation, 'recording', False):
            hint = 'Grabando tu intervención. Suelta para enviarla.'
        else:
            hint = 'Mantén Hablar o Espacio. Suelta para enviar; si hay una respuesta, tu frase espera en cola.'
        self.hint.setText(hint)
        if hasattr(self.ui, 'audienceHint'):
            self.ui.audienceHint.setText('Destinatario fijado para esta sesión' if ready or getattr(conversation, '_busy', False)
                                        else 'Destinatario · elegir antes de conectar')

    def release(self):
        if self.held:
            self.held = False
            self.ui.talkButton.setDown(False)
            self.window.run(self.window.runtime.release)

    def press(self):
        if not self.held and self.ui.talkButton.isEnabled():
            self.held = True
            self.ui.talkButton.setDown(True)
            self.window.run(self.window.press_talk)

    def event(self, watched, event):
        if event.type() == QEvent.Type.WindowDeactivate and watched is self.window.widget:
            self.release()
        if event.type() not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        if not isinstance(watched, QWidget) or watched.window() is not self.window.widget:
            return False
        if event.key() != Qt.Key.Key_Space:
            return False
        if event.type() == QEvent.Type.KeyRelease and self.held:
            if not event.isAutoRepeat():
                self.release()
            return True
        if event.modifiers() != Qt.KeyboardModifier.NoModifier:
            return False
        if isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractSpinBox)):
            return False
        if not self.ui.talkButton.isEnabled():
            return False
        if event.type() == QEvent.Type.KeyPress:
            if not event.isAutoRepeat() and not self.held:
                self.press()
            return True
        return False

    def close(self):
        self.release()
        QApplication.instance().removeEventFilter(self.window)
