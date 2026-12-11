"""Все данные Lily в одном файле lily.db (SQLite): библиотека, плейлисты, настройки,
статистика, профиль. Файл можно просто копировать на другой компьютер."""
import json
import shutil
import sqlite3
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QStandardPaths, QUrl, Slot

DEFAULTS = {
    "volume": 0.7, "gardenMinutes": 2, "language": "en", "hotkeys": "{}",
    "vinyl": False, "lily": False,
    "closeToTray": True, "startInTray": False, "trayNotify": False,
    "trayClick": 0,          # 0 мини-плеер, 1 окно, 2 пауза
    "miniAutoHide": True, "sortMode": 0,
    "widget": False, "widgetTop": False, "widgetX": -1, "widgetY": -1,
}
OLD_JSON = ("library", "stats", "profile", "resume")


def data_dir() -> Path:
    return Path(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppDataLocation))


def db_path() -> Path:
    return data_dir() / "lily.db"


def is_lily_db(path) -> bool:
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            con.execute("SELECT count(*) FROM tracks").fetchone()
            con.execute("SELECT count(*) FROM kv").fetchone()
            return con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except sqlite3.Error:
        return False


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._open()
        except sqlite3.DatabaseError as error:   # файл побит: откладываем, начинаем заново
            print(f"База не открылась ({error}), старая сохранена как .bad")
            self.db.close()
            path.replace(path.with_suffix(".bad"))
            self._open()
        self._migrate()
        self._follow_data_dir()
        if not self.get("tray_default"):   # 0.3.3: крестик по умолчанию уводит в трей
            saved = self.get("prefs")
            if isinstance(saved, dict):
                saved["closeToTray"] = True
                self.put("prefs", saved)
            self.put("tray_default", True)

    def _open(self):
        self.db = sqlite3.connect(self.path)
        # без WAL: так база остаётся одним файлом
        self.db.execute("PRAGMA journal_mode=DELETE")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tracks (pos INTEGER, path TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS playlists (pos INTEGER, name TEXT, paths TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS folders (pos INTEGER, path TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS lyrics (path TEXT PRIMARY KEY, stamp REAL, text TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS removed (path TEXT PRIMARY KEY);
        """)

    # --- простые значения
    def get(self, key, default=None):
        row = self.db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        try:
            return json.loads(row[0]) if row else default
        except ValueError:
            return default

    def put(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)",
                            (key, json.dumps(value, ensure_ascii=False)))

    # --- библиотека
    def load_library(self):
        rows = self.db.execute("SELECT data FROM tracks ORDER BY pos").fetchall()
        lists = self.db.execute("SELECT name, paths FROM playlists ORDER BY pos").fetchall()
        return {
            "tracks": [json.loads(r[0]) for r in rows],
            "playlists": [{"name": n, "paths": json.loads(p)} for n, p in lists],
            "folders": [r[0] for r in self.db.execute("SELECT path FROM folders ORDER BY pos")],
            "removed": [r[0] for r in self.db.execute("SELECT path FROM removed")],
        }

    def save_library(self, tracks, playlists, folders, removed):
        dump = lambda v: json.dumps(v, ensure_ascii=False)
        with self.db:   # одна транзакция: либо всё, либо ничего
            for table in ("tracks", "playlists", "folders", "removed"):
                self.db.execute(f"DELETE FROM {table}")
            self.db.executemany("INSERT OR REPLACE INTO tracks VALUES (?, ?, ?)",
                                [(i, t["path"], dump(t)) for i, t in enumerate(tracks)])
            self.db.executemany("INSERT INTO playlists VALUES (?, ?, ?)",
                                [(i, p["name"], dump(p["paths"])) for i, p in enumerate(playlists)])
            self.db.executemany("INSERT OR REPLACE INTO folders VALUES (?, ?)", list(enumerate(folders)))
            self.db.executemany("INSERT OR REPLACE INTO removed VALUES (?)", [(p,) for p in removed])

    def load_lyrics(self):
        return {p: (s, t) for p, s, t in self.db.execute("SELECT path, stamp, text FROM lyrics")}

    def save_lyrics(self, found):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO lyrics VALUES (?, ?, ?)",
                                [(p, s, t) for p, (s, t) in found.items()])

    def copy_to(self, target) -> None:
        """Целостная копия, даже если база сейчас открыта."""
        out = sqlite3.connect(target)
        try:
            self.db.backup(out)
        finally:
            out.close()

    # --- переезд со старых версий (json + реестр)
    def _migrate(self):
        if self.get("migrated"):
            return
        folder = self.path.parent
        try:
            lib = folder / "library.json"
            if lib.is_file():
                data = json.loads(lib.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    data = {"tracks": data}
                self.save_library(data.get("tracks", []), data.get("playlists", []),
                                  data.get("folders", []), data.get("removed", []))
            for name in OLD_JSON[1:]:
                f = folder / f"{name}.json"
                if f.is_file():
                    self.put(name, json.loads(f.read_text(encoding="utf-8")))
            store = QSettings()
            prefs = {}
            for key, default in DEFAULTS.items():
                if store.contains(key):
                    prefs[key] = _cast(store.value(key), default)
            if prefs and self.get("prefs") is None:
                self.put("prefs", prefs)
            old = folder / "old_json"
            for name in OLD_JSON:
                f = folder / f"{name}.json"
                if f.is_file():
                    old.mkdir(exist_ok=True)
                    shutil.move(f, old / f.name)
            self.put("migrated", True)
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"Перенос старых данных не удался: {error}")   # json остаются на месте

    def _follow_data_dir(self):
        """База с другого компьютера: пути к обложкам и аватарке переписываем."""
        here = QUrl.fromLocalFile(str(self.path.parent)).toString()
        there = self.get("data_url")
        if there and there != here:
            with self.db:
                self.db.execute("UPDATE tracks SET data = REPLACE(data, ?, ?)", (there, here))
            profile = self.get("profile")
            if isinstance(profile, dict) and isinstance(profile.get("avatar"), str):
                profile["avatar"] = profile["avatar"].replace(there, here)
                self.put("profile", profile)
        if there != here:
            self.put("data_url", here)


def _cast(value, default):
    try:
        if isinstance(default, bool):
            return value if isinstance(value, bool) else str(value).lower() == "true"
        return type(default)(value)
    except (TypeError, ValueError):
        return default


_store: Store | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = Store(db_path())
    return _store


class Prefs(QObject):
    """Настройки интерфейса: лежат в той же базе."""

    @Slot(result="QVariantMap")
    def all(self):
        saved = store().get("prefs", {}) or {}
        return {k: _cast(saved[k], d) if k in saved else d for k, d in DEFAULTS.items()}

    @Slot("QVariantMap")
    def save(self, values):
        saved = store().get("prefs", {}) or {}
        saved.update({k: _cast(v, DEFAULTS[k]) for k, v in values.items() if k in DEFAULTS})
        store().put("prefs", saved)
