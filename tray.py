"""Значок в трее. Мини-плеер рисуется в QML, здесь только значок и меню."""
from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


class Tray(QObject):
    miniRequested = Signal(int, int)   # где был курсор
    showRequested = Signal()
    quitRequested = Signal()

    def __init__(self, player, icon: QIcon):
        super().__init__()
        self._icon = QSystemTrayIcon(icon, self)
        self._menu = QMenu()
        actions = (player.toggle, player.next, player.previous,
                   self.showRequested.emit, self.quitRequested.emit)
        self._actions = []
        for call in actions:
            action = self._menu.addAction("")
            action.triggered.connect(lambda _=False, call=call: call())
            self._actions.append(action)
        self._icon.setContextMenu(self._menu)
        self._icon.activated.connect(self._activated)
        self._icon.setToolTip("Lily Player")
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._icon.show()

    def _activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.showRequested.emit()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            position = QCursor.pos()
            self.miniRequested.emit(position.x(), position.y())

    @Property(bool, constant=True)
    def available(self):
        return QSystemTrayIcon.isSystemTrayAvailable()

    @Slot("QVariantList")
    def setTexts(self, texts):
        for action, text in zip(self._actions, texts):
            action.setText(str(text))

    @Slot(str)
    def setTitle(self, title):
        self._icon.setToolTip(title[:120] or "Lily Player")

    def hide(self):
        self._icon.hide()
