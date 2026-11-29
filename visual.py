"""Слушает играющий звук для «живой лилии»: общая громкость, бас и удары."""
import math

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtMultimedia import QAudioBufferOutput, QAudioFormat

FORMATS = {   # формат Qt: (тип memoryview, ноль, полная шкала)
    QAudioFormat.SampleFormat.UInt8: ("B", 128, 128),
    QAudioFormat.SampleFormat.Int16: ("h", 0, 32768),
    QAudioFormat.SampleFormat.Int32: ("i", 0, 2147483648),
    QAudioFormat.SampleFormat.Float: ("f", 0, 1),
}


class Meter:
    """Чистая математика без Qt: на входе отсчёты -1..1, на выходе 0..1."""

    def __init__(self):
        self.reset()

    def reset(self):
        self._low = 0.0
        self._peak_bass = self._peak_level = 0.05
        self._average = 0.0
        self._since_beat = 1.0
        self.bass = self.level = 0.0

    def feed(self, samples, rate) -> bool:
        """True, если в этом куске был удар."""
        if not samples:
            return False
        seconds = len(samples) / rate
        alpha = 1 - math.exp(-2 * math.pi * 150 / rate)   # всё выше ~150 Гц срезаем
        low, low_power, power = self._low, 0.0, 0.0
        for x in samples:
            low += alpha * (x - low)
            low_power += low * low
            power += x * x
        self._low = low
        bass, level = (math.sqrt(p / len(samples)) for p in (low_power, power))
        # подстраиваемся под трек: тихие записи тоже должны оживлять цветок
        fade = 0.8 ** seconds
        self._peak_bass = max(bass, self._peak_bass * fade, 0.03)
        self._peak_level = max(level, self._peak_level * fade, 0.04)
        self.bass = (bass / self._peak_bass) ** 2
        self.level = level / self._peak_level
        self._since_beat += seconds
        beat = self.bass > 0.5 and self.bass > self._average + 0.2 and self._since_beat > 0.3
        if beat:
            self._since_beat = 0.0
        self._average += (self.bass - self._average) * min(1.0, seconds * 4)
        return beat


class Visualizer(QObject):
    changed = Signal()
    activeChanged = Signal()
    beat = Signal()

    def __init__(self):
        super().__init__()
        self._meter = Meter()
        self._active = False
        self.output = QAudioBufferOutput(self)
        self.output.audioBufferReceived.connect(self._on_buffer)

    @Property(bool, notify=activeChanged)
    def active(self):
        return self._active

    @active.setter
    def active(self, value):
        if value != self._active:
            self._active = value
            self._meter.reset()
            self.activeChanged.emit()
            self.changed.emit()

    @Property(float, notify=changed)
    def bass(self):
        return self._meter.bass

    @Property(float, notify=changed)
    def level(self):
        return self._meter.level

    @Slot("QAudioBuffer")
    def _on_buffer(self, buffer):
        if not self._active:   # пока лилию не видно, ничего не считаем
            return
        form = buffer.format()
        kind = FORMATS.get(form.sampleFormat())
        if not kind or not buffer.byteCount():
            return
        code, zero, scale = kind
        rate, channels = form.sampleRate(), form.channelCount()
        step = max(1, rate // 4000)   # для баса хватает ~4000 отсчётов в секунду
        view = memoryview(buffer.constData()).cast("B").cast(code)
        samples = [(v - zero) / scale for v in view[::channels * step].tolist()]
        if self._meter.feed(samples, rate / step):
            self.beat.emit()
        self.changed.emit()
