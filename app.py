import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine

from .activity import Activity
from .editor import Editor
from .library import Library
from .player import Player
from .profile import Profile
from .stats import Stats


def run() -> int:
    app = QGuiApplication(sys.argv)
    app.setApplicationName("Lily")
    app.setOrganizationName("Lily")
    app.setApplicationVersion("0.1.0")
    app.setWindowIcon(QIcon(str(Path(__file__).parent.parent / "assets" / "lily.ico")))

    activity = Activity()
    profile = Profile()
    app.installEventFilter(activity)

    library = Library()
    player = Player(library)
    editor = Editor(library, player)
    stats = Stats(player)
    app.aboutToQuit.connect(stats.save)
    app.aboutToQuit.connect(player.save_resume)
    player.restore()

    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("library", library)
    ctx.setContextProperty("player", player)
    ctx.setContextProperty("stats", stats)
    ctx.setContextProperty("activity", activity)
    ctx.setContextProperty("editor", editor)
    ctx.setContextProperty("profile", profile)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Main.qml")))
    if not engine.rootObjects():
        return 1

    code = app.exec()
    del engine  # QML должен уничтожиться раньше Python-объектов
    return code
