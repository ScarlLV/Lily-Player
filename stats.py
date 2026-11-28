"""Статистика прослушиваний по годам. Хранится только на этом компьютере."""
import json
from datetime import date

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .library import data_dir


class Stats(QObject):
    changed = Signal()

    def __init__(self, player):
        super().__init__()
        self._player = player
        self._file = data_dir() / "stats.json"
        self._years: dict = {}
        self._heard = 0        # сколько секунд слушали текущий запуск трека
        self._counted = False
        self._unsaved = 0
        try:
            self._years = json.loads(self._file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            print(f"Статистика не загружена: {error}")
            if self._file.exists():
                self._file.replace(self._file.with_suffix(".bak"))
        player.started.connect(self._restart)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)
        self._timer.start(1000)

    def _restart(self):
        self._heard, self._counted = 0, False

    @Slot()
    def tick(self):
        """Раз в секунду: засчитываем время, только пока музыка играет."""
        track = self._player.current
        if not self._player.playing or not track:
            return
        year = self._years.setdefault(str(date.today().year), {
            "since": date.today().strftime("%d.%m.%Y"), "tracks": {}})
        row = year["tracks"].setdefault(track["path"], {"seconds": 0, "plays": 0})
        row.update(title=track["title"], artist=track["artist"])
        row["seconds"] += 1
        self._heard += 1
        # прослушивание: 30 секунд или половина короткого трека
        need = min(30, max(1, self._player.duration // 2000)) if self._player.duration else 30
        if not self._counted and self._heard >= need:
            row["plays"] += 1
            self._counted = True
        self._unsaved += 1
        if self._unsaved >= 15:
            self.save()
        self.changed.emit()

    @Slot()
    def save(self):
        if not self._unsaved:
            return
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temp = self._file.with_suffix(".tmp")
            temp.write_text(json.dumps(self._years, ensure_ascii=False), encoding="utf-8")
            temp.replace(self._file)
            self._unsaved = 0
        except OSError as error:
            print(f"Статистика не сохранена: {error}")

    @Property("QVariantMap", notify=changed)
    def total(self):
        """Всё время, для профиля."""
        rows = [(path, row) for year in self._years.values()
                for path, row in year.get("tracks", {}).items()]
        return {"tracks": len({path for path, _ in rows}),
                "artists": len({row["artist"] for _, row in rows}
                               - {"Неизвестный исполнитель"}),
                "minutes": sum(row["seconds"] for _, row in rows) // 60}

    @Property("QVariantMap", notify=changed)
    def summary(self):
        today = date.today()
        year = self._years.get(str(today.year), {})
        rows = list(year.get("tracks", {}).values())
        artists: dict = {}
        for row in rows:
            artists[row["artist"]] = artists.get(row["artist"], 0) + row["seconds"]
        return {
            "year": today.year,
            "since": year.get("since", ""),
            "minutes": sum(r["seconds"] for r in rows) // 60,
            "plays": sum(r["plays"] for r in rows),
            "count": len(rows),
            "tracks": [dict(r) for r in sorted(
                rows, key=lambda r: (r["plays"], r["seconds"]), reverse=True)[:5]],
            "artists": [{"name": n, "minutes": s // 60} for n, s in sorted(
                artists.items(), key=lambda item: item[1], reverse=True)[:3]],
        }
