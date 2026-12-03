"""Contract for the independent SHOW character store."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from PySide6.QtGui import QImage, QColor
from cantante.desktop.project import Project


class ShowCharacterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'characters/cantante').mkdir(parents=True)
        char = {'id': 'cantante', 'name': 'Cintia', 'base_asset': None, 'background_asset': None,
                'eyes': {}, 'mouths': {}, 'states': {}, 'default_state': None}
        (self.root / 'characters/cantante/character.json').write_text(json.dumps(char))
        self.project = Project(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def asset(self):
        image = QImage(320, 180, QImage.Format.Format_ARGB32)
        image.fill(QColor(80, 150, 220, 140))
        path = self.root / 'new.png'
        image.save(str(path))
        return self.project.import_png(path, 'mouths')['id']

    def test_edit_show_does_not_change_conversation_and_survives_restart(self):
        before = self.project.character_path.read_bytes()
        asset_id = self.asset()
        self.project.show.assign('mouths', 'open', asset_id)
        self.assertEqual(self.project.character_path.read_bytes(), before)
        reopened = Project(self.root)
        self.assertEqual(reopened.show.character['mouths']['open'], asset_id)
        self.assertNotIn('open', reopened.character['mouths'])

    def test_clone_rename_switch_delete_profiles_are_independent(self):
        original = self.project.show.active_id
        second = self.project.show.duplicate('Otro personaje')
        self.project.show.assign('mouths', 'open', self.asset())
        self.project.show.rename('Cantante azul')
        self.assertEqual(self.project.show.character['name'], 'Cantante azul')
        self.project.show.select(original)
        self.assertEqual(self.project.show.character['mouths'], {})
        self.project.show.remove(second)
        self.assertEqual(len(Project(self.root).show.profiles), 1)
        with self.assertRaises(ValueError):
            self.project.show.remove(original)

    def test_deleting_asset_checks_inactive_show_profiles_and_detaches_them(self):
        asset_id = self.asset()
        original = self.project.show.active_id
        other = self.project.show.duplicate('Otro')
        self.project.show.assign('mouths', 'closed', asset_id)
        self.project.show.select(original)
        self.assertTrue(any('SHOW' in ref and 'Otro' in ref for ref in self.project.references(asset_id)))
        with self.assertRaises(ValueError):
            self.project.delete_asset(asset_id)
        self.project.delete_asset(asset_id, detach=True)
        reopened = Project(self.root)
        self.assertNotIn('closed', reopened.show.profiles[other]['mouths'])
        self.assertNotIn(asset_id, reopened.records)

    def test_edit_conversation_does_not_change_initialized_show(self):
        original = deepcopy(self.project.show.character)
        self.project.assign('mouths', 'open', self.asset())
        self.assertEqual(Project(self.root).show.character, original)


if __name__ == '__main__':
    unittest.main()
