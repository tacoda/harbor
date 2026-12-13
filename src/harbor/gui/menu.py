"""The native macOS menu bar.

QML's own MenuBar gets its own context, where the window's context properties
are not available, so the menus are built here and send commands back to the
QML window through one signal. A parentless QMenuBar becomes the global menu
bar on macOS.
"""

import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import QMenuBar


def selected(bridge) -> dict:
    return bridge.property("selected") or {}


class HarborMenu:
    def __init__(self, app, bridge):
        self.app, self.bridge = app, bridge
        self.bar = QMenuBar()
        self.bar.setNativeMenuBar(True)
        self.dynamic: list[tuple[QAction, object]] = []
        self._build()
        bridge.selectedChanged.connect(self.refresh)
        bridge.agentsChanged.connect(self.refresh)
        self.refresh()

    def command(self, kind: str, arg: str = ""):
        def run():
            self.bridge.menuCommand.emit(kind, arg)
        return run

    def add(self, menu, text, handler, shortcut=None, needs=None, role=None):
        action = QAction(text, self.bar)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        if role is not None:
            action.setMenuRole(role)
        action.triggered.connect(handler)
        menu.addAction(action)
        if needs is not None:
            self.dynamic.append((action, needs))
        return action

    def _build(self) -> None:
        bridge = self.bridge
        has = lambda: bool(bridge.property("hasSelection"))
        agent = lambda: bool(selected(bridge).get("agentId"))
        running = lambda: bool(selected(bridge).get("running"))

        app_menu = self.bar.addMenu("Harbor")
        self.add(app_menu, "About Harbor", self.command("about"),
                 role=QAction.MenuRole.AboutRole)
        self.add(app_menu, "Settings…", self.command("settings"), shortcut="Ctrl+,",
                 role=QAction.MenuRole.PreferencesRole)
        app_menu.addSeparator()
        self.add(app_menu, "Open Config File…", lambda: bridge.openConfig())
        self.add(app_menu, "Open Logs Folder", lambda: bridge.openLogs())
        app_menu.addSeparator()
        self.add(app_menu, "Quit Harbor", lambda: self.app.quit(),
                 shortcut=QKeySequence.StandardKey.Quit, role=QAction.MenuRole.QuitRole)

        file_menu = self.bar.addMenu("File")
        self.add(file_menu, "New Agent…", self.command("new"),
                 shortcut=QKeySequence.StandardKey.New)
        self.add(file_menu, "Saved Snapshots…", self.command("snapshots"),
                 shortcut="Ctrl+Shift+S")
        self.add(file_menu, "Orders…", self.command("orders"), shortcut="Ctrl+L")
        self.add(file_menu, "Rebuild Base Image…", self.command("rebuild"))
        file_menu.addSeparator()
        self.add(file_menu, "Refresh", lambda: bridge.refresh(), shortcut="Ctrl+R")

        agent_menu = self.bar.addMenu("Agent")
        self.add(agent_menu, "Prompt…", self.command("prompt"), shortcut="Ctrl+Return",
                 needs=agent)
        self.add(agent_menu, "Steer Running Turn…", self.command("steer"),
                 shortcut="Ctrl+Alt+Return", needs=running)
        self.add(agent_menu, "Interrupt Agent", lambda: bridge.interruptSelected(), shortcut="Ctrl+.",
                 needs=running)
        agent_menu.addSeparator()
        self.add(agent_menu, "Console", self.command("console"), shortcut="Ctrl+T", needs=agent)
        self.add(agent_menu, "Open Sandbox Desktop", lambda: bridge.openDesktop(), needs=has)
        self.add(agent_menu, "Serve for UAT", lambda: bridge.openUat(), needs=has)
        agent_menu.addSeparator()
        self.add(agent_menu, "Copy Sandbox ID", lambda: bridge.copyAgentId(), needs=has)
        self.add(agent_menu, "Delete Agent…", self.command("delete"),
                 shortcut="Ctrl+Backspace", needs=has)

        view_menu = self.bar.addMenu("View")
        self.add(view_menu, "Conversation", self.command("tab", "conversation"), shortcut="Ctrl+1")
        self.add(view_menu, "Artifacts", self.command("tab", "artifacts"), shortcut="Ctrl+2")
        self.add(view_menu, "Console Tab", self.command("tab", "console"), shortcut="Ctrl+3")
        view_menu.addSeparator()
        self.add(view_menu, "Harbor Control Plane", self.command("harbor"),
                 shortcut="Ctrl+Shift+H")
        self.add(view_menu, "Agents View", self.command("agents"), shortcut="Ctrl+Shift+A",
                 needs=lambda: bool(bridge.property("harborBoats")))
        view_menu.addSeparator()
        self.add(view_menu, "Search Agents", self.command("search"),
                 shortcut=QKeySequence.StandardKey.Find)
        self.add(view_menu, "Find Agent or Command…", self.command("palette"),
                 shortcut="Ctrl+K")
        self.add(view_menu, "Command Palette…", self.command("commands"),
                 shortcut="Ctrl+P")

        help_menu = self.bar.addMenu("Help")
        self.add(help_menu, "Harbor on GitHub",
                 lambda: QDesktopServices.openUrl(QUrl("https://github.com/tacoda/harbor")))
        self.add(help_menu, "Boat Dashboard",
                 lambda: QDesktopServices.openUrl(QUrl("https://boat.dev/dashboard")))

    def refresh(self) -> None:
        for action, needs in self.dynamic:
            action.setEnabled(bool(needs()))


def build_menu(app, bridge) -> HarborMenu | None:
    if sys.platform != "darwin":
        return None
    menu = HarborMenu(app, bridge)
    menu.bar.show()
    return menu
