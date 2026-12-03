"""Explicit named snapshots; live controls never write these files."""
from copy import deepcopy
import uuid
from .project import read_json, write_json, Project


class Profiles:
    def __init__(self, project):
        self.project = project
        self.path = project.root / 'config/profiles.json'
        self.data = read_json(self.path, {'profiles':{}, 'selected':None})

    def save(self, name, identity=None):
        if not name.strip():
            raise ValueError('Escribe un nombre para el perfil.')
        p = self.project
        self.data = read_json(self.path, {'profiles':{}, 'selected':None})
        identity = identity or uuid.uuid4().hex
        self.data['profiles'][identity] = deepcopy(dict(
            name=name.strip(), settings=p.settings, character=p.character,
            show=read_json(p.show.path, {}), midi=read_json(p.root/'config/midi-map.json', {'mappings':[]})))
        self.data['selected'] = identity
        write_json(self.path,self.data)
        return identity

    def load(self, identity):
        self.data = read_json(self.path, {'profiles':{}, 'selected':None})
        value = deepcopy(self.data['profiles'][identity])
        p = self.project
        target = (p.root/'characters'/value['settings'].get('active_character',p.character['id'])/'character.json').resolve()
        if not target.is_relative_to(p.root/'characters'):
            raise ValueError('Perfil con ruta de personaje inválida.')
        # Validate references before replacing editable working data.
        from .project import state_assets
        referenced = []
        for character in [value['character'], *value['show'].get('profiles',{}).values()]:
            referenced.extend(state_assets(character))
            for state in character.get('states',{}).values():
                referenced.extend(state_assets(state))
        for _, asset in referenced:
            if asset and asset not in p.records:
                raise ValueError('Este perfil referencia una imagen eliminada: ' + asset)
        next_data = deepcopy(self.data)
        next_data['selected'] = identity
        replacements = {p.settings_path:value['settings'], target:value['character'],
            p.show.path:value['show'], p.root/'config/midi-map.json':value['midi'], self.path:next_data}
        previous = {path:path.read_bytes() if path.exists() else None for path in replacements}
        try:
            for path, content in replacements.items():
                write_json(path, content)
            fresh = Project(p.root)
        except Exception:
            for path, content in previous.items():
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(content)
            raise
        p.__dict__.update(fresh.__dict__)
        p.show.project = p
        self.data = next_data

    def references(self, asset_id):
        from .project import state_assets
        refs = []
        for value in self.data['profiles'].values():
            for character in [value['character'], *value['show'].get('profiles',{}).values()]:
                for state in [character, *character.get('states',{}).values()]:
                    if any(asset == asset_id for _,asset in state_assets(state)):
                        refs.append('Perfil guardado: ' + value['name'])
                        break
        return list(dict.fromkeys(refs))

    def detach_asset(self, asset_id):
        from .project import detach_state
        if not self.references(asset_id):
            return
        for value in self.data['profiles'].values():
            for character in [value['character'], *value['show'].get('profiles',{}).values()]:
                detach_state(character,asset_id)
                for state in character.get('states',{}).values():
                    detach_state(state,asset_id)
        write_json(self.path,self.data)
