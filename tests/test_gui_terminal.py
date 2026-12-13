import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from harbor.gui.terminal import TerminalItem


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_a_shell_runs_in_the_pty_and_its_screen_keeps_the_output(qapp):
    terminal = TerminalItem()
    terminal.setWidth(640)
    terminal.setHeight(320)
    terminal.start(["bash", "--norc", "--noprofile", "-i"])
    try:
        terminal._write(b"printf '\\nTERMOK\\n'\n")
        deadline = time.monotonic() + 5
        found = False
        while time.monotonic() < deadline and not found:
            qapp.processEvents()
            time.sleep(0.02)
            found = any(line.strip() == "TERMOK" for line in terminal.screen.display)
        assert found
    finally:
        terminal.stop()
        qapp.processEvents()
