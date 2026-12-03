"""Visual SHOW editor. It never opens or reconfigures an audio device."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QFileDialog, QInputDialog, QListWidgetItem, QMessageBox

from .project import CATEGORIES, LABELS, SLOTS, slots_for
from cantante.face.renderer import FaceState
from .assets_panel import asset_icon


class ShowPanel:
    def __init__(self, window):
        self.window, self.ui, self.project = window, window.ui, window.project
        self.store = self.project.show
        self.ui.showLegacyButton.toggled.connect(self.ui.showLegacyGroup.setVisible)
        for category, label in CATEGORIES.items():
            self.ui.showCategoryCombo.addItem(label, category)
        for combo, category in [(self.ui.showEyeCombo, 'eyes'), (self.ui.showMouthCombo, 'mouths')]:
            combo.addItem('Ojos automáticos' if category == 'eyes' else 'Boca automática', None)
            for slot in slots_for(self.store.character, category):
                combo.addItem(LABELS.get(slot, slot), slot)
        self.ui.showCharacterCombo.currentIndexChanged.connect(lambda: window.run(self.select_character))
        self.ui.showCategoryCombo.currentIndexChanged.connect(self.change_category)
        self.ui.showSearchEdit.textChanged.connect(self.refresh)
        self.ui.showSlotCombo.currentIndexChanged.connect(self.show_assignment)
        self.ui.showAssetList.itemSelectionChanged.connect(self.selection_changed)
        for name, method in [('showNewButton', self.duplicate), ('showRenameButton', self.rename),
                             ('showRemoveCharacterButton', self.remove_character), ('showImportButton', self.import_images),
                             ('showDeleteAssetButton', self.delete_image), ('showAssignButton', self.assign),
                             ('showClearButton', self.clear), ('showActivateButton', self.activate)]:
            window.connect(name, method)
        self.refresh_characters()
        self.change_category()

    def refresh_characters(self):
        combo = self.ui.showCharacterCombo
        combo.blockSignals(True)
        combo.clear()
        for profile_id, profile in self.store.profiles.items():
            combo.addItem(profile['name'], profile_id)
        combo.setCurrentIndex(combo.findData(self.store.active_id))
        combo.blockSignals(False)
        self.ui.showRemoveCharacterButton.setEnabled(len(self.store.profiles) > 1)

    def select_character(self):
        self.store.select(self.ui.showCharacterCombo.currentData())
        self.ui.showEyeCombo.setCurrentIndex(0)
        self.ui.showMouthCombo.setCurrentIndex(0)
        self.refresh()

    def duplicate(self):
        name, ok = QInputDialog.getText(self.window.widget, 'Nuevo personaje SHOW', 'Nombre de la copia:')
        if ok and name.strip():
            self.store.duplicate(name)
            self.refresh_characters()
            self.refresh()

    def rename(self):
        name, ok = QInputDialog.getText(self.window.widget, 'Renombrar personaje SHOW', 'Nombre:', text=self.store.character['name'])
        if ok and name.strip():
            self.store.rename(name)
            self.refresh_characters()

    def remove_character(self):
        if QMessageBox.question(self.window.widget, 'Eliminar personaje SHOW',
                                '¿Eliminar esta configuración SHOW? Las imágenes de la biblioteca se conservarán.',
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.store.remove(self.store.active_id)
            self.refresh_characters()
            self.refresh()

    def change_category(self, *_):
        category = self.ui.showCategoryCombo.currentData()
        self.ui.showSlotCombo.clear()
        for slot in slots_for(self.store.character, category):
            self.ui.showSlotCombo.addItem('Base' if category == 'bases' else LABELS.get(slot, slot), slot)
        self.refresh()

    def selected_id(self):
        item = self.ui.showAssetList.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh(self, *_):
        selected = self.selected_id()
        category = self.ui.showCategoryCombo.currentData()
        search = self.ui.showSearchEdit.text().strip().casefold()
        self.ui.showAssetList.clear()
        for record in sorted(self.project.records.values(), key=lambda item: item['label'].casefold()):
            if record['category'] != category or search not in record['label'].casefold():
                continue
            item = QListWidgetItem(asset_icon(self.project.asset_path(record['id'])), record['label'])
            item.setData(Qt.ItemDataRole.UserRole, record['id'])
            item.setToolTip('\n'.join(self.project.references(record['id'])))
            self.ui.showAssetList.addItem(item)
            if record['id'] == selected:
                self.ui.showAssetList.setCurrentItem(item)
        if self.ui.showAssetList.currentItem() is None and self.ui.showAssetList.count():
            self.ui.showAssetList.setCurrentRow(0)
        self.selection_changed()
        self.show_assignment()

    def selection_changed(self):
        selected = self.selected_id() is not None
        self.ui.showAssignButton.setEnabled(selected)
        self.ui.showDeleteAssetButton.setEnabled(selected)

    def show_assignment(self, *_):
        category, slot = self.ui.showCategoryCombo.currentData(), self.ui.showSlotCombo.currentData()
        if category is None or slot is None:
            return
        asset_id = self.store.assigned(category, slot)
        self.ui.showAssignedLabel.setText('Asignada en SHOW: ' + self.project.records.get(asset_id, {}).get('label', 'Sin imagen'))
        self.ui.showClearButton.setEnabled(asset_id is not None)

    def assign(self):
        category, slot = self.ui.showCategoryCombo.currentData(), self.ui.showSlotCombo.currentData()
        self.store.assign(category, slot, self.selected_id())
        if category in ('eyes', 'mouths'):
            combo = self.ui.showEyeCombo if category == 'eyes' else self.ui.showMouthCombo
            combo.setCurrentIndex(combo.findData(slot))
        self.refresh()
        self.window.log('Capa SHOW guardada. El personaje de conversación conserva sus imágenes.')

    def clear(self):
        self.store.assign(self.ui.showCategoryCombo.currentData(), self.ui.showSlotCombo.currentData(), None)
        self.refresh()

    def import_images(self):
        paths, _ = QFileDialog.getOpenFileNames(self.window.widget, 'Importar imágenes para SHOW', '', 'Imágenes PNG (*.png)')
        for path in paths:
            try:
                self.project.import_png(path, self.ui.showCategoryCombo.currentData())
            except (OSError, ValueError) as error:
                self.window.log(f'No se importó {path}: {error}')
        self.refresh()
        self.window.assets.refresh()

    def delete_image(self):
        asset_id = self.selected_id()
        if asset_id is None:
            return
        refs = self.project.references(asset_id)
        message = 'Eliminar de la biblioteca del laboratorio. El histórico y el PNG original se conservan.'
        if refs:
            message += '\n\nTambién se quitará de:\n' + '\n'.join(refs)
        if QMessageBox.question(self.window.widget, 'Eliminar imagen', message,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.project.delete_asset(asset_id, detach=True)
            self.refresh()
            self.window.assets.refresh()

    def preview_face(self, face):
        return FaceState(self.ui.showEyeCombo.currentData() or face.eyes,
                         self.ui.showMouthCombo.currentData() or face.mouth)

    def activate(self):
        self.ui.showEyeCombo.setCurrentIndex(0)
        self.ui.showMouthCombo.setCurrentIndex(0)
        index = self.ui.modeCombo.findData('show')
        if self.ui.modeCombo.currentIndex() != index:
            self.ui.modeCombo.setCurrentIndex(index)
        elif self.window.runtime.mode != 'show':
            self.window.change_mode()
