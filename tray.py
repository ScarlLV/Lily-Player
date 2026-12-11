"""Значок в трее: меню, быстрые клики, уведомления. Сам мини-плеер рисуется в QML."""
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QCursor, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

MENU_STYLE = """
QMenu { background: #171215; color: #f0dee5; border: 1px solid #3a2d34; padding: 6px; }
QMenu::item { padding: 7px 22px; border-radius: 6px; }
QMenu::item:selected { background: #5a3f4c; }
QMenu::item:disabled { color: #ffafd2; }
QMenu::separator { height: 1px; background: #3a2d34; margin: 5px 8px; }
"""


class Tray(QObject):
    miniRequested = Signal(int, int)   # левый верхний угол мини-плеера
    showRequested = Signal()
    quitRequested = Signal()
    optionsChanged = Signal()
    widgetRequested = Signal()

    def __init__(self, player, icon: QIcon):
        super().__init__()
        self._player = player
        self._action = 0
        self._notify = False
        self._texts = ["Play", "Pause", "Next", "Previous", "Open Lily", "Quit", "Nothing playing", "Desktop widget"]
        self._icon = QSystemTrayIcon(icon, self)
        self._menu = QMenu()
        self._menu.setStyleSheet(MENU_STYLE)
        self._head = self._menu.addAction("")
        self._head.setEnabled(False)
        self._menu.addSeparator()
        self._toggle = self._menu.addAction("")
        self._next = self._menu.addAction("")
        self._prev = self._menu.addAction("")
        self._menu.addSeparator()
        self._open = self._menu.addAction("")
        self._widget = self._menu.addAction("")
        self._quit = self._menu.addAction("")
        self._toggle.triggered.connect(lambda: player.toggle())
        self._next.triggered.connect(lambda: player.next())
        self._prev.triggered.connect(lambda: player.previous())
        self._open.triggered.connect(self.showRequested)
        self._widget.triggered.connect(self.widgetRequested)
        self._quit.triggered.connect(self.quitRequested)
        self._menu.aboutToShow.connect(self._refresh)
        self._icon.setContextMenu(self._menu)
        self._icon.activated.connect(self._activated)
        self._icon.setToolTip("Lily Player")
        # одиночный клик ждёт: вдруг это начало двойного
        self._click = QTimer(self)
        self._click.setSingleShot(True)
        self._click.timeout.connect(self._single)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._icon.show()

    # --- настройки
    def _get_action(self):
        return self._action

    def _set_action(self, value):
        if value != self._action:
            self._action = value
            self.optionsChanged.emit()

    def _get_notify(self):
        return self._notify

    def _set_notify(self, value):
        if value != self._notify:
            self._notify = value
            self.optionsChanged.emit()

    clickAction = Property(int, _get_action, _set_action, notify=optionsChanged)
    notifyOnTrack = Property(bool, _get_notify, _set_notify, notify=optionsChanged)

    @Property(bool, constant=True)
    def available(self):
        return QSystemTrayIcon.isSystemTrayAvailable()

    # --- меню и подсказка
    def _refresh(self):
        title = self._player._current().get("title", "")
        self._head.setText(title or self._texts[6])
        self._toggle.setText(self._texts[1] if self._player.playing else self._texts[0])

    @Slot("QVariantList")
    def setTexts(self, texts):
        """Порядок: играть, пауза, дальше, назад, открыть, выйти, ничего не играет."""
        self._texts = [str(t) for t in texts]
        for action, i in ((self._next, 2), (self._prev, 3), (self._open, 4), (self._quit, 5), (self._widget, 7)):
            action.setText(self._texts[i])
        self._refresh()

    @Slot(str)
    def setTitle(self, title):
        self._icon.setToolTip(title[:120] or "Lily Player")

    @Slot(str, str)
    def hint(self, title, text):
        """Подсказка при уходе в трей: показывается всегда, не зависит от «Уведомлять о треке»."""
        if QSystemTrayIcon.supportsMessages():
            self._icon.showMessage(title, text, self._icon.icon(), 6000)

    @Slot(str, str)
    def notify(self, title, artist):
        if self._notify and title and QSystemTrayIcon.supportsMessages():
            self._icon.showMessage(title, artist or " ", self._icon.icon(), 3500)

    # --- клики
    def _activated(self, reason):
        R = QSystemTrayIcon.ActivationReason
        if reason == R.Trigger:
            self._click.start(QApplication.doubleClickInterval())
        elif reason == R.DoubleClick:
            self._click.stop()
            self.showRequested.emit()
        elif reason == R.MiddleClick:
            self._player.toggle()

    def _single(self):
        if self._action == 1:
            self.showRequested.emit()
        elif self._action == 2:
            self._player.toggle()
        else:
            x, y = self.spot(340, 120, True)
            self.miniRequested.emit(x, y)

    @Slot(int, int, bool, result="QVariantList")
    def spot(self, width, height, from_cursor=False):
        """Где показать окно width x height, чтобы оно было у значка и не уехало за экран."""
        icon = self._icon.geometry()
        if not icon.isEmpty():
            point = icon.center()
        elif from_cursor:
            point = QCursor.pos()
        else:
            point = None
        screen = (QGuiApplication.screenAt(point) if point else None) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        if point is None:
            point = area.bottomRight()
        x = max(area.left() + 8, min(point.x() - width // 2, area.right() - width - 8))
        # над панелью задач, а если она сверху — под ней
        y = area.bottom() - height - 8 if point.y() > area.center().y() else area.top() + 8
        return [x, y]

    def hide(self):
        self._icon.hide()
