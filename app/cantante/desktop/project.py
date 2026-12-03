"""The editable project: local assets, character and settings; no UI state."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import uuid

from PySide6.QtGui import QImage

CATEGORIES = {'bases': 'Bases', 'eyes': 'Ojos', 'mouths': 'Bocas', 'backgrounds': 'Fondos'}
SLOTS = {'bases': ('base',), 'backgrounds': ('background',),
         'eyes': ('center', 'left', 'right', 'closed'), 'mouths': ('closed', 'base', 'open')}
LABELS = {'base': 'Media', 'background': 'Fondo', 'center': 'Centro', 'left': 'Izquierda',
          'right': 'Derecha', 'closed': 'Cerrada / cerrado', 'open': 'Abierta'}


def slots_for(character, category):
    return tuple(dict.fromkeys((*SLOTS[category], *character.get(category, {}))))


def valid_slot(category, slot):
    return (category in SLOTS and isinstance(slot, str) and bool(slot.strip()) and len(slot) <= 80
            and (category in ('eyes', 'mouths') or slot in SLOTS[category]))


def state_assets(state):
    for field, value in state.items():
        if field.endswith('_asset') and value:
            yield field, value
    for category in ('eyes', 'mouths'):
        yield from ((f'{category}/{slot}', asset) for slot, asset in state.get(category, {}).items())
    yield from ((f'volumen/{i}', row['asset']) for i, row in enumerate(state.get('mouth_levels', [])))


def detach_state(state, asset_id):
    for field in tuple(state):
        if field.endswith('_asset') and state[field] == asset_id:
            state[field] = None
    for category in ('eyes', 'mouths'):
        if category in state:
            state[category] = {slot: value for slot, value in state[category].items() if value != asset_id}
    if 'mouth_levels' in state:
        state['mouth_levels'] = [row for row in state['mouth_levels'] if row['asset'] != asset_id]


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return deepcopy(default)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


class Project:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.settings_path = self.root / 'config/user-settings.json'
        self.settings = read_json(self.settings_path, {})
        character_id = self.settings.get('active_character', 'cantante')
        self.character_path = (self.root / 'characters' / character_id / 'character.json').resolve()
        if not self.character_path.is_relative_to(self.root / 'characters'):
            raise ValueError('Ruta de personaje fuera del proyecto')
        self.character = read_json(self.character_path, None)
        if self.character is None:
            raise ValueError('No existe el personaje configurado')
        self.registry = self.root / 'assets/library/library.json'
        self.records = {record['id']: record for record in read_json(self.registry, {'assets': []})['assets']}
        self._images = {}
        self.canvas = (320, 180)
        if self.character.get('base_asset'):
            image = QImage(str(self.asset_path(self.character['base_asset'])))
            if image.isNull():
                raise ValueError('No se puede leer la base del personaje')
            self.canvas = (image.width(), image.height())
        from .show_profiles import ShowProfiles
        self.show = ShowProfiles(self)

    def asset_path(self, asset_id):
        assets = (self.root / 'assets').resolve()
        path = (assets / self.records[asset_id]['path']).resolve()
        if not path.is_relative_to(assets):
            raise ValueError('La imagen debe estar dentro de assets')
        return path

    def save_character(self):
        write_json(self.character_path, self.character)

    def image(self, asset_id):
        if asset_id not in self._images:
            self._images[asset_id] = QImage(str(self.asset_path(asset_id)))
        return self._images[asset_id]

    def save_settings(self):
        write_json(self.settings_path, self.settings)

    def save_registry(self):
        write_json(self.registry, {'assets': list(self.records.values())})

    def import_png(self, source, category):
        source = Path(source)
        if category not in CATEGORIES:
            raise ValueError('Categoría desconocida')
        if source.suffix.lower() != '.png':
            raise ValueError('Selecciona una imagen PNG')
        with source.open('rb') as stream:
            if stream.read(8) != b'\x89PNG\r\n\x1a\n':
                raise ValueError('El archivo no contiene una imagen PNG')
        image = QImage(str(source))
        if image.isNull():
            raise ValueError('No se puede abrir el PNG; puede estar dañado')
        if (image.width(), image.height()) != self.canvas:
            raise ValueError(f'El personaje necesita imágenes de {self.canvas[0]} × {self.canvas[1]} píxeles')
        if category != 'backgrounds' and not image.hasAlphaChannel():
            raise ValueError('Esta capa necesita un PNG con canal de transparencia')
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        for record in self.records.values():
            path = self.asset_path(record['id'])
            if record['category'] == category and path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                return record
        asset_id = f'{category}.{uuid.uuid4().hex[:12]}'
        record = {'id': asset_id, 'label': source.stem, 'category': category, 'path': f'library/{category}/{asset_id}.png'}
        destination = self.root / 'assets' / record['path']
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        self.records[asset_id] = record
        try:
            self.save_registry()
        except OSError:
            self.records.pop(asset_id)
            destination.unlink(missing_ok=True)
            raise
        return record

    def assigned(self, category, slot):
        if category in ('bases', 'backgrounds'):
            return self.character.get('base_asset' if category == 'bases' else 'background_asset')
        return self.character[category].get(slot)

    def assign(self, category, slot, asset_id):
        if not valid_slot(category, slot):
            raise ValueError('Capa desconocida')
        if asset_id is not None and self.records[asset_id]['category'] != category:
            raise ValueError('La categoría no coincide con la capa')
        original = deepcopy(self.character)
        if category in ('bases', 'backgrounds'):
            self.character['base_asset' if category == 'bases' else 'background_asset'] = asset_id
        elif asset_id is None:
            self.character[category].pop(slot, None)
        else:
            self.character[category][slot] = asset_id
        try:
            self.save_character()
        except OSError:
            self.character = original
            raise

    def references(self, asset_id):
        refs = []
        for category in SLOTS:
            for slot in slots_for(self.character, category):
                if self.assigned(category, slot) == asset_id:
                    refs.append(f'{CATEGORIES[category]} / {slot}')
        for name, state in self.character.get('states', {}).items():
            for field, value in state_assets(state):
                if value == asset_id:
                    refs.append(f'Estado {name} / {field}')
        from .profiles import Profiles
        return refs + self.show.references(asset_id) + Profiles(self).references(asset_id)

    def delete_asset(self, asset_id, *, detach=False):
        refs = self.references(asset_id)
        if refs and not detach:
            raise ValueError('Imagen en uso: ' + ', '.join(refs))
        path = self.asset_path(asset_id)
        original = deepcopy(self.character)
        original_show = deepcopy(self.show.profiles)
        from .profiles import Profiles
        profiles = Profiles(self)
        saved_profiles = profiles.path.read_bytes() if profiles.path.exists() else None
        record = self.records[asset_id]
        for field in ('base_asset', 'background_asset'):
            if self.character.get(field) == asset_id:
                self.character[field] = None
        for category in ('eyes', 'mouths'):
            self.character[category] = {k: v for k, v in self.character[category].items() if v != asset_id}
        for state in self.character.get('states', {}).values():
            detach_state(state, asset_id)
        try:
            profiles.detach_asset(asset_id)
            self.show.detach(asset_id)
            self.show.save()
            self.save_character()
            del self.records[asset_id]
            self.save_registry()
        except OSError:
            if saved_profiles is not None:
                profiles.path.write_bytes(saved_profiles)
            self.character = original
            self.records[asset_id] = record
            self.show.profiles = original_show
            self.show.save()
            self.save_character()
            raise
        # Remove only owned files after references and registry are persisted.
        # If physical removal fails, an unreferenced file remains, never a broken reference.
        if not any(self.asset_path(r['id']) == path for r in self.records.values()):
            path.unlink(missing_ok=True)
        self._images.pop(asset_id, None)
