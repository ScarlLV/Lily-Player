"""Локальная библиотека: треки, обложки, тексты, избранное, плейлисты. Без сети."""
import base64
import hashlib
import json
import re
import time
from pathlib import Path

import sqlite3
import sys
import threading

from PySide6.QtCore import Property, QDir, QFileSystemWatcher, QObject, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from .db import data_dir, store

try:
    import mutagen
    from mutagen.flac import Picture
except ImportError:  # без mutagen берём названия из имён файлов
    mutagen = None

AUDIO = {".mp3", ".flac", ".ogg", ".wav", ".m4a", ".m4b", ".aac", ".opus"}
KINDS = ("music", "podcast", "book")   # музыка, подкаст, аудиокнига
STAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")




def embedded_picture(audio) -> bytes | None:
    if getattr(audio, "pictures", None):  # FLAC
        return audio.pictures[0].data
    tags = audio.tags
    if not tags:
        return None
    if hasattr(tags, "getall"):  # MP3, WAV (ID3)
        frames = tags.getall("APIC")
        return frames[0].data if frames else None
    if "covr" in tags:  # M4A
        return bytes(tags["covr"][0])
    if "metadata_block_picture" in tags:  # OGG, OPUS
        return Picture(base64.b64decode(tags["metadata_block_picture"][0])).data
    return None


def find_cover(path: Path, audio) -> str:
    try:
        data = embedded_picture(audio) if audio is not None else None
        if data:
            target = data_dir() / "covers" / hashlib.sha1(data).hexdigest()
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            return QUrl.fromLocalFile(str(target)).toString()
    except Exception as error:
        print(f"Не удалось достать обложку {path}: {error}")
    for name in ("cover.jpg", "cover.png", "folder.jpg"):
        if (path.parent / name).is_file():
            return QUrl.fromLocalFile(str(path.parent / name)).toString()
    return ""


def read_track(path: Path) -> dict:
    title, artist, seconds, audio = path.stem, "Неизвестный исполнитель", 0, None
    genre = ""
    if mutagen:
        try:
            easy = mutagen.File(path, easy=True)
            if easy is not None:
                tags = easy.tags or {}
                title = (tags.get("title") or [title])[0]
                artist = (tags.get("artist") or [artist])[0]
                seconds = int(getattr(easy.info, "length", 0))
                genre = str((tags.get("genre") or [""])[0]).lower()
            audio = mutagen.File(path)
            frames = audio.tags if audio is not None else None
            if hasattr(frames, "getall"):  # у WAV нет easy-тегов, читаем ID3
                title = frames["TIT2"].text[0] if "TIT2" in frames else title
                artist = frames["TPE1"].text[0] if "TPE1" in frames else artist
        except Exception as error:  # битый файл не должен ронять плеер
            print(f"Не удалось прочитать теги {path}: {error}")
    # речь определяем по расширению .m4b и жанру, остальное можно поменять в меню трека
    kind = "book" if path.suffix.lower() == ".m4b" or any(w in genre for w in ("audiobook", "audio book", "аудиокниг")) \
        else "podcast" if any(w in genre for w in ("podcast", "подкаст")) else "music"
    return {"path": str(path), "title": str(title), "artist": str(artist), "kind": kind,
            "duration": f"{seconds // 60}:{seconds % 60:02d}" if seconds else "",
            "cover": find_cover(path, audio), "favorite": False}


def _merge(old: dict, new: dict) -> dict:
    """Перечитанные теги, но избранное и выбранный тип остаются."""
    return new | {"favorite": old.get("favorite", False), "kind": old.get("kind", new["kind"])}


def parse_lyrics(text: str) -> list[dict]:
    """LRC с метками -> строки с временем в мс; обычный текст -> time = -1."""
    timed, plain = [], []
    for line in text.splitlines():
        stamps = STAMP.findall(line)
        words = STAMP.sub("", line).strip()
        for minutes, secs in stamps:
            timed.append({"time": int((int(minutes) * 60 + float(secs)) * 1000),
                          "text": words or "♪"})
        if not stamps and words and not re.fullmatch(r"\[\w+:.*\]", words):
            plain.append({"time": -1, "text": words})
    return sorted(timed, key=lambda row: row["time"]) or plain


def read_lyrics(path: str) -> list[dict]:
    file = Path(path)
    try:
        lrc = file.with_suffix(".lrc")
        if lrc.is_file():
            raw = lrc.read_bytes()
            try:
                return parse_lyrics(raw.decode("utf-8-sig"))
            except UnicodeDecodeError:
                return parse_lyrics(raw.decode("cp1251", errors="replace"))
        audio = mutagen.File(file) if mutagen else None
        tags = audio.tags if audio is not None else None
        if tags:
            if hasattr(tags, "getall"):
                frames = tags.getall("USLT")
                return parse_lyrics(frames[0].text) if frames else []
            for key in ("lyrics", "\xa9lyr"):
                if key in tags:
                    return parse_lyrics(str(tags[key][0]))
    except Exception as error:
        print(f"Не удалось прочитать текст {path}: {error}")
    return []


def _stamp(path: str) -> float:
    """Когда менялся текст: .lrc, а если его нет — сам файл."""
    file = Path(path)
    try:
        return (file.with_suffix(".lrc") if file.with_suffix(".lrc").is_file() else file).stat().st_mtime
    except OSError:
        return 0.0


class Library(QObject):
    changed = Signal()
    checkChanged = Signal()
    indexChanged = Signal()
    _indexDone = Signal(object)

    def __init__(self):
        super().__init__()
        self._tracks: list[dict] = []
        self._playlists: list[dict] = []  # {"name": str, "paths": [str]}
        self._folders: list[str] = []   # за ними следим
        self._removed: set[str] = set() # убранные вручную не возвращаются
        try:
            data = store().load_library()
            self._tracks, self._playlists = data["tracks"], data["playlists"]
            self._folders, self._removed = data["folders"], set(data["removed"])
            for i, track in enumerate(self._tracks):
                cover = track.get("cover")
                gone = cover is None or (cover.startswith("file:") and not Path(QUrl(cover).toLocalFile()).is_file())
                if gone and Path(track["path"]).is_file():   # новая база или перенос: обложки собираем заново
                    self._tracks[i] = _merge(track, read_track(Path(track["path"])))
        except (sqlite3.Error, ValueError, KeyError, AttributeError, TypeError) as error:
            print(f"Библиотека не загружена: {error}")

        self._lyr: dict = {}        # путь -> (метка файла, текст песни в нижнем регистре)
        self._indexing, self._indexed, self._index_at = False, 0, 0.0
        try:
            self._lyr = store().load_lyrics()
        except sqlite3.Error as error:
            print(f"Индекс текстов не загружен: {error}")
        self._indexDone.connect(self._on_indexed)
        self._missing: list[str] = []
        self._queue_check: list[str] = []
        self._done = self._total = 0
        self._check_timer = QTimer(self)
        self._check_timer.setInterval(30)
        self._check_timer.timeout.connect(self._check_step)

        # слежение: после изменений ждём пару секунд и пересматриваем папки
        self._watcher = QFileSystemWatcher(self)
        self._scan_timer = QTimer(self)
        self._scan_timer.setSingleShot(True)
        self._scan_timer.setInterval(2500)
        self._scan_timer.timeout.connect(self.scan)
        self._watcher.directoryChanged.connect(lambda _: self._scan_timer.start())
        QTimer.singleShot(0, self.scan)

    def refresh(self, path):
        """Перечитать теги после редактирования."""
        self._tracks = [_merge(t, read_track(Path(path)))
                        if t["path"] == path else t for t in self._tracks]
        self._commit()

    @Property("QVariantList", notify=changed)
    def folders(self):
        return list(self._folders)

    @Slot(str)
    def removeFolder(self, folder):
        """Перестать следить. Уже добавленные треки остаются."""
        if folder in self._folders:
            self._folders.remove(folder)
            if self._watcher.directories():
                self._watcher.removePaths(self._watcher.directories())
            self._commit()
            self.scan()   # заново подписываемся на оставшиеся

    @staticmethod
    def _broken(path: str) -> bool:
        try:
            return Path(path).stat().st_size == 0
        except OSError:
            return True

    @Property("QVariantList", notify=checkChanged)
    def missing(self):
        return self._missing

    @Property(int, notify=checkChanged)
    def checkDone(self):
        return self._done

    @Property(int, notify=checkChanged)
    def checkTotal(self):
        return self._total

    @Slot()
    def startCheck(self):
        """Проверка по частям, чтобы окно не зависало и было видно прогресс."""
        self._queue_check = [t["path"] for t in self._tracks]
        self._total, self._done, self._missing = len(self._queue_check), 0, []
        self.checkChanged.emit()
        self._check_timer.start()

    def _check_step(self):
        step = max(1, self._total // 60)
        part = self._queue_check[self._done:self._done + step]
        self._missing = self._missing + [p for p in part if self._broken(p)]
        self._done += len(part)
        if self._done >= self._total:
            self._check_timer.stop()
        self.checkChanged.emit()

    @Slot()
    def recheck(self):
        missing = [t["path"] for t in self._tracks if self._broken(t["path"])]
        if missing != self._missing:
            self._missing = missing
            self.checkChanged.emit()

    @Slot()
    def scan(self):
        files, dirs, busy = [], [], False
        for folder in map(Path, self._folders):
            if not folder.is_dir():
                continue
            try:
                dirs.append(str(folder))
                for item in sorted(folder.rglob("*")):
                    if item.is_dir():
                        dirs.append(str(item))
                    elif (item.suffix.lower() in AUDIO and ".lilytmp" not in item.name
                          and str(item) not in self._removed):
                        if abs(time.time() - item.stat().st_mtime) < 2:
                            busy = True     # файл ещё копируется
                        else:
                            files.append(item)
            except OSError as error:
                print(f"Не удалось просмотреть {folder}: {error}")
        new_dirs = [d for d in dirs if d not in self._watcher.directories()]
        if new_dirs:
            self._watcher.addPaths(new_dirs)
        self._add(files)
        if not self._check_timer.isActive():
            self.recheck()
        if busy:
            self._scan_timer.start()

    def _watch(self, folder: Path):
        if str(folder) not in self._folders:
            self._folders.append(str(folder))
            self._commit()

    def _add_manual(self, paths):
        """Пользователь добавил сам — снимаем пометку «убран»."""
        again = self._removed & {str(p) for p in paths}
        self._removed -= again
        self._add(paths)

    @Slot(str)
    def removeTrack(self, path):
        """Убрать из библиотеки. Файл на диске не трогаем."""
        self._removed.add(path)
        self._tracks = [t for t in self._tracks if t["path"] != path]
        self._playlists = [dict(p, paths=[x for x in p["paths"] if x != path])
                           for p in self._playlists]
        self._commit()

    @Property("QVariantList", notify=changed)
    def tracks(self):
        return self._tracks

    @Property("QVariantList", notify=changed)
    def playlists(self):
        return self._playlists

    # --- поиск по названию, исполнителю и тексту песни
    @Property(bool, notify=indexChanged)
    def indexing(self):
        return self._indexing

    @Property(int, notify=indexChanged)
    def indexed(self):
        return self._indexed   # меняется, когда индекс обновился: QML пересчитывает поиск

    @Slot(str, result="QStringList")
    def search(self, query):
        q = query.strip().lower()
        if not q:
            return [t["path"] for t in self._tracks]
        self._start_index()
        return [t["path"] for t in self._tracks
                if q in f'{t["title"]} {t["artist"]}'.lower() or q in self._lyr.get(t["path"], (0, ""))[1]]

    def _start_index(self):
        if self._indexing or time.monotonic() - self._index_at < 5:
            return
        self._index_at = time.monotonic()
        todo = [t["path"] for t in self._tracks if self._lyr.get(t["path"], (None,))[0] != _stamp(t["path"])]
        if todo:
            self._indexing = True
            self.indexChanged.emit()
            threading.Thread(target=self._index_work, args=(todo,), daemon=True).start()

    def _index_work(self, todo):   # в фоне, чтобы окно не зависало
        found = {}
        for path in todo:
            try:
                text = " ".join(line.get("text", "") for line in read_lyrics(path)).lower()
            except Exception:
                text = ""
            found[path] = (_stamp(path), text)
        self._indexDone.emit(found)

    def _on_indexed(self, found):
        self._lyr.update(found)
        try:
            store().save_lyrics(found)
        except sqlite3.Error as error:
            print(f"Индекс текстов не сохранён: {error}")
        self._indexing = False
        self._indexed += 1
        self.indexChanged.emit()

    def _commit(self):
        try:
            store().save_library(self._tracks, self._playlists, self._folders, sorted(self._removed))
        except sqlite3.Error as error:
            print(f"Библиотека не сохранена: {error}")
        self.changed.emit()

    def _add(self, paths):
        known = {t["path"] for t in self._tracks}
        new = [read_track(p) for p in paths
               if p.suffix.lower() in AUDIO and str(p) not in known]
        if new:
            self._tracks = self._tracks + new
            self._commit()

    @Slot("QVariantList")
    def addFiles(self, urls):
        self._add_manual([Path(QUrl(u).toLocalFile()) for u in urls])

    @Slot(QUrl)
    def addFolder(self, url):
        folder = Path(url.toLocalFile())
        if folder.is_dir():
            self._add_manual(sorted(p for p in folder.rglob("*") if p.is_file()))
            self._watch(folder)
            self.scan()

    @Slot("QVariantList")
    def addDropped(self, urls):
        found = []
        for url in urls:
            path = Path(QUrl(url).toLocalFile())
            if path.is_dir():
                found += sorted(path.rglob("*"))
                self._watch(path)
            else:
                found.append(path)
        self._add_manual([p for p in found if p.is_file()])
        self.scan()

    @Slot(str)
    def reveal(self, path):
        """Показать файл в проводнике."""
        file = Path(path)
        if sys.platform == "win32":
            QProcess.startDetached("explorer", [f"/select,{QDir.toNativeSeparators(str(file))}"])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(file.parent)))

    @Slot(str, str)
    def setKind(self, path, kind):
        if kind in KINDS:
            self._tracks = [dict(t, kind=kind) if t["path"] == path else t for t in self._tracks]
            self._commit()

    @Slot(str)
    def toggleFavorite(self, path):
        self._tracks = [dict(t, favorite=not t["favorite"]) if t["path"] == path else t
                        for t in self._tracks]
        self._commit()

    @Slot(str)
    def createPlaylist(self, name):
        name = base = name.strip()
        number = 2
        while any(p["name"] == name for p in self._playlists):  # имена не повторяются
            name, number = f"{base} ({number})", number + 1
        if name:
            self._playlists = self._playlists + [{"name": name, "paths": []}]
            self._commit()

    @Slot(int, QUrl, result=bool)
    def exportPlaylist(self, index, url):
        """Плейлист в .m3u8: откроется в других плеерах."""
        if not 0 <= index < len(self._playlists):
            return False
        known = {t["path"]: t for t in self._tracks}
        lines = ["#EXTM3U"]
        for path in self._playlists[index]["paths"]:
            if path in known:
                t = known[path]
                parts = (t.get("duration") or "").split(":")
                secs = int(parts[0]) * 60 + int(parts[1]) if len(parts) == 2 and all(x.isdigit() for x in parts) else -1
                lines += [f'#EXTINF:{secs},{t["artist"]} - {t["title"]}', path]
        try:
            Path(url.toLocalFile()).write_text("\n".join(lines) + "\n", encoding="utf-8")
            return True
        except OSError:
            return False

    @Slot(QUrl, result=int)
    def importPlaylist(self, url):
        """Плейлист из .m3u/.m3u8: найденные файлы добавляются в библиотеку. Возвращает число треков."""
        file = Path(url.toLocalFile())
        try:
            raw = file.read_bytes()
        except OSError:
            return -1
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1251", errors="replace")
        found = []
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                p = Path(line)
                p = p if p.is_absolute() else file.parent / p
                if p.suffix.lower() in AUDIO and p.is_file() and p not in found:
                    found.append(p)
        if not found:
            return 0
        self._add_manual(found)
        self.createPlaylist(file.stem)
        known = {t["path"] for t in self._tracks}
        self._playlists[-1]["paths"] = [str(p) for p in found if str(p) in known]
        self._commit()
        return len(self._playlists[-1]["paths"])

    @Slot(int, str)
    def renamePlaylist(self, index, name):
        name = name.strip()
        if 0 <= index < len(self._playlists) and name and not any(
                p["name"] == name for i, p in enumerate(self._playlists) if i != index):
            self._playlists = [dict(p, name=name) if i == index else p for i, p in enumerate(self._playlists)]
            self._commit()

    @Slot(result=int)
    def removeMissing(self):
        """Убрать из библиотеки всё, что не нашлось при проверке (файлы на диске не трогаем)."""
        gone = {p for p in self._missing if not Path(p).is_file() or self._broken(p)}
        for path in gone:
            self._removed.add(path)
        self._tracks = [t for t in self._tracks if t["path"] not in gone]
        self._playlists = [dict(p, paths=[x for x in p["paths"] if x not in gone]) for p in self._playlists]
        self._missing = [p for p in self._missing if p not in gone]
        self._commit()
        self.checkChanged.emit()
        return len(gone)

    @Slot(int)
    def deletePlaylist(self, index):
        if 0 <= index < len(self._playlists):
            self._playlists = self._playlists[:index] + self._playlists[index + 1:]
            self._commit()

    @Slot(int, str)
    def toggleInPlaylist(self, index, path):
        if not 0 <= index < len(self._playlists):
            return
        old = self._playlists[index]
        paths = ([p for p in old["paths"] if p != path] if path in old["paths"]
                 else old["paths"] + [path])
        self._playlists = [dict(old, paths=paths) if i == index else p
                           for i, p in enumerate(self._playlists)]
        self._commit()
