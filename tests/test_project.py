import json
from pathlib import Path
import tempfile
import unittest

from PySide6.QtGui import QColor, QImage
from cantante.desktop.project import Project


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'assets/library').mkdir(parents=True)
        (self.root / 'characters/cantante').mkdir(parents=True)
        (self.root / 'config').mkdir()
        (self.root / 'assets/library/library.json').write_text('{"assets": []}')
        self.character = {'id': 'cantante', 'name': 'Cantante', 'base_asset': None,
                          'background_asset': None, 'eyes': {}, 'mouths': {}, 'states': {}, 'show_levels': []}
        (self.root / 'characters/cantante/character.json').write_text(json.dumps(self.character))
        self.project = Project(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def png(self, name='source.png', width=320, alpha=True):
        image = QImage(width, 180, QImage.Format.Format_ARGB32 if alpha else QImage.Format.Format_RGB32)
        image.fill(QColor(10, 200, 80, 120))
        path = self.root / name
        self.assertTrue(image.save(str(path)))
        return path

    def test_import_assign_restart_and_delete_without_touching_source(self):
        source = self.png()
        original = source.read_bytes()
        record = self.project.import_png(source, 'mouths')
        self.project.assign('mouths', 'closed', record['id'])
        project = Project(self.root)
        self.assertEqual(project.character['mouths']['closed'], record['id'])
        with self.assertRaisesRegex(ValueError, 'uso'):
            project.delete_asset(record['id'])
        project.delete_asset(record['id'], detach=True)
        restarted = Project(self.root)
        self.assertEqual(restarted.records, {})
        self.assertNotIn('closed', restarted.character['mouths'])
        self.assertEqual(source.read_bytes(), original)

    def test_state_references_are_detached_too(self):
        record = self.project.import_png(self.png(), 'eyes')
        self.project.character['states']['singing'] = {'eyes_asset': record['id'], 'mouth_mode': 'audio'}
        self.project.save_character()
        self.project.delete_asset(record['id'], detach=True)
        self.assertIsNone(Project(self.root).character['states']['singing']['eyes_asset'])

    def test_duplicate_pixels_do_not_create_a_second_asset(self):
        source = self.png()
        first = self.project.import_png(source, 'eyes')
        second = self.project.import_png(source, 'eyes')
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(len(self.project.records), 1)

    def test_bad_png_wrong_size_and_opaque_layers_are_rejected(self):
        bad = self.root / 'bad.png'
        bad.write_bytes(b'not an image')
        for path in [bad, self.png('size.png', width=100), self.png('opaque.png', alpha=False)]:
            with self.assertRaises(ValueError):
                self.project.import_png(path, 'eyes')
        self.assertEqual(self.project.records, {})

    def test_registry_cannot_escape_asset_folder(self):
        self.project.records['escape'] = {'id': 'escape', 'category': 'eyes', 'path': '../external.png', 'label': 'escape'}
        with self.assertRaises(ValueError):
            self.project.asset_path('escape')

    def test_assignment_rejects_wrong_category(self):
        record = self.project.import_png(self.png(), 'mouths')
        with self.assertRaises(ValueError):
            self.project.assign('eyes', 'center', record['id'])


if __name__ == '__main__':
    unittest.main()
