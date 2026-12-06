import sqlite3
import random
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from .db import store
from .library import read_lyrics


class Player(QObject):
    trackChanged = Signal()
    stateChanged = Signal()
    positionChanged = Signal()
    durationChanged = Signal()
    volumeChanged = Signal()
    modeChanged = Signal()
    queueChanged = Signal()
    sleepChanged = Signal()
    sleepFinished = Signal(bool)   # закрыть ли приложение
    problem = Signal(str, str)   # что случилось, название трека
    started = Signal()   # трек запущен заново
    lyricsChanged = Signal()

    def __init__(self, library):
        super().__init__()
        self._library = library
        self._path = ""
        self._resume_ms = 0
        self._volume, self._fade = 0.7, 1.0
        self._sleep_end, self._sleep_quit = 0.0, False
        self._sleep_timer = QTimer(self)
        self._sleep_timer.setInterval(250)
        self._sleep_timer.timeout.connect(self._sleep_tick)
        self._hold = False   # редактор текста: не переключать трек в конце
        self._failed = ""    # на каком треке уже сообщили об ошибке
        self._failures = 0   # подряд: чтобы не крутиться по кругу
        self._shuffle = False
        self._repeat = False
        self._history: list[str] = []
        self._queue: list[str] = []
        self._forced: list[str] = []   # «играть следующим», важнее перемешивания
        self._lyrics: list[dict] = []
        self._output = QAudioOutput(self)
        self._output.setVolume(0.7)
        self._media = QMediaPlayer(self)
        self._media.setAudioOutput(self._output)
        self._media.positionChanged.connect(lambda _: self.positionChanged.emit())
        self._media.durationChanged.connect(lambda _: self.durationChanged.emit())
        self._media.playbackStateChanged.connect(lambda _: self.stateChanged.emit())
        self._media.mediaStatusChanged.connect(self._on_status)
        self._media.errorOccurred.connect(self._on_error)
        library.changed.connect(self._prune)
        library.changed.connect(self.trackChanged)
        library.changed.connect(self.queueChanged)

    def _current(self) -> dict:
        return next((t for t in self._library.tracks if t["path"] == self._path), {})

    @Property("QVariantMap", notify=trackChanged)
    def current(self):
        return self._current()

    @Property("QVariantList", notify=queueChanged)
    def queue(self):
        known = {t["path"]: t for t in self._library.tracks}
        return [known[p] for p in self._queue if p in known]

    @Property("QVariantList", notify=lyricsChanged)
    def lyrics(self):
        return self._lyrics

    @Property(bool, notify=stateChanged)
    def playing(self):
        return self._media.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    @Property(int, notify=positionChanged)
    def position(self):
        return self._media.position()

    @Property(int, notify=durationChanged)
    def duration(self):
        return self._media.duration()

    @Property(float, notify=volumeChanged)
    def volume(self):
        return self._volume

    @volume.setter
    def volume(self, value):
        self._volume = max(0.0, min(1.0, value))
        self._output.setVolume(self._volume * self._fade)
        self.volumeChanged.emit()

    @Property(bool, notify=modeChanged)
    def hold(self):
        return self._hold

    @hold.setter
    def hold(self, value):
        self._hold = value
        self.modeChanged.emit()

    @Property(int, notify=sleepChanged)
    def sleepLeft(self):
        """Секунд до выключения, 0 — таймер не запущен."""
        return max(0, round(self._sleep_end - time.monotonic())) if self._sleep_end else 0

    @Slot(int, bool)
    def startSleep(self, minutes, quit_after):
        self._sleep_quit = quit_after
        self._sleep_end = time.monotonic() + minutes * 60 if minutes > 0 else 0.0
        self._set_fade(1.0)
        self._sleep_timer.start() if self._sleep_end else self._sleep_timer.stop()
        self.sleepChanged.emit()

    def _set_fade(self, value):
        self._fade = value
        self._output.setVolume(self._volume * value)

    def _sleep_tick(self):
        left = self._sleep_end - time.monotonic()
        if left <= 0:
            self._sleep_timer.stop()
            self._sleep_end = 0.0
            self._media.pause()
            self._set_fade(1.0)
            self.sleepFinished.emit(self._sleep_quit)
        elif left < 60:   # последнюю минуту плавно тише
            self._set_fade(left / 60)
        self.sleepChanged.emit()

    def listen(self, buffer_output):
        """Копия звука для «живой лилии», на само воспроизведение не влияет."""
        self._media.setAudioBufferOutput(buffer_output)

    def release(self, path):
        """Отпустить файл на время записи. Возвращает функцию «вернуть как было»."""
        if path != self._path:
            return None
        was_playing, position = self.playing, self._media.position()
        self._media.stop()
        self._media.setSource(QUrl())

        def resume():
            if self._path == path:
                self._resume_ms = position
                self._media.setSource(QUrl.fromLocalFile(path))
                if was_playing:
                    self._media.play()
        return resume

    @Slot()
    def reloadLyrics(self):
        self._lyrics = read_lyrics(self._path) if self._path else []
        self.lyricsChanged.emit()

    @Property(bool, notify=modeChanged)
    def shuffle(self):
        return self._shuffle

    @shuffle.setter
    def shuffle(self, value):
        self._shuffle = value
        self.modeChanged.emit()

    @Property(bool, notify=modeChanged)
    def repeat(self):
        return self._repeat

    @repeat.setter
    def repeat(self, value):
        self._repeat = value
        self.modeChanged.emit()

    def _load(self, path):
        self._path = path
        self._resume_ms = 0
        self._failed = ""
        if Path(path).is_file():
            self._media.setSource(QUrl.fromLocalFile(path))
            self._media.play()
            self.started.emit()
        else:
            self._media.stop()
            self._media.setSource(QUrl())
            self._fail("Файл не найден")
        self._lyrics = read_lyrics(path)
        self.trackChanged.emit()
        self.lyricsChanged.emit()

    def _prune(self):
        """Убранные из библиотеки треки уходят из очереди и перестают играть."""
        known = {t["path"] for t in self._library.tracks}
        self._queue = [p for p in self._queue if p in known]
        self._forced = [p for p in self._forced if p in known]
        self._history = [p for p in self._history if p in known]
        if self._path and self._path not in known:
            self._path, self._lyrics, self._resume_ms = "", [], 0
            self._media.stop()
            self._media.setSource(QUrl())
            self.lyricsChanged.emit()

    def _ensure_queue(self):
        if not self._queue:
            self._queue = [t["path"] for t in self._library.tracks]

    @Slot(str)
    def playNext(self, path):
        self._ensure_queue()
        if path == self._path:
            return
        if path in self._queue:
            self._queue.remove(path)
        at = self._queue.index(self._path) + 1 if self._path in self._queue else 0
        self._queue.insert(at, path)
        self._forced = [path] + [p for p in self._forced if p != path]
        self.queueChanged.emit()

    @Slot(str)
    def removeFromQueue(self, path):
        if path != self._path and path in self._queue:
            self._queue.remove(path)
            self._forced = [p for p in self._forced if p != path]
            self.queueChanged.emit()

    @Slot(str, int)
    def moveTo(self, path, index):
        """Перетащили трек на место index."""
        if path in self._queue:
            self._queue.remove(path)
            self._queue.insert(max(0, min(len(self._queue), index)), path)
            self._forced = []
            self.queueChanged.emit()

    @Slot()
    def clearUpcoming(self):
        if self._path in self._queue:
            del self._queue[self._queue.index(self._path) + 1:]
            self._forced = []
            self.queueChanged.emit()

    @Slot(str, int)
    def moveInQueue(self, path, step):
        if path in self._queue:
            old = self._queue.index(path)
            new = max(0, min(len(self._queue) - 1, old + step))
            if new != old:
                self._queue.insert(new, self._queue.pop(old))
                self._forced = []   # порядок задан вручную
                self.queueChanged.emit()

    def _start(self, path):
        self._forced = [p for p in self._forced if p != path]
        if self._path and path != self._path:
            self._history.append(self._path)
        self._load(path)

    @Slot(str, "QVariantList")
    def playFrom(self, path, paths):
        """Запустить трек; видимый список становится очередью."""
        self._queue = [str(p) for p in paths]
        self.queueChanged.emit()
        self._start(path)

    @Slot(str)
    def play(self, path):
        """Запустить трек из текущей очереди."""
        if path not in self._queue:
            self._queue = [t["path"] for t in self._library.tracks]
            self.queueChanged.emit()
        self._start(path)

    @Slot()
    def toggle(self):
        if self.playing:
            self._media.pause()
        elif self._path:
            self._media.play()
        elif self._library.tracks:
            self.play(self._library.tracks[0]["path"])

    @Slot()
    def next(self):
        paths = [t["path"] for t in self.queue] or [t["path"] for t in self._library.tracks]
        if not paths:
            return
        if self._forced:
            self.play(self._forced[0])
        elif self._shuffle and len(paths) > 1:
            self.play(random.choice([p for p in paths if p != self._path]))
        else:
            index = paths.index(self._path) + 1 if self._path in paths else 0
            self.play(paths[index % len(paths)])

    @Slot()
    def previous(self):
        if self._media.position() > 3000:
            self._media.setPosition(0)
        elif self._history:
            self._load(self._history.pop())

    @Slot(float)
    def seek(self, fraction):
        self._media.setPosition(int(self._media.duration() * max(0.0, min(1.0, fraction))))

    def save_resume(self):
        if not self._path:
            return
        try:
            store().put("resume", {"path": self._path, "position": self._resume_ms or self._media.position()})
        except sqlite3.Error as error:
            print(f"Место не сохранено: {error}")

    def restore(self):
        """Открыть прошлый трек на той же секунде, на паузе."""
        try:
            data = store().get("resume") or {}
            path, position = data["path"], int(data["position"])
        except (ValueError, KeyError, TypeError):
            return
        if not Path(path).is_file() or all(t["path"] != path for t in self._library.tracks):
            return
        self._path, self._resume_ms = path, position
        self._queue = [t["path"] for t in self._library.tracks]
        self._lyrics = read_lyrics(path)
        self._media.setSource(QUrl.fromLocalFile(path))
        self.trackChanged.emit()
        self.queueChanged.emit()
        self.lyricsChanged.emit()

    def _on_error(self, _, text):
        print(f"Ошибка плеера: {text}")
        if self._path:
            self._fail("Не удалось открыть трек")

    def _fail(self, reason):
        """Сообщаем один раз и переходим к следующему треку."""
        path = self._path
        if self._failed == path:
            return
        self._failed = path
        self._failures += 1
        QTimer.singleShot(0, self._library.recheck)
        self.problem.emit(reason, self._current().get("title", Path(path).name))
        if self._failures < max(1, len(self._queue)):
            QTimer.singleShot(1500, lambda: self._path == path and self.next())
        else:
            self._failures = 0   # все треки не открылись — останавливаемся

    def _on_status(self, status):
        if status == QMediaPlayer.MediaStatus.BufferedMedia:
            self._failures = 0
        if status == QMediaPlayer.MediaStatus.InvalidMedia and self._path:
            self._fail("Не удалось открыть трек")
        if self._resume_ms and status in (QMediaPlayer.MediaStatus.LoadedMedia,
                                          QMediaPlayer.MediaStatus.BufferedMedia):
            self._media.setPosition(self._resume_ms)
            self._resume_ms = 0
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self._hold:
                return
            if self._repeat:
                self._media.setPosition(0)
                self._media.play()
                self.started.emit()
            else:
                self.next()
