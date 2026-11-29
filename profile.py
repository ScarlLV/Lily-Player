"""Локальный профиль: имя, дата регистрации, закреплённые трек и плейлист."""
import json
import time
from datetime import date
from pathlib import Path

from PySide6.QtCore import Property, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QImageReader

from .library import data_dir


class Profile(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._file = data_dir() / "profile.json"
        self._data = {"name": "", "since": "", "track": "", "playlist": "",
                      "avatar": "", "cover": 0}
        try:
            self._data.update(json.loads(self._file.read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError) as error:
            print(f"Профиль не загружен: {error}")

    @Property("QVariantMap", notify=changed)
    def data(self):
        return self._data

    def _set(self, **values):
        self._data = self._data | values
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(json.dumps(self._data, ensure_ascii=False), encoding="utf-8")
        except OSError as error:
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
