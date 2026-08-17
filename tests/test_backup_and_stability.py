from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from services.backup_service import BackupService


class BackupServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.config = self.root / 'config'
        self.data = self.root / 'data'
        self.backups = self.root / 'backups'
        self.config.mkdir()
        (self.data / 'memory').mkdir(parents=True)
        (self.config / 'app_settings.json').write_text(
            json.dumps({'value': 'before'}),
            encoding='utf-8',
        )
        db = self.data / 'memory' / 'yumiko_memory.db'
        with sqlite3.connect(db) as connection:
            connection.execute('CREATE TABLE test(value TEXT)')
            connection.execute('INSERT INTO test(value) VALUES (?)', ('saved',))
        self.service = BackupService(
            root_dir=self.root,
            config_dir=self.config,
            data_dir=self.data,
            backups_dir=self.backups,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_backup_and_restore_round_trip(self) -> None:
        result = self.service.create_backup(label='test')
        self.assertTrue(result.backup_path.is_file())
        self.service.validate_backup(result.backup_path)

        (self.config / 'app_settings.json').write_text(
            json.dumps({'value': 'changed'}),
            encoding='utf-8',
        )
        with sqlite3.connect(self.data / 'memory' / 'yumiko_memory.db') as connection:
            connection.execute('UPDATE test SET value = ?', ('changed',))

        restored = self.service.restore_backup(result.backup_path)
        self.assertTrue(restored.safety_backup.is_file())
        value = json.loads((self.config / 'app_settings.json').read_text(encoding='utf-8'))
        self.assertEqual(value['value'], 'before')
        with sqlite3.connect(self.data / 'memory' / 'yumiko_memory.db') as connection:
            self.assertEqual(connection.execute('SELECT value FROM test').fetchone()[0], 'saved')

    def test_rejects_zip_slip(self) -> None:
        bad = self.root / 'bad.zip'
        with zipfile.ZipFile(bad, 'w') as archive:
            archive.writestr('../escape.txt', 'bad')
            archive.writestr('manifest.json', json.dumps({'format': 'yumiko-backup-v1'}))
        with self.assertRaises(RuntimeError):
            self.service.validate_backup(bad)


if __name__ == '__main__':
    unittest.main()
