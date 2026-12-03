"""Asset actions are explicit and separate from the Qt window wiring."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap, QRegion
from PySide6.QtWidgets import QFileDialog, QInputDialog, QListWidgetItem, QMessageBox

from .project import CATEGORIES, LABELS, SLOTS, slots_for


def asset_icon(path):
    """Enlarge the visible art in thumbnails; never alter the source PNG."""
    pixmap = QPixmap(str(path))
    if not pixmap.isNull() and pixmap.hasAlphaChannel():
        bounds = QRegion(pixmap.mask()).boundingRect()
        if not bounds.isEmpty():
            pixmap = pixmap.copy(bounds.adjusted(-2, -2, 2, 2).intersected(pixmap.rect()))
    return QIcon(pixmap)


class AssetsPanel:
    def __init__(self, window):
        self.window = window
        self.ui = window.ui
        self.project = window.project
        for category, label in CATEGORIES.items():
            self.ui.categoryCombo.addItem(label, category)
        self.ui.categoryCombo.currentIndexChanged.connect(self.change_category)
        self.ui.searchEdit.textChanged.connect(self.refresh)
        self.ui.slotCombo.currentIndexChanged.connect(self.show_assignment)
        self.ui.assetList.itemSelectionChanged.connect(self.selection_changed)
        for name, method in [('importButton', self.import_images), ('deleteButton', self.delete_image),
                             ('assignButton', self.assign), ('clearSlotButton', self.clear_slot),
                             ('activateStateButton', self.activate_state), ('saveStateButton', self.save_state),
                             ('editStateButton', self.edit_state), ('addSlotButton', self.add_slot),
                             ('deleteStateButton', self.delete_state)]:
            window.connect(name, method)
        self.change_category()
        self.refresh_states()

    def change_category(self, *_):
        category = self.ui.categoryCombo.currentData()
        self.ui.slotCombo.clear()
        for slot in slots_for(self.project.character, category):
            self.ui.slotCombo.addItem('Base' if category == 'bases' else LABELS.get(slot, slot), slot)
        self.ui.addSlotButton.setVisible(category in ('eyes', 'mouths'))
        self.refresh()

    def refresh(self, *_):
        selected = self.selected_id()
        category = self.ui.categoryCombo.currentData()
        search = self.ui.searchEdit.text().strip().casefold()
        self.ui.assetList.clear()
        for record in sorted(self.project.records.values(), key=lambda r: r['label'].casefold()):
            if record['category'] != category or search not in record['label'].casefold():
                continue
            used = self.project.references(record['id'])
            text = record['label'] + ('  ·  en uso' if used else '')
            item = QListWidgetItem(asset_icon(self.project.asset_path(record['id'])), text)
            item.setData(Qt.ItemDataRole.UserRole, record['id'])
            item.setToolTip('\n'.join(used) if used else 'Disponible para asignar')
            self.ui.assetList.addItem(item)
            if record['id'] == selected:
                self.ui.assetList.setCurrentItem(item)
        if self.ui.assetList.currentItem() is None and self.ui.assetList.count():
            self.ui.assetList.setCurrentRow(0)
        self.show_assignment()
        self.selection_changed()
        self.window.refresh_visual_controls()
        if self.window.midi:
            self.window.midi.refresh_actions()

    def selected_id(self):
        item = self.ui.assetList.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def selection_changed(self):
        selected = self.selected_id() is not None
        self.ui.assignButton.setEnabled(selected)
        self.ui.deleteButton.setEnabled(selected)

    def show_assignment(self, *_):
        category, slot = self.ui.categoryCombo.currentData(), self.ui.slotCombo.currentData()
        if category is None or slot is None:
            return
        asset_id = self.project.assigned(category, slot)
        label = self.project.records.get(asset_id, {}).get('label', 'Sin imagen')
        self.ui.assignedLabel.setText('Asignada: ' + label)
        self.ui.clearSlotButton.setEnabled(asset_id is not None)

    def import_images(self):
        paths, _ = QFileDialog.getOpenFileNames(self.window.widget, 'Importar imágenes', '', 'Imágenes PNG (*.png)')
        count = 0
        for path in paths:
            try:
                self.project.import_png(path, self.ui.categoryCombo.currentData())
                count += 1
            except (ValueError, OSError) as error:
                self.window.log(f'No se importó {path}: {error}')
        self.refresh()
        if paths:
            self.window.log(f'{count} imagen(es) disponibles en la biblioteca. Selecciona una y pulsa Usar seleccionada.')

    def assign(self):
        category, slot = self.ui.categoryCombo.currentData(), self.ui.slotCombo.currentData()
        self.project.assign(category, slot, self.selected_id())
        if category in ('eyes', 'mouths'):
            combo = self.ui.eyePreviewCombo if category == 'eyes' else self.ui.mouthPreviewCombo
            combo.setCurrentIndex(combo.findData(slot))
        self.refresh()
        self.window.log('Imagen asignada y guardada.')

    def clear_slot(self):
        self.project.assign(self.ui.categoryCombo.currentData(), self.ui.slotCombo.currentData(), None)
        self.refresh()

    def add_slot(self):
        if not self.selected_id():
            raise ValueError('Selecciona primero una imagen de la biblioteca.')
        name, ok = QInputDialog.getText(self.window.widget, 'Nueva posición', 'Nombre para esta imagen (por ejemplo Boca 4):')
        if not ok or not name.strip():
            return
        name = name.strip()
        category = self.ui.categoryCombo.currentData()
        if name in self.project.character[category]:
            raise ValueError('Ese nombre ya existe. Selecciónalo para cambiar su imagen.')
        self.project.assign(category, name, self.selected_id())
        self.change_category()
        self.ui.slotCombo.setCurrentIndex(self.ui.slotCombo.findData(name))

    def delete_image(self):
        asset_id = self.selected_id()
        if not asset_id:
            return
        refs = self.project.references(asset_id)
        label = self.project.records[asset_id]['label']
        detail = f'Eliminar «{label}» de esta versión.'
        if refs:
            detail += '\n\nSe quitará también de estas capas o estados:\n' + '\n'.join(refs)
        detail += '\n\nEl archivo que importaste y el histórico se conservarán.'
        if QMessageBox.question(self.window.widget, 'Eliminar imagen', detail,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.project.delete_asset(asset_id, detach=True)
        self.refresh()
        self.window.log('Imagen eliminada de el laboratorio.')

    def refresh_states(self):
        for combo in (self.ui.stateCombo, self.ui.liveStateCombo):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem('Apariencia base del perfil', None)
            for name, state in self.project.character.get('states', {}).items():
                combo.addItem(state.get('label', name), name)
            combo.setCurrentIndex(max(0, combo.findData(self.window.active_state)))
            combo.blockSignals(False)
        if self.window.midi:
            self.window.midi.refresh_actions()

    def activate_state(self):
        self.window.activate_visual_state(self.ui.stateCombo.currentData())

    def save_state(self):
        self._edit_state()

    def edit_state(self):
        name = self.ui.stateCombo.currentData()
        if name is None:
            raise ValueError('Selecciona un estado para editarlo o crea uno nuevo.')
        self._edit_state(name)

    def _edit_state(self, existing=None):
        from copy import deepcopy
        from .state_editor import StateEditor
        from PySide6.QtWidgets import QDialog
        states = self.project.character.setdefault('states', {})
        seed = states.get(existing or self.window.active_state)
        editor = StateEditor(self.project, seed, name=existing or '', parent=self.window.widget, midi=self.window.midi)
        if editor.exec() != QDialog.DialogCode.Accepted:
            editor.deleteLater()
            return
        value = editor.value
        editor.deleteLater()
        name = value['id']
        if name in states and existing is None:
            raise ValueError('Ese estado ya existe. Usa Editar estado para cambiarlo.')
        before = deepcopy(states)
        states[name] = value
        try:
            self.project.save_character()
        except Exception:
            self.project.character['states'] = before
            raise
        self.refresh_states()
        self.ui.stateCombo.setCurrentIndex(self.ui.stateCombo.findData(name))
        self.window.refresh_visual_controls()
        self.window.log(f'Estado global «{name}» guardado. Activar lo aplica a Conversación y SHOW.')

    def delete_state(self):
        name = self.ui.stateCombo.currentData()
        if name and QMessageBox.question(self.window.widget, 'Eliminar estado', f'¿Eliminar «{name}»?') == QMessageBox.StandardButton.Yes:
            self.project.character['states'].pop(name)
            if self.project.character.get('default_state') == name:
                self.project.character['default_state'] = None
            if self.window.active_state == name:
                self.window.active_state = None
            self.project.save_character()
            self.refresh_states()
