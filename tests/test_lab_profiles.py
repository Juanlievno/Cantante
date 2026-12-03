import unittest
from unittest.mock import patch
from tests import test_qt_integration as qt
from cantante.desktop.profiles import Profiles
from cantante.desktop.project import read_json, write_json


class ProfileIntegrity(unittest.TestCase):
    setUp = qt.QtIntegrationTests.setUp
    tearDown = qt.QtIntegrationTests.tearDown

    def test_invalid_profile_does_not_replace_working_settings(self):
        profiles = Profiles(self.project)
        identity = profiles.save('Ensayo')
        profiles.data['profiles'][identity]['settings']['active_character'] = '../../outside'
        write_json(profiles.path, profiles.data)
        before = self.project.settings_path.read_bytes()
        with self.assertRaises(ValueError):
            profiles.load(identity)
        self.assertEqual(self.project.settings_path.read_bytes(), before)

    def test_failed_load_rolls_back_all_working_files(self):
        profiles = Profiles(self.project)
        identity = profiles.save('Ensayo')
        self.project.settings['show_sensitivity'] = 9.5
        self.project.save_settings()
        paths = [self.project.settings_path, self.project.character_path,
                 self.project.show.path, self.root/'config/midi-map.json', profiles.path]
        before = {p: p.read_bytes() if p.exists() else None for p in paths}
        def fail_show(path, value):
            if path == self.project.show.path:
                raise OSError('disco de prueba')
            write_json(path, value)
        with patch('cantante.desktop.profiles.write_json', side_effect=fail_show):
            with self.assertRaises(OSError):
                profiles.load(identity)
        self.assertEqual({p: p.read_bytes() if p.exists() else None for p in paths}, before)

    def test_delete_updates_saved_profiles_without_resurrecting_reference(self):
        profiles = Profiles(self.project)
        identity = profiles.save('Ensayo')
        asset = next(iter(self.project.character['mouths'].values()))
        self.assertTrue(any('Ensayo' in ref for ref in self.project.references(asset)))
        self.project.delete_asset(asset, detach=True)
        profiles.load(identity)  # Existing profile object must read the updated file.
        self.assertNotIn(asset, self.project.character['mouths'].values())
        profiles.save('Segundo ensayo')
        Profiles(self.project).load(identity)
        self.assertNotIn(asset, self.project.character['mouths'].values())
