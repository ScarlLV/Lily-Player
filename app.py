import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication   # нужен для значка в трее
from PySide6.QtQml import QQmlApplicationEngine

from .activity import Activity
from .backup import Backup, apply_pending
from .db import Prefs
from .editor import Editor
from .library import Library
from .player import Player
from .profile import Profile
from .stats import Stats
from .tray import Tray
from .visual import Visualizer


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Lily")
    app.setOrganizationName("Lily")
    app.setApplicationVersion("4.4.1")
    app.setWindowIcon(QIcon(str(Path(__file__).parent.parent / "assets" / "lily.ico")))

    app.setQuitOnLastWindowClosed(False)   # выходом управляет главное окно
    apply_pending()
    prefs = Prefs()
    activity = Activity()
    profile = Profile()
    app.installEventFilter(activity)

    library = Library()
    player = Player(library)
    visual = Visualizer()
    player.listen(visual.output)
    editor = Editor(library, player)
    stats = Stats(player)
    app.aboutToQuit.connect(stats.save)
    backup = Backup(stats.save)
    app.aboutToQuit.connect(player.save_resume)
    player.restore()

    tray = Tray(player, app.windowIcon())
    app.aboutToQuit.connect(tray.hide)

    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("library", library)
    ctx.setContextProperty("player", player)
    ctx.setContextProperty("visual", visual)
    ctx.setContextProperty("stats", stats)
    ctx.setContextProperty("activity", activity)
    ctx.setContextProperty("tray", tray)
    ctx.setContextProperty("prefs", prefs)
    ctx.setContextProperty("backup", backup)
    ctx.setContextProperty("editor", editor)
    ctx.setContextProperty("profile", profile)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Main.qml")))
    if not engine.rootObjects():
        return 1

    code = app.exec()
    del engine  # QML должен уничтожиться раньше Python-объектов
    return code
