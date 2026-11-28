"""Запись тегов, обложки и .lrc. Всё через временную копию, чтобы не испортить файл."""
import base64
import os
import shutil
from pathlib import Path

from mutagen import File
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, TIT2, TPE1
from mutagen.mp4 import MP4, MP4Cover
from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QImageReader


def load_jpeg(path: str) -> bytes:
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError("bad image")
    if max(image.width(), image.height()) > 1000:
        image = image.scaled(1000, 1000, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPG", 92)
    return bytes(buffer.data())


def write_tags(path: Path, title: str, artist: str, cover: bytes | None):
    temp = path.with_name(f"{path.stem}.lilytmp{path.suffix}")
    shutil.copy2(path, temp)
    try:
        audio = File(temp)
        if audio is None:
            raise ValueError("unsupported format")
        if audio.tags is None:
            audio.add_tags()
        picture = Picture()
        if cover:
            picture.data, picture.mime, picture.type = cover, "image/jpeg", 3
        if hasattr(audio.tags, "getall"):          # MP3, WAV
            audio.tags.setall("TIT2", [TIT2(encoding=3, text=title)])
            audio.tags.setall("TPE1", [TPE1(encoding=3, text=artist)])
            if cover:
                audio.tags.setall("APIC", [APIC(encoding=3, mime="image/jpeg", type=3, data=cover)])
        elif isinstance(audio, MP4):               # M4A
            audio["\xa9nam"], audio["\xa9ART"] = [title], [artist]
            if cover:
                audio["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
        else:                                      # FLAC, OGG, OPUS
            audio["title"], audio["artist"] = title, artist
            if cover and isinstance(audio, FLAC):
                audio.clear_pictures()
                audio.add_picture(picture)
            elif cover:
                audio["metadata_block_picture"] = [base64.b64encode(picture.write()).decode()]
        audio.save()
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class Editor(QObject):
    def __init__(self, library, player):
        super().__init__()
        self._library, self._player = library, player

    @Slot(str, str, str, QUrl, result=bool)
    def saveTags(self, path, title, artist, image):
        title = title.strip() or Path(path).stem
        artist = artist.strip() or "Неизвестный исполнитель"
        # Windows не даст заменить файл, пока плеер держит его открытым
        resume = self._player.release(path)
        try:
            cover = load_jpeg(image.toLocalFile()) if not image.isEmpty() else None
            write_tags(Path(path), title, artist, cover)
            self._library.refresh(path)
            return True
        except Exception as error:
            print(f"Теги не сохранены {path}: {error}")
            return False
        finally:
            if resume:
                QTimer.singleShot(100, resume)

    @Slot(str, "QVariantList", "QVariantList", result=bool)
    def saveLyrics(self, path, lines, times):
        """times: мс для каждой строки или пустой список — текст без таймингов."""
        rows = []
        for i, line in enumerate(lines):
            if times:
                ms = int(times[i])
                rows.append(f"[{ms // 60000:02d}:{ms % 60000 / 1000:05.2f}]{line}")
            else:
                rows.append(str(line))
        target = Path(path).with_suffix(".lrc")
        try:
            if target.exists():   # прежний текст сохраняем рядом
                shutil.copy2(target, target.with_name(target.name + ".bak"))
            temp = target.with_name(target.name + ".tmp")
            temp.write_text("\n".join(rows) + "\n", encoding="utf-8")
            os.replace(temp, target)
        except OSError as error:
            print(f"Текст не сохранён: {error}")
            return False
        self._player.reloadLyrics()
        return True

    @Slot(str, result=str)
    def lyricsText(self, path):
        from .library import read_lyrics
        return "\n".join(row["text"] for row in read_lyrics(path) if row["text"] != "♪")
