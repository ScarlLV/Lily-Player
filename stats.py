"""Статистика прослушиваний по годам. Хранится только на этом компьютере."""
import sqlite3
from datetime import date, datetime, timedelta

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .db import store


def _secs(text) -> int:
    parts = (text or "").split(":")
    return int(parts[0]) * 60 + int(parts[1]) if len(parts) == 2 and all(p.isdigit() for p in parts) else 0


class Stats(QObject):
    changed = Signal()

    def __init__(self, player):
        super().__init__()
        self._player = player
        self._years: dict = {}
        self._heard = 0        # сколько секунд слушали текущий запуск трека
        self._counted = False
        self._unsaved = 0
        self._years = store().get("stats", {}) or {}
        self._days: dict = store().get("stats_days", {}) or {}      # дата -> секунд за день
        self._hours: list = store().get("stats_hours", None) or [0] * 24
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
        now = datetime.now()
        self._days[now.date().isoformat()] = self._days.get(now.date().isoformat(), 0) + 1
        self._hours[now.hour] += 1
        self._unsaved += 1
        if self._unsaved >= 15:
            self.save()
        self.changed.emit()

    @Slot()
    def save(self):
        if not self._unsaved:
            return
        try:
            store().put("stats", self._years)
            store().put("stats_days", self._days)
            store().put("stats_hours", self._hours)
            self._unsaved = 0
        except sqlite3.Error as error:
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

    @Property("QStringList", notify=changed)
    def years(self):
        return sorted(self._years, reverse=True)

    @Slot(str, result="QVariantMap")
    def top(self, year):
        """Топ треков и исполнителей за год или за всё время (year = "")."""
        tracks: dict = {}
        for name, data in self._years.items():
            if year and name != year:
                continue
            for path, row in data.get("tracks", {}).items():
                item = tracks.setdefault(path, {"path": path, "title": row["title"], "artist": row["artist"], "plays": 0, "seconds": 0})
                item["plays"] += row["plays"]
                item["seconds"] += row["seconds"]
        artists: dict = {}
        for row in tracks.values():
            if row["artist"] != "Неизвестный исполнитель":
                artists[row["artist"]] = artists.get(row["artist"], 0) + row["seconds"]
        ranked = sorted(tracks.values(), key=lambda r: (r["plays"], r["seconds"]), reverse=True)[:10]
        return {"tracks": ranked,
                "artists": [{"name": n, "minutes": s // 60} for n, s in
                            sorted(artists.items(), key=lambda i: i[1], reverse=True)[:8]]}

    @Property("QVariantMap", notify=changed)
    def overview(self):
        today = date.today()
        rows = [r for y in self._years.values() for r in y.get("tracks", {}).values()]
        day = lambda back: self._days.get((today - timedelta(back)).isoformat(), 0)
        # серия: дни подряд, в которые слушали хотя бы минуту
        listened = sorted(date.fromisoformat(d) for d, s in self._days.items() if s >= 60)
        best = run = 0
        for i, d in enumerate(listened):
            run = run + 1 if i and (d - listened[i - 1]).days == 1 else 1
            best = max(best, run)
        streak, cursor = 0, today if day(0) >= 60 else today - timedelta(1)
        while self._days.get(cursor.isoformat(), 0) >= 60:
            streak += 1
            cursor -= timedelta(1)
        weekdays = [0] * 7
        for iso, seconds in self._days.items():
            weekdays[date.fromisoformat(iso).weekday()] += seconds
        top_day = max(self._days.items(), key=lambda i: i[1], default=("", 0))
        library = self._player._library
        tracks = library.tracks
        first = min(self._years) if self._years else ""
        return {
            "since": self._years[first].get("since", "") if first else "",
            "minutes": sum(r["seconds"] for r in rows) // 60,
            "plays": sum(r["plays"] for r in rows),
            "count": len(rows),
            "artists": len({r["artist"] for r in rows} - {"Неизвестный исполнитель"}),
            "today": day(0) // 60,
            "week": sum(day(i) for i in range(7)) // 60,
            "month": sum(day(i) for i in range(30)) // 60,
            "streak": streak, "bestStreak": best,
            "bestDay": top_day[1] // 60, "bestDayDate": top_day[0],
            "last": [{"date": (today - timedelta(i)).isoformat()[5:], "weekday": (today - timedelta(i)).weekday(),
                      "minutes": day(i) // 60} for i in range(13, -1, -1)],
            "hours": [h // 60 for h in self._hours],
            "weekdays": [w // 60 for w in weekdays],
            "library": {"tracks": len(tracks), "minutes": sum(_secs(t.get("duration")) for t in tracks) // 60,
                        "favorites": sum(1 for t in tracks if t.get("favorite")), "playlists": len(library.playlists)},
        }
