"""Следит за мышью и клавиатурой внутри окна — для «ночного сада»."""
from PySide6.QtCore import Property, QEvent, QObject, QPointF, Signal


class Activity(QObject):
    active = Signal()          # пользователь что-то сделал
    sleepingChanged = Signal()

    def __init__(self):
        super().__init__()
        self._sleeping = False
        self._last = QPointF()

    @Property(bool, notify=sleepingChanged)
    def sleeping(self):
        return self._sleeping

    @sleeping.setter
    def sleeping(self, value):
        if value != self._sleeping:
            self._sleeping = value
            self.sleepingChanged.emit()

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.MouseMove:
            position = event.globalPosition()
            if (position - self._last).manhattanLength() > 6:  # дрожание мыши не в счёт
                self._last = position
                self.active.emit()
        elif kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress,
                      QEvent.Type.MouseButtonPress, QEvent.Type.Wheel):
            swallow = self._sleeping  # первое нажатие только будит
            self.active.emit()
            if swallow:
                event.accept()
                return True
        return False
