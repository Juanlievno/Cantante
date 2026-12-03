import os
from pathlib import Path
import sys

os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
os.environ.setdefault('SD_ENABLE_ASIO', '1')

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QLockFile
from cantante import telemetry
from cantante.desktop.project import Project
from cantante.desktop.window import ControlWindow


def main():
    root = Path(__file__).resolve().parents[2]
    app = QApplication(sys.argv)
    app.setApplicationName('Cantante')
    app.setApplicationVersion('0.4.8')
    (root/'runtime').mkdir(exist_ok=True)
    telemetry.start_session(root, entry_point='app')
    lock=QLockFile(str(root/'runtime/application.lock'))
    if not lock.tryLock(0):
        telemetry.event('app_already_running')
        QMessageBox.information(None,'Cantante 0.4.8','Cantante 0.4.8 ya está abierto. Usa su ventana existente.')
        telemetry.close_session()
        return 0
    try:
        window = ControlWindow(Project(root))
    except Exception as error:
        telemetry.error_event('app_start_failed', error)
        QMessageBox.critical(None, 'Cantante no pudo iniciar', str(error))
        telemetry.close_session()
        return 1
    window.show()
    telemetry.event('app_started')
    app.aboutToQuit.connect(window.close)
    app.aboutToQuit.connect(telemetry.close_session)
    status = app.exec()
    telemetry.close_session()
    return status


if __name__ == '__main__':
    raise SystemExit(main())
