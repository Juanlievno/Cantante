"""Gemini streaming settings; connection is the same session used for speaking."""
from cantante.conversation.credentials import load_key, save_key
from cantante.conversation.gemini_live import DEFAULT_MODEL, DEFAULT_VOICE
from cantante.face.animator import RuntimeState


class ConversationPanel:
    def __init__(self, window):
        self.window = window
        self.ui = window.ui
        self.project = window.project
        self.ui.recoveryGroup.hide()
        window.connect('retryTurnButton', self.retry)
        window.connect('discardTurnButton', self.discard)
        self.ui.providerCombo.addItem('Gemini Live · voz progresiva', 'gemini')
        self.ui.providerCombo.setEnabled(False)
        self.ui.testGeminiButton.setText('Guardar y conectar voz')
        self.ui.testGeminiButton.setToolTip('Abre la sesión de conversación y los dispositivos de audio. Mantén Hablar para enviar voz.')
        window.connect('testGeminiButton', self.test)
        self.refresh()

    def refresh(self, *_):
        settings = self.project.settings
        self.ui.modelLabel.setText('Modelo Gemini Live')
        self.ui.voiceLabel.setText('Voz Gemini')
        self.ui.modelEdit.setText(settings.get('gemini_model', DEFAULT_MODEL))
        self.ui.voiceEdit.setText(settings.get('gemini_voice', DEFAULT_VOICE))
        self.ui.rateSpin.hide()
        self.ui.rateLabel.hide()
        self.ui.conversationHint.setText(
            'Conecta una vez y mantén Hablar para enviar tu voz. Al soltar se cierra la frase. '
            'Si Synthia responde, tu intervención espera en cola. Interrumpir corta y vacía la cola. '
            'El destinatario se elige antes de conectar; sus instrucciones se editan junto al escenario.')
        self.key_status()

    def key_status(self):
        try:
            present = bool(load_key(self.project.root))
        except ValueError as error:
            self.ui.geminiStatus.setText(str(error))
            return
        self.ui.geminiKeyEdit.setPlaceholderText('Clave guardada · deja vacío para conservarla' if present else 'Pega aquí tu clave y guarda')
        self.ui.geminiStatus.setText('Clave guardada · sin conectar' if present else 'Sin clave guardada')

    def save(self):
        runtime = self.window.runtime
        if runtime.conversation and (runtime.conversation.state != RuntimeState.IDLE or getattr(runtime.conversation, 'has_failed_turn', False)):
            raise ValueError('Interrumpe la conversación antes de guardar.')
        model = self.ui.modelEdit.text().strip()
        voice = self.ui.voiceEdit.text().strip()
        prompt = self.ui.promptEdit.toPlainText().strip()
        if not model or not voice or not prompt:
            raise ValueError('Modelo, voz y personalidad no pueden estar vacíos.')
        entered = self.ui.geminiKeyEdit.text().strip()
        if entered:
            save_key(self.project.root, entered)
            self.ui.geminiKeyEdit.clear()
        self.project.settings.update(gemini_model=model, gemini_voice=voice,
                                     conversation_provider='gemini', system_prompt=prompt)
        self.project.save_settings()
        runtime.reset_conversation()
        self.window._last_text = ('', '')
        self.key_status()
        self.window.log('Conversación guardada. Conecta la voz para usar estos ajustes.')

    def test(self):
        self.save()
        if not load_key(self.project.root):
            raise ValueError('Falta la clave Gemini. Guárdala en Configuración → Voz e IA.')
        combo = self.ui.modeCombo
        combo.setCurrentIndex(combo.findData('conversation'))
        self.window.runtime.connect_conversation()
        self.ui.geminiStatus.setText('Conectando voz y dispositivos de audio…')

    def poll(self):
        conversation = self.window.runtime.conversation
        failed = bool(conversation and getattr(conversation, 'has_failed_turn', False))
        self.ui.recoveryGroup.setVisible(failed)
        if conversation:
            self.ui.geminiStatus.setText('Voz conectada' if getattr(conversation, 'ready', False)
                                        else getattr(conversation, 'status', 'Conectando…'))

    def retry(self):
        if self.window.runtime.conversation and self.window.runtime.conversation.has_failed_turn:
            self.window.runtime.conversation.retry_failed()
            self.window.log('Reintentando la intervención conservada.')

    def discard(self):
        if self.window.runtime.conversation and self.window.runtime.conversation.has_failed_turn:
            self.window.runtime.conversation.discard_failed()
            self.window.log('Intervención fallida descartada.')

    def close(self):
        pass
