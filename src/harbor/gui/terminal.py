"""A real terminal inside the desktop app: `ssh` in a pty, `pyte` keeps the screen.

The window paints the screen with a fixed-pitch font and forwards every key to
the process. Command shortcuts (⌘K, ⌘1, and the rest) still win, because Qt
handles shortcuts before the focused item sees a key.
"""

import os
import pty
import signal
import struct
import subprocess
import sys
import threading
from pathlib import Path

import pyte
from PySide6.QtCore import Property, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QPainter,
)
from PySide6.QtQuick import QQuickPaintedItem

BG = "#0b0d12"
FG = "#e2e8f0"
FONT_PIXELS = 13
PAD = 10

ANSI = {
    "black": "#1b1e27", "red": "#f87171", "green": "#4ade9a", "brown": "#f59e0b",
    "blue": "#60a5fa", "magenta": "#e879a0", "cyan": "#22d3ee", "white": "#e2e8f0",
    "brightblack": "#5b6478", "brightred": "#fca5a5", "brightgreen": "#86efac",
    "brightbrown": "#fcd34d", "brightblue": "#93c5fd", "brightmagenta": "#f9a8d4",
    "brightcyan": "#67e8f9", "brightwhite": "#f8fafc",
}
KEYS = {
    Qt.Key.Key_Return: b"\r", Qt.Key.Key_Enter: b"\r", Qt.Key.Key_Tab: b"\t",
    Qt.Key.Key_Backspace: b"\x7f", Qt.Key.Key_Escape: b"\x1b",
    Qt.Key.Key_Up: b"\x1b[A", Qt.Key.Key_Down: b"\x1b[B", Qt.Key.Key_Right: b"\x1b[C",
    Qt.Key.Key_Left: b"\x1b[D", Qt.Key.Key_Home: b"\x1b[H", Qt.Key.Key_End: b"\x1b[F",
    Qt.Key.Key_Delete: b"\x1b[3~", Qt.Key.Key_PageUp: b"\x1b[5~",
    Qt.Key.Key_PageDown: b"\x1b[6~", Qt.Key.Key_Backtab: b"\x1b[Z",
}
HEX = set("0123456789abcdefABCDEF")


def is_hex(value: str) -> bool:
    return len(value) == 6 and set(value) <= HEX


def color(name: str, default: str) -> QColor:
    """A pyte color name or `rrggbb` as a QColor."""
    if not name or name == "default":
        return QColor(default)
    if is_hex(name):
        return QColor(f"#{name}")
    return QColor(ANSI.get(name, default))


def bright(name: str) -> str:
    return name if name.startswith("bright") or name == "default" else f"bright{name}"


class TerminalItem(QQuickPaintedItem):
    """One pty, one screen. QML calls start(argv); keys work while it has focus."""

    connectedChanged = Signal()
    titleChanged = Signal()
    exited = Signal()
    leaveRequested = Signal()

    readData = Signal(int, bytes)
    ended = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFlag(QQuickPaintedItem.Flag.ItemIsFocusScope, True)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.setAntialiasing(False)
        self.screen = pyte.Screen(80, 24)
        self.stream = pyte.ByteStream(self.screen)
        self._connected = False
        self._title = "Console"
        self._process: subprocess.Popen | None = None
        self._fd: int | None = None
        self._thread: threading.Thread | None = None
        self._blink = True
        self._font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self._font.setPixelSize(FONT_PIXELS)
        self._font.setStyleHint(QFont.StyleHint.Monospace)
        self._metrics = QFontMetricsF(self._font)
        self._blinker = QTimer(self)
        self._blinker.setInterval(530)
        self._blinker.timeout.connect(self._tick)
        self.readData.connect(self._feed)
        self.ended.connect(self._ended)
        self.widthChanged.connect(self._resized)
        self.heightChanged.connect(self._resized)

    # What QML reads and calls

    @Property(bool, notify=connectedChanged)
    def connected(self) -> bool:
        return self._connected

    @Property(str, notify=titleChanged)
    def title(self) -> str:
        return self._title

    @Slot(list)
    def start(self, argv) -> None:
        """Run one command in a new pty. Replaces a session that is already running."""
        self.stop_session(quiet=True)
        argv = [str(word) for word in argv]
        if not argv:
            return
        self._title = Path(argv[0]).name
        self.titleChanged.emit()
        self.screen.reset()
        self.stream = pyte.ByteStream(self.screen)
        master, follower = pty.openpty()
        env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
        try:
            self._process = subprocess.Popen(argv, stdin=follower, stdout=follower,
                                             stderr=follower, env=env, start_new_session=True)
        finally:
            os.close(follower)
        self._fd = master
        self._connected = True
        self.connectedChanged.emit()
        self._resized()
        self._thread = threading.Thread(target=self._read, name="harbor-terminal", daemon=True)
        self._thread.start()
        self.forceActiveFocus()
        self._blinker.start()
        self.update()

    @Slot()
    def stop(self) -> None:
        self.stop_session()

    def stop_session(self, quiet: bool = False) -> None:
        """End the process. The reader owns the pty, so it closes the fd after EOF."""
        self._blinker.stop()
        if self._process and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None
        if self._fd is not None and (self._thread is None or not self._thread.is_alive()):
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
        was = self._connected
        self._connected = False
        self.update()
        if was:
            self.connectedChanged.emit()
            if not quiet:
                self.exited.emit()

    # The pty

    def _read(self) -> None:
        fd = self._fd
        while fd is not None:
            try:
                data = os.read(fd, 65536)
            except OSError:
                break
            if not data:
                break
            self.readData.emit(fd, data)
        try:
            os.close(fd)
        except OSError:
            pass
        self.ended.emit(fd)

    def _feed(self, fd: int, data: bytes) -> None:
        if fd != self._fd:
            return
        self.stream.feed(data)
        self.update()

    def _ended(self, fd: int) -> None:
        if fd != self._fd:
            return
        self._fd = None
        self._process = None
        if self._connected:
            self._connected = False
            self.connectedChanged.emit()
            self.exited.emit()
        self.update()

    def _resized(self) -> None:
        columns = max(int((self.width() - 2 * PAD) / self._metrics.horizontalAdvance("M")), 20)
        lines = max(int((self.height() - 2 * PAD) / self._metrics.height()), 5)
        if (lines, columns) == (self.screen.lines, self.screen.columns):
            return
        self.screen.resize(lines, columns)
        if self._fd is not None and self._process:
            try:
                import fcntl
                import termios
                size = struct.pack("HHHH", lines, columns, 0, 0)
                fcntl.ioctl(self._fd, termios.TIOCSWINSZ, size)
                self._process.send_signal(signal.SIGWINCH)
            except OSError:
                pass
        self.update()

    def _write(self, data: bytes) -> None:
        if data and self._fd is not None:
            try:
                os.write(self._fd, data)
            except OSError:
                pass

    # Keys

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            self._write(QGuiApplication.clipboard().text().encode())
            event.accept()
            return
        control = (Qt.KeyboardModifier.MetaModifier if sys.platform == "darwin"
                   else Qt.KeyboardModifier.ControlModifier)
        if event.modifiers() & control:
            key = event.key()
            if key == Qt.Key.Key_BracketRight:
                self.leaveRequested.emit()
                event.accept()
                return
            letter = int(key) - int(Qt.Key.Key_A) + 1
            if 1 <= letter <= 26:
                self._write(bytes([letter]))
                event.accept()
                return
        if event.key() in KEYS:
            self._write(KEYS[event.key()])
            event.accept()
            return
        text = event.text()
        if text and not event.modifiers() & Qt.KeyboardModifier.MetaModifier:
            self._write(text.encode())
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        self.forceActiveFocus()
        super().mousePressEvent(event)

    # Painting

    def _tick(self) -> None:
        self._blink = not self._blink
        self.update()

    def paint(self, painter: QPainter) -> None:
        painter.fillRect(self.contentsBoundingRect(), QColor(BG))
        painter.setFont(self._font)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        cell_w, line_h = self._metrics.horizontalAdvance("M"), self._metrics.height()
        ascent = self._metrics.ascent()
        for y in range(self.screen.lines):
            row = self.screen.buffer[y]
            x = 0
            while x < self.screen.columns:
                char = row[x]
                fg_name = bright(char.fg) if char.bold and char.fg != "default" else char.fg
                fg = color(fg_name, FG)
                bg = color(char.bg, BG)
                if char.reverse:
                    fg, bg = bg, fg
                start = x
                x += 1
                while x < self.screen.columns:
                    nxt = row[x]
                    nxt_fg = bright(nxt.fg) if nxt.bold and nxt.fg != "default" else nxt.fg
                    if (nxt_fg, nxt.bg, nxt.bold, nxt.italics, nxt.underscore,
                            nxt.reverse) != (fg_name, char.bg, char.bold, char.italics,
                                             char.underscore, char.reverse):
                        break
                    x += 1
                left, top = PAD + start * cell_w, PAD + y * line_h
                if bg.name() != BG:
                    painter.fillRect(QRectF(left, top, (x - start) * cell_w, line_h), bg)
                painter.setFont(self._font_for(char))
                painter.setPen(fg)
                text = "".join(row[i].data for i in range(start, x))
                painter.drawText(QRectF(left, top, (x - start) * cell_w + 1, line_h),
                                 int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                                 text)
        self._paint_cursor(painter, cell_w, line_h, ascent)

    def _font_for(self, char) -> QFont:
        if not (char.bold or char.italics):
            return self._font
        font = QFont(self._font)
        font.setBold(bool(char.bold))
        font.setItalic(bool(char.italics))
        return font

    def _paint_cursor(self, painter: QPainter, cell_w: float, line_h: float,
                      ascent: float) -> None:
        cursor = self.screen.cursor
        if not (self.hasActiveFocus() and self._blink and not cursor.hidden):
            return
        if not (0 <= cursor.x < self.screen.columns and 0 <= cursor.y < self.screen.lines):
            return
        left, top = PAD + cursor.x * cell_w, PAD + cursor.y * line_h
        painter.fillRect(QRectF(left, top, cell_w, line_h), QColor(246, 211, 101, 150))
        char = self.screen.buffer[cursor.y][cursor.x]
        painter.setFont(self._font)
        painter.setPen(QColor(BG))
        painter.drawText(QRectF(left, top, cell_w + 1, line_h),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         char.data)
