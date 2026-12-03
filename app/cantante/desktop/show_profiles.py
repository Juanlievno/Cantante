"""SHOW appearances are separate from conversation and share only image files."""
from copy import deepcopy
import uuid

from .project import CATEGORIES, SLOTS, read_json, write_json, valid_slot, state_assets, detach_state


class ShowProfiles:
    def __init__(self, project):
        self.project = project
        self.path = project.root / 'config/show-characters.json'
        payload = read_json(self.path, None)
        if payload is None:
            initial = deepcopy(project.character)
            initial['id'] = 'show-default'
            initial['name'] = initial['name'] + ' · SHOW'
            self.profiles = {initial['id']: initial}
            self.active_id = initial['id']
            self.save()
        else:
            self.profiles = payload['profiles']
            self.active_id = payload['active_id']
            if not self.profiles or self.active_id not in self.profiles:
                raise ValueError('La configuración de personajes SHOW es inválida')

    @property
    def character(self):
        return self.profiles[self.active_id]

    def save(self):
        write_json(self.path, {'version': 1, 'active_id': self.active_id, 'profiles': self.profiles})

    def change(self, operation):
        previous = deepcopy(self.profiles), self.active_id
        try:
            result = operation()
            self.save()
            return result
        except Exception:
            self.profiles, self.active_id = previous
            raise

    def select(self, profile_id):
        if profile_id not in self.profiles:
            raise ValueError('Personaje SHOW desconocido')
        self.change(lambda: setattr(self, 'active_id', profile_id))

    def duplicate(self, name):
        name = self._name(name)
        def operation():
            profile = deepcopy(self.character)
            profile['id'] = 'show-' + uuid.uuid4().hex[:12]
            profile['name'] = name
            self.profiles[profile['id']] = profile
            self.active_id = profile['id']
            return self.active_id
        return self.change(operation)

    def rename(self, name):
        name = self._name(name)
        self.change(lambda: self.character.update(name=name))

    def remove(self, profile_id):
        if len(self.profiles) == 1:
            raise ValueError('Conserva al menos un personaje SHOW')
        if profile_id not in self.profiles:
            raise ValueError('Personaje SHOW desconocido')
        def operation():
            self.profiles.pop(profile_id)
            if self.active_id == profile_id:
                self.active_id = next(iter(self.profiles))
        self.change(operation)

    def _name(self, name):
        name = name.strip()
        if not name:
            raise ValueError('Escribe un nombre para el personaje SHOW')
        return name

    def assigned(self, category, slot):
        if category in ('bases', 'backgrounds'):
            return self.character.get('base_asset' if category == 'bases' else 'background_asset')
        return self.character[category].get(slot)

    def assign(self, category, slot, asset_id):
        if not valid_slot(category, slot):
            raise ValueError('Capa SHOW desconocida')
        if asset_id is not None and self.project.records[asset_id]['category'] != category:
            raise ValueError('La imagen no corresponde a esta capa')
        def operation():
            if category in ('bases', 'backgrounds'):
                self.character['base_asset' if category == 'bases' else 'background_asset'] = asset_id
            elif asset_id is None:
                self.character[category].pop(slot, None)
            else:
                self.character[category][slot] = asset_id
        self.change(operation)

    def references(self, asset_id):
        result = []
        for profile in self.profiles.values():
            prefix = f'SHOW / {profile["name"]}'
            for field in ('base_asset', 'background_asset'):
                if profile.get(field) == asset_id:
                    result.append(f'{prefix} / {field}')
            for category in ('eyes', 'mouths'):
                result.extend(f'{prefix} / {CATEGORIES[category]} / {slot}'
                              for slot, value in profile[category].items() if value == asset_id)
            for name, state in profile.get('states', {}).items():
                result.extend(f'{prefix} / estado {name} / {field}' for field, value in state_assets(state)
                              if value == asset_id)
        return result

    def detach(self, asset_id):
        for profile in self.profiles.values():
            for field in ('base_asset', 'background_asset'):
                if profile.get(field) == asset_id:
                    profile[field] = None
            for category in ('eyes', 'mouths'):
                profile[category] = {k: v for k, v in profile[category].items() if v != asset_id}
            for state in profile.get('states', {}).values():
                detach_state(state, asset_id)
