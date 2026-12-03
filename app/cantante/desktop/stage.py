"""Qt composition keeps alpha intact; the stage never contains control widgets."""
from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget


def live_character(project, mode, busy):
    return project.show.character if mode == 'show' and not busy else project.character


def compose(project, face, state=None, *, speaking=False, character=None, audio_level=None):
    character = project.character if character is None else character
    state = state or {}
    # A saved state owns its palette in both operating modes. Legacy states
    # without palettes continue to use the character's assigned images.
    character = dict(character)
    for field in ('eyes', 'mouths', 'base_asset', 'background_asset'):
        if field in state:
            character[field] = state[field]
    background = state.get('background_asset') or character.get('background_asset')
    base = state.get('base_asset') or character.get('base_asset')
    eyes = character['eyes'].get(face.eyes) or character['eyes'].get('center')
    mouth = character['mouths'].get(face.mouth) or character['mouths'].get('closed')
    if state.get('eyes_mode', 'fixed') == 'fixed':
        eyes = state.get('eyes_asset') or eyes
    if face.eyes == 'closed':
        if state.get('blink', True):
            eyes = character['eyes'].get('closed') or eyes
        elif state.get('eyes_mode') == 'auto':
            eyes = character['eyes'].get('center') or eyes
    if state.get('mouth_mode') == 'fixed':
        mouth = state.get('mouth_asset') or mouth
    elif audio_level is not None and state.get('mouth_levels'):
        levels = sorted(state['mouth_levels'], key=lambda row: row['min'])
        mouth = levels[0]['asset']
        for row in levels:
            if audio_level >= row['min']:
                mouth = row['asset']
    result = QImage(*project.canvas, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    try:
        for asset_id in (background, base, eyes, mouth):
            if asset_id in project.records:
                painter.drawImage(0, 0, project.image(asset_id))
    finally:
        painter.end()
    return result


class Stage(QWidget):
    talkPressed = Signal()
    talkReleased = Signal()

    def __init__(self, parent=None, *, preview=False):
        super().__init__(parent)
        self.preview = preview
        self.frame = QImage()
        self.setWindowTitle('Cantante Lab · Escenario')
        self.resize(960, 540)
        self._talking = False

    def set_frame(self, image):
        self.frame = image
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#090d12'))
        if self.frame.isNull():
            return
        size = self.frame.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRect((self.width() - size.width()) // 2, (self.height() - size.height()) // 2, size.width(), size.height())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(target, self.frame)

    def keyPressEvent(self, event):
        if event.isAutoRepeat():
            return
        if event.key() == Qt.Key.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif event.key() == Qt.Key.Key_Escape:
            self._release()
            self.showNormal()
        elif event.key() == Qt.Key.Key_Space and not self.preview:
            self._talking = True
            self.talkPressed.emit()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._release()

    def _release(self):
        if self._talking:
            self._talking = False
            self.talkReleased.emit()

    def focusOutEvent(self, event):
        self._release()
        super().focusOutEvent(event)

    def closeEvent(self, event):
        self._release()
        super().closeEvent(event)
