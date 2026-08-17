from __future__ import annotations

import json
import gc
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.paths import BACKUPS_DIR, CONFIG_DIR, DATA_DIR, ROOT_DIR


BACKUP_FORMAT = 'yumiko-backup-v1'


@dataclass(frozen=True)
class BackupResult:
    backup_path: Path
    created_at: str
    file_count: int
    size_bytes: int


@dataclass(frozen=True)
class RestoreResult:
    source_path: Path
    safety_backup: Path
    restored_items: tuple[str, ...]


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')


class BackupService:
    def __init__(
        self,
        root_dir: Path = ROOT_DIR,
        config_dir: Path = CONFIG_DIR,
        data_dir: Path = DATA_DIR,
        backups_dir: Path = BACKUPS_DIR,
    ) -> None:
        self.root_dir = Path(root_dir)
        self.config_dir = Path(config_dir)
        self.data_dir = Path(data_dir)
        self.backups_dir = Path(backups_dir)
        self.backups_dir.mkdir(parents=True, exist_ok=True)

    def create_backup(
        self,
        destination: Path | None = None,
        label: str = 'manual',
    ) -> BackupResult:
        created_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        if destination is None:
            destination = self.backups_dir / f'Yumiko_backup_{utc_stamp()}_{label}.zip'
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix='yumiko_backup_') as temp_name:
            stage = Path(temp_name)
            copied: list[str] = []

            if self.config_dir.exists():
                self._copy_tree_consistent(
                    self.config_dir,
                    stage / 'config',
                    copied,
                    archive_prefix=Path('config'),
                )
            if self.data_dir.exists():
                self._copy_tree_consistent(
                    self.data_dir,
                    stage / 'data',
                    copied,
                    archive_prefix=Path('data'),
                )

            manifest = {
                'format': BACKUP_FORMAT,
                'created_at': created_at,
                'label': label,
                'app': 'Yumiko',
                'contains': copied,
                'note': 'Ollama models and application code are intentionally excluded.',
            }
            (stage / 'manifest.json').write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )

            temp_zip = destination.with_suffix(destination.suffix + '.tmp')
            temp_zip.unlink(missing_ok=True)
            with zipfile.ZipFile(temp_zip, 'w', zipfile.ZIP_DEFLATED) as archive:
                for path in sorted(stage.rglob('*')):
                    if path.is_file():
                        archive.write(path, path.relative_to(stage))
            with zipfile.ZipFile(temp_zip, 'r') as archive:
                damaged = archive.testzip()
                if damaged:
                    raise RuntimeError(f'Backup повреждён при создании: {damaged}')
            temp_zip.replace(destination)

        return BackupResult(
            backup_path=destination,
            created_at=created_at,
            file_count=len(copied),
            size_bytes=destination.stat().st_size,
        )

    def validate_backup(self, backup_path: Path) -> dict[str, object]:
        source = Path(backup_path)
        if not source.is_file():
            raise FileNotFoundError(f'Backup не найден: {source}')

        with zipfile.ZipFile(source, 'r') as archive:
            damaged = archive.testzip()
            if damaged:
                raise RuntimeError(f'Архив повреждён: {damaged}')

            names = archive.namelist()
            for name in names:
                path = Path(name)
                if path.is_absolute() or '..' in path.parts:
                    raise RuntimeError('Backup содержит небезопасный путь.')
                if path.parts and path.parts[0] not in {'manifest.json', 'config', 'data'}:
                    raise RuntimeError(f'Неизвестный раздел backup: {path.parts[0]}')

            try:
                manifest = json.loads(archive.read('manifest.json').decode('utf-8'))
            except KeyError as exc:
                raise RuntimeError('В backup отсутствует manifest.json.') from exc
            except json.JSONDecodeError as exc:
                raise RuntimeError('manifest.json повреждён.') from exc

        if manifest.get('format') != BACKUP_FORMAT:
            raise RuntimeError('Это не поддерживаемый backup Юмико.')
        return manifest

    def restore_backup(self, backup_path: Path) -> RestoreResult:
        source = Path(backup_path)
        self.validate_backup(source)
        safety = self.create_backup(label='before_restore').backup_path

        with tempfile.TemporaryDirectory(prefix='yumiko_restore_') as temp_name:
            stage = Path(temp_name)
            with zipfile.ZipFile(source, 'r') as archive:
                archive.extractall(stage)

            restored: list[str] = []
            staged_config = stage / 'config'
            staged_data = stage / 'data'

            try:
                if staged_config.exists():
                    self._replace_directory(staged_config, self.config_dir)
                    restored.append('config')
                if staged_data.exists():
                    self._replace_directory(staged_data, self.data_dir)
                    restored.append('data')
            except Exception:
                self._restore_without_safety_backup(safety)
                raise

        return RestoreResult(
            source_path=source,
            safety_backup=safety,
            restored_items=tuple(restored),
        )

    def list_backups(self) -> list[Path]:
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        return sorted(
            self.backups_dir.glob('*.zip'),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )

    def _restore_without_safety_backup(self, backup_path: Path) -> None:
        with tempfile.TemporaryDirectory(prefix='yumiko_rollback_') as temp_name:
            stage = Path(temp_name)
            with zipfile.ZipFile(backup_path, 'r') as archive:
                archive.extractall(stage)
            if (stage / 'config').exists():
                self._replace_directory(stage / 'config', self.config_dir)
            if (stage / 'data').exists():
                self._replace_directory(stage / 'data', self.data_dir)

    @staticmethod
    def _replace_directory(source: Path, target: Path) -> None:
        temporary_target = target.with_name(target.name + '.restore_tmp')
        shutil.rmtree(temporary_target, ignore_errors=True)
        shutil.copytree(source, temporary_target)
        if not target.exists():
            shutil.move(str(temporary_target), str(target))
            return

        gc.collect()
        for path in sorted(temporary_target.rglob('*')):
            relative = path.relative_to(temporary_target)
            destination = target / relative
            if path.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix.casefold() in {'.db', '.sqlite', '.sqlite3'}:
                BackupService._copy_sqlite(path, destination)
            else:
                shutil.copy2(path, destination)
        shutil.rmtree(temporary_target, ignore_errors=True)

    def _copy_tree_consistent(
        self,
        source: Path,
        target: Path,
        copied: list[str],
        archive_prefix: Path,
    ) -> None:
        for path in sorted(source.rglob('*')):
            relative = path.relative_to(source)
            if '__pycache__' in relative.parts or path.suffix == '.pyc':
                continue
            destination = target / relative
            if path.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix.casefold() in {'.db', '.sqlite', '.sqlite3'}:
                self._copy_sqlite(path, destination)
            else:
                shutil.copy2(path, destination)
            copied.append(str(archive_prefix / relative).replace('\\', '/'))

    @staticmethod
    def _copy_sqlite(source: Path, destination: Path) -> None:
        source_connection = sqlite3.connect(str(source))
        try:
            destination_connection = sqlite3.connect(destination)
            try:
                source_connection.backup(destination_connection)
            finally:
                destination_connection.close()
        finally:
            source_connection.close()
