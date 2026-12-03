"""Presentation only: keep the existing widgets, signals and operating engines."""
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPixmap
from pathlib import Path
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QFrame, QBoxLayout, QFormLayout)


STYLE = '''
QWidget { background: #0B0D11; color: #F3F4F7; font-family: "Segoe UI"; font-size: 14px; }
QLabel { background: transparent; }
QLabel#titleLabel { font-size: 27px; font-weight: 700; color: #C6A0E2; }
QLabel#brandLabel { color: #C9CBD2; font-size: 13px; font-weight: 600; }
QLabel#previewTitle, QLabel#logLabel { color: #C9CBD2; font-size: 12px; font-weight: 600; }
QLabel#runtimeLabel { color: #C6A0E2; font-size: 18px; font-weight: 600; }
QLabel#footerLabel { color: #9B9FAB; font-size: 12px; }
QLabel#voiceHint, QLabel#audienceHint { color: #D8C6E8; padding: 4px 0; }
QTabWidget::pane { border: 0; background: #14181E; }
QTabBar::tab { background: #14181E; padding: 10px 11px; color: #C9CBD2; }
QTabBar::tab:selected { color: #F3F4F7; background: #5D387C; }
QPushButton { padding: 7px 10px; border: 1px solid #383D49; border-radius: 7px; background: #1C222A; color: #F3F4F7; font-weight: 600; }
QPushButton:hover { background: #252932; border-color: #686E7B; }
QPushButton:pressed, QPushButton:checked { background: #5D387C; border-color: #C6A0E2; color: #F3F4F7; }
QPushButton:focus { border: 2px solid #C6A0E2; }
QPushButton:disabled { color: #9B9FAB; background: #14181E; border-color: #383D49; }
QPushButton#talkButton, QPushButton#importButton, QPushButton#applyAudioButton { background: #C6A0E2; color: #101216; border-color: #C6A0E2; font-weight: 600; }
QPushButton#talkButton:hover, QPushButton#importButton:hover, QPushButton#applyAudioButton:hover { background: #D4B8E9; border-color: #D4B8E9; }
QPushButton#talkButton:disabled, QPushButton#importButton:disabled, QPushButton#applyAudioButton:disabled { background: #1C222A; color: #9B9FAB; border-color: #383D49; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { padding: 6px; border: 1px solid #383D49; border-radius: 6px; background: #1C222A; color: #F3F4F7; }
QComboBox QAbstractItemView { background: #1C222A; selection-background-color: #5D387C; selection-color: #F3F4F7; border: 1px solid #383D49; }
QPlainTextEdit, QListWidget { background: #1C222A; border: 1px solid #383D49; border-radius: 6px; padding: 4px; color: #F3F4F7; }
QListWidget::item:selected { background: #5D387C; color: #F3F4F7; border-radius: 5px; }
QGroupBox { border: 1px solid #383D49; border-radius: 8px; margin-top: 12px; padding-top: 14px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #C6A0E2; font-weight: 600; font-size: 13px; }
QProgressBar { border: 1px solid #383D49; border-radius: 5px; text-align: center; min-height: 25px; color: #F3F4F7; background: #1C222A; }
QProgressBar::chunk { background: #5D387C; border-radius: 5px; }
QScrollArea { border: none; }
QScrollBar:vertical { width: 12px; background: #0B0D11; }
QScrollBar::handle:vertical { background: #383D49; min-height: 28px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #5D387C; }
QToolTip { color: #F3F4F7; background: #1C222A; border: 1px solid #C6A0E2; border-radius: 6px; padding: 6px 10px; font-size: 12px; }
'''


class Presentation:
    def __init__(self, window):
        self.window = window
        ui = window.ui
        window.widget.setStyleSheet(STYLE)
        header = window.widget.findChild(QHBoxLayout, 'header')
        logo = QLabel()
        logo.setPixmap(QPixmap(str(Path(__file__).parent / 'resources/cantante.png')).scaled(
            42, 42, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        logo.setAccessibleName('Símbolo de Cantante')
        header.insertWidget(0, logo)
        brand = QLabel('VOLTA')
        brand.setObjectName('brandLabel')
        brand.setToolTip('Marca general')
        header.insertWidget(3, brand)
        ui.footerLabel.setText('Cantante 0.4.8 · Espacio: mantener para hablar · F11: escenario · Esc: volver')
        ui.tabs.setTabText(1, 'Apariencia SHOW')
        ui.tabs.setTabText(3, 'Voz e IA')
        ui.tabs.setAccessibleName('Configuración; estas pestañas no cambian el modo activo')
        ui.assetsHint.setText('Biblioteca compartida por Conversación y SHOW. Selecciona una imagen para asignarla; los estados se editan abajo.')
        ui.assignmentGroup.setTitle('Asignación de la imagen seleccionada')
        ui.statesGroup.setTitle('Estado en edición')
        ui.activateStateButton.setText('Aplicar al escenario')
        ui.liveStateLabel.setText('Estado aplicado')
        ui.eyePreviewLabel.setText('Ojos · temporal')
        ui.mouthPreviewLabel.setText('Boca · temporal')
        ui.assetList.setIconSize(QSize(72, 44))
        ui.assetList.setGridSize(QSize(115, 80))
        ui.assetList.setMinimumHeight(150)
        ui.assetList.setMaximumHeight(180)
        ui.showAssetList.setMaximumHeight(220)
        ui.promptEdit.setMinimumHeight(150)
        ui.previewHost.setMinimumSize(300, 155)
        ui.previewHost.setMaximumHeight(245)

        # Keep tab page identity and all bound widgets. Only the page's existing
        # layout moves inside a scroll area; the tab strip stays reachable.
        self.editor_scrolls = []
        for index in range(ui.tabs.count()):
            page = ui.tabs.widget(index)
            content = QWidget()
            content.setLayout(page.layout())
            scroll = self.scroll(content)
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(scroll)
            self.editor_scrolls.append(scroll)

        column = window.widget.findChild(QVBoxLayout, 'previewColumn')
        mode_row = QHBoxLayout()
        self.mode_buttons = {}
        for label, mode in (('Conversación', 'conversation'), ('SHOW', 'show')):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setMinimumHeight(42)
            button.clicked.connect(lambda checked=False, mode=mode: self.choose_mode(mode))
            mode_row.addWidget(button)
            self.mode_buttons[mode] = button
        column.insertLayout(0, mode_row)
        ui.modeCombo.hide()
        self.prepare = QPushButton('Detener y preparar')
        self.prepare.setToolTip('Cierra la voz y detiene SHOW para preparar perfiles. Conserva tus imágenes y estados.')
        self.prepare.clicked.connect(lambda: ui.modeCombo.setCurrentIndex(ui.modeCombo.findData('face')))
        column.insertWidget(1, self.prepare)
        audience_hint = QLabel('Destinatario · elegir antes de conectar')
        audience_hint.setObjectName('audienceHint')
        audience_hint.setWordWrap(True)
        column.insertWidget(2, audience_hint)
        ui.audienceHint = audience_hint
        ui.modeCombo.currentIndexChanged.connect(self.sync_mode)
        self.sync_mode()
        window.lab.audience.setAccessibleName('Destinatario de la conversación; elegir antes de conectar')

        # Group the bound controls without replacing any event handlers.
        preview_form = window.widget.findChild(QFormLayout, 'previewForm')
        old_mode = window.widget.findChild(QHBoxLayout, 'modeLayout')
        old_mode.removeWidget(ui.releaseButton)
        while column.count():
            column.takeAt(0)
        self.stage_panel = QWidget()
        stage_layout = QVBoxLayout(self.stage_panel)
        stage_layout.setContentsMargins(0, 0, 0, 0)
        stage_layout.addWidget(ui.previewTitle)
        stage_layout.addWidget(ui.previewHost)
        stage_layout.addLayout(preview_form)
        stage_layout.addWidget(ui.releaseButton)
        stage_layout.addWidget(ui.stateLabel)
        stage_layout.addStretch()
        self.voice_panel = QWidget()
        voice_layout = QVBoxLayout(self.voice_panel)
        voice_layout.setContentsMargins(0, 0, 0, 0)
        voice_layout.addWidget(audience_hint)
        voice_layout.addWidget(window.lab.audience)
        voice_layout.addWidget(window.lab.instructions_button)
        voice_layout.addWidget(ui.dailyPanel if hasattr(ui, 'dailyPanel') else window.widget.findChild(QWidget, 'dailyPanel'))
        voice_layout.addWidget(ui.runtimeLabel)
        voice_layout.addWidget(ui.recoveryGroup)
        self.details = QPushButton('Ver actividad y diagnóstico')
        self.details.setCheckable(True)
        self.details.toggled.connect(ui.logEdit.setVisible)
        self.details.toggled.connect(lambda shown: self.details.setText('Ocultar diagnóstico' if shown else 'Ver actividad y diagnóstico'))
        voice_layout.addWidget(self.details)
        voice_layout.addWidget(ui.logEdit)
        voice_layout.addStretch()
        ui.logLabel.hide()
        ui.logEdit.hide()
        column.addLayout(mode_row)
        column.addWidget(self.prepare)
        self.workspace = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.workspace.addWidget(self.stage_panel)
        self.workspace.addWidget(self.voice_panel)
        column.addLayout(self.workspace)

        # The operator panel scrolls independently; the header and editor tabs
        # no longer vanish when an editor is tall.
        body = window.widget.findChild(QHBoxLayout, 'bodyLayout')
        body.takeAt(1)
        operation = QWidget()
        operation.setLayout(column)
        self.operation_scroll = self.scroll(operation)
        body.addWidget(self.operation_scroll, 2)
        body.setStretch(0, 3)
        ui.tabs.setMinimumWidth(420)
        self.operation_scroll.setMinimumWidth(360)
        window.widget.setMinimumSize(850, 620)
        window.widget.resize(1240, 800)
        self.configure(True)

    @staticmethod
    def scroll(content):
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        return scroll

    def sync_mode(self, *_):
        mode = self.window.ui.modeCombo.currentData()
        for identity, button in self.mode_buttons.items():
            button.setChecked(mode == identity)
        self.prepare.setEnabled(mode != 'face')
        self.prepare.setText('Preparación · sin modo activo' if mode == 'face' else 'Detener y preparar')

    def choose_mode(self, mode):
        combo = self.window.ui.modeCombo
        combo.setCurrentIndex(combo.findData(mode))
        # Clicking the already active checkable button must not make it appear
        # inactive; QComboBox emits no change signal for the same index.
        self.sync_mode()

    def configure(self, visible):
        self.window.lab.profile_panel.setVisible(visible)
        self.window.lab.screen_panel.setVisible(visible)
        self.window.lab.instructions_button.setVisible(visible)
        self.workspace.setDirection(QBoxLayout.Direction.TopToBottom if visible else QBoxLayout.Direction.LeftToRight)
        self.workspace.setStretch(0, 0 if visible else 4)
        self.workspace.setStretch(1, 0 if visible else 5)
        self.window.ui.previewHost.setMinimumHeight(130 if visible else 220)
        self.window.ui.previewHost.setMaximumHeight(150 if visible else 360)
