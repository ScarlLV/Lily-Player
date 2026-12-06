"""Локальный профиль: имя, дата регистрации, закреплённые трек и плейлист."""
import sqlite3
import time
from datetime import date
from pathlib import Path

from PySide6.QtCore import Property, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QImageReader

from .db import data_dir, store


class Profile(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._data = {"name": "", "since": "", "track": "", "playlist": "",
                      "avatar": "", "cover": 0}
        saved = store().get("profile", {})
        if isinstance(saved, dict):
            self._data.update(saved)
        avatar = self._data["avatar"]   # после переноса базы файла аватарки может не быть
        if avatar and not Path(QUrl(avatar).toLocalFile()).is_file():
            self._data["avatar"] = ""

    @Property("QVariantMap", notify=changed)
    def data(self):
        return self._data

    def _set(self, **values):
        self._data = self._data | values
        try:
            store().put("profile", self._data)
        except sqlite3.Error as error:
            print(f"Профиль не сохранён: {error}")
        self.changed.emit()

    @Slot(str)
    def setName(self, name):
        name = name.strip()[:24]
        if name:
            self._set(name=name, since=self._data["since"] or date.today().isoformat())

    @Slot(QUrl, result=bool)
    def setAvatar(self, url):
        """Копируем уменьшенную картинку к себе: оригинал можно удалить."""
        reader = QImageReader(url.toLocalFile())
        reader.setAutoTransform(True)   # учитываем поворот фото с телефона
        image = reader.read()
        if image.isNull():
            return False
        image = image.scaled(512, 512, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                             Qt.TransformationMode.SmoothTransformation)
        target = data_dir() / f"avatar_{time.time_ns()}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not image.save(str(target)):
            return False
        self._drop_avatar()
        self._set(avatar=QUrl.fromLocalFile(str(target)).toString())
        return True

    def _drop_avatar(self):
        old = Path(QUrl(self._data["avatar"]).toLocalFile())
        # удаляем только свою копию, а не произвольный файл из данных
        if self._data["avatar"] and old.parent == data_dir() and old.name.startswith("avatar_"):
            old.unlink(missing_ok=True)

    @Slot()
    def removeAvatar(self):
        self._drop_avatar()
        self._set(avatar="")

    @Slot(int)
    def setCover(self, index):
        self._set(cover=max(0, min(2, index)))

    @Slot(str)
    def pinTrack(self, path):
        self._set(track=path)

    @Slot(str)
    def pinPlaylist(self, name):
        self._set(playlist=name)
