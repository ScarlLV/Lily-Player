"""Резервная копия данных Lily в один zip. Музыка и .lrc в копию не входят."""
import json
import re
import shutil
import zipfile
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QUrl, Slot

from .library import data_dir

ALLOWED = re.compile(r"(library|stats|profile)\.json|covers/[0-9a-f]{40}|avatar_\d+\.png")
SETTINGS = ("volume", "gardenMinutes", "language", "hotkeys", "vinyl", "lily", "closeToTray")


def _url(folder: Path) -> str:
    return QUrl.fromLocalFile(str(folder)).toString()


class Backup(QObject):
    def __init__(self, flush=lambda: None):
        super().__init__()
        self._flush = flush   # дописать на диск то, что ещё в памяти

    @Slot(QUrl, result=bool)
    def save(self, url):
        self._flush()
        source = data_dir()
        store = QSettings()
        manifest = {"app": "Lily", "data": _url(source),
                    "settings": {k: store.value(k) for k in SETTINGS if store.contains(k)}}
        try:
            with zipfile.ZipFile(url.toLocalFile(), "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("lily.json", json.dumps(manifest, ensure_ascii=False))
                for item in source.rglob("*"):
                    name = item.relative_to(source).as_posix()
                    if item.is_file() and ALLOWED.fullmatch(name):
                        archive.write(item, name)
            return True
        except (OSError, ValueError) as error:
            print(f"Копия не сохранена: {error}")
            return False

    @Slot(QUrl, result=bool)
    def prepareRestore(self, url):
        """Складываем копию в сторону; применится при следующем запуске."""
        pending = data_dir() / "pending_restore"
        try:
            shutil.rmtree(pending, ignore_errors=True)
            with zipfile.ZipFile(url.toLocalFile()) as archive:
                manifest = json.loads(archive.read("lily.json"))
                if manifest.get("app") != "Lily":
                    return False
                # берём только свои файлы: чужие пути из архива не пройдут
                names = [n for n in archive.namelist() if ALLOWED.fullmatch(n)]
                for name in names:
                    data = archive.read(name)
                    if name.endswith(".json"):
                        json.loads(data)
                    target = pending / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                pending.mkdir(parents=True, exist_ok=True)
                (pending / "lily.json").write_text(json.dumps(manifest), encoding="utf-8")
            return True
        except Exception as error:
            print(f"Копия не открылась: {error}")
            shutil.rmtree(pending, ignore_errors=True)
            return False


def apply_pending():
    """Вызывается до загрузки библиотеки. Прежние данные уходят в before_restore."""
    target = data_dir()
    pending = target / "pending_restore"
    if not (pending / "lily.json").is_file():
        return
    try:
        manifest = json.loads((pending / "lily.json").read_text(encoding="utf-8"))
        old = target / "before_restore"
        shutil.rmtree(old, ignore_errors=True)
        old.mkdir(parents=True)
        for name in ("library.json", "stats.json", "profile.json", "resume.json"):
            if (target / name).is_file():
                shutil.move(target / name, old / name)
        for item in pending.rglob("*"):
            name = item.relative_to(pending).as_posix()
            if item.is_file() and ALLOWED.fullmatch(name):
                destination = target / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                if name.endswith(".json"):   # другой компьютер — другие пути к обложкам
                    text = item.read_text(encoding="utf-8")
                    destination.write_text(
                        text.replace(manifest.get("data") or "\0", _url(target)), encoding="utf-8")
                else:
                    shutil.copyfile(item, destination)
        store = QSettings()
        for key, value in manifest.get("settings", {}).items():
            if key in SETTINGS:
                store.setValue(key, value)
        shutil.rmtree(pending)
    except (OSError, ValueError) as error:
        print(f"Восстановление не удалось: {error}")
