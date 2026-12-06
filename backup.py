"""Резервная копия и перенос: один файл lily.db."""
import os
import shutil

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QDesktopServices

from .db import data_dir, db_path, is_lily_db, store


def _pending():
    return data_dir() / "pending_restore.db"


class Backup(QObject):
    def __init__(self, flush=lambda: None):
        super().__init__()
        self._flush = flush   # дописать то, что ещё в памяти

    @Slot(QUrl, result=bool)
    def save(self, url):
        self._flush()
        try:
            target = url.toLocalFile()
            if os.path.exists(target):
                os.remove(target)
            store().copy_to(target)
            return True
        except Exception as error:
            print(f"Копия не сохранена: {error}")
            return False

    @Slot(QUrl, result=bool)
    def prepareRestore(self, url):
        """Проверяем файл и кладём рядом; применится при следующем запуске."""
        source = url.toLocalFile()
        if not is_lily_db(source):
            return False
        try:
            shutil.copyfile(source, _pending())
            return True
        except OSError as error:
            print(f"Копия не открылась: {error}")
            return False

    @Slot()
    def openFolder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir())))

    @Slot(result=str)
    def dbFile(self):
        return str(db_path())


def apply_pending():
    """Вызывается до открытия базы. Прежняя база остаётся как before_restore.db."""
    pending = _pending()
    if not pending.is_file():
        return
    try:
        if db_path().is_file():
            shutil.move(db_path(), data_dir() / "before_restore.db")
        shutil.move(pending, db_path())
    except OSError as error:
        print(f"Восстановление не удалось: {error}")
