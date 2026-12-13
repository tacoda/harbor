"""The window's one Python object: selection, Boat calls, and what QML binds to.

The app keeps the TUI's rules: the highlighted agent is the target, the same
status words apply, artifacts load only when their tab is opened, and a stopped
sandbox is woken only when something needs it up.
"""

import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import replace
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from harbor import orderlist, remote
from harbor.artifacts_pane import DOWNLOADS, local_name
from harbor.base import BaseBuild
from harbor.config import CONFIG_PATH, Settings, load, save_form
from harbor.core import Order, error_text, is_text_document, parse_repo
from harbor.live_feed import LiveFeed
from harbor.logs import LOGS, save_logs
from harbor.view import Pick

from . import support
from .jobs import Jobs
from .models import DictModel, TranscriptModel

AGENT_FIELDS = ("boxId", "agentId", "task", "repo", "harness", "model", "status",
                "statusLabel", "running", "asks", "live", "stopSoon", "cost", "sandbox",
                "state", "issue", "age", "baseBuilding")
CACHE_LIMIT = 500


def schedule_normalize(every, at, days):
    from harbor.schedule import normalize
    return normalize(every, at, days)


def schedule_summary(every, at, days) -> str:
    from harbor.schedule import summarize
    return summarize(every, at, days)


def when_text(moment, now) -> str:
    if moment is None:
        return ""
    if moment.date() == now.date():
        return f"today {moment:%H:%M}"
    if (moment.date() - now.date()).days == 1:
        return f"tomorrow {moment:%H:%M}"
    return f"{moment:%a %d %b %H:%M}"


def app_version() -> str:
    try:
        return version("harbor-tui")
    except PackageNotFoundError:
        return "0.7.0"


class TranscriptWorker(QObject):
    """One agent's history, then its live stream. Runs on its own daemon thread."""

    history = Signal(int, object)
    batch = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, boat, box_id: str, agent_id: str, live: bool, generation: int):
        super().__init__()
        self.boat, self.box_id, self.agent_id = boat, box_id, agent_id
        self.live, self.generation = live, generation
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def run(self) -> None:
        try:
            rows = [(key, line.kind, line.text)
                    for key, line in self.boat.events(self.box_id, self.agent_id)]
            self.history.emit(self.generation, rows)
            if not self.live:
                return
            buffered, last = [], time.monotonic()
            for key, line, replaces in self.boat.follow(self.box_id, self.agent_id):
                if self.cancelled:
                    return
                buffered.append((key, line.kind, line.text, tuple(replaces)))
                if time.monotonic() - last >= 0.05:
                    self.batch.emit(self.generation, buffered)
                    buffered, last = [], time.monotonic()
            if buffered:
                self.batch.emit(self.generation, buffered)
        except Exception as error:  # noqa: BLE001 - shown in the transcript
            if not self.cancelled:
                self.failed.emit(self.generation, error_text(error))


class Bridge(QObject):
    # Signals QML connects to
    agentsChanged = Signal()
    selectedChanged = Signal()
    resultsChanged = Signal()
    artifactsChanged = Signal()
    artifactChanged = Signal()
    snapshotsChanged = Signal()
    defaultsChanged = Signal()
    reposChanged = Signal()
    busyChanged = Signal()
    toast = Signal(str, str)
    newAgentFailed = Signal(str)
    newAgentRequested = Signal(str)
    agentStarted = Signal(str)
    deleteReady = Signal(str)
    uatReady = Signal(str, str)
    consoleReady = Signal(list)
    baseProgress = Signal(str)
    baseBuildingChanged = Signal()
    liveChanged = Signal()
    settingsChanged = Signal()
    liveEvent = Signal()
    menuCommand = Signal(str, str)
    ordersChanged = Signal()
    harborChanged = Signal()
    orderLog = Signal(str)

    def __init__(self, boat, settings: Settings, parent: QObject | None = None,
                 autostart: bool = True):
        super().__init__(parent)
        self.boat, self.settings = boat, settings
        self._agents = DictModel(AGENT_FIELDS, "boxId", self)
        self._transcript = TranscriptModel(self)
        self._jobs = Jobs(parent=self)
        self._fleet: list[Pick] = []
        self._selected_id = ""
        self._selected: dict = {}
        self._results: list[dict] = []
        self._artifacts: list[dict] = []
        self._artifact: dict = {}
        self._artifact_items = []
        self._snapshots: list[dict] = []
        self._repos: list[str] = []
        self._repos_loaded = False
        self._repos_loading = False
        self._repos_error = ""
        self._snapshots_loading = False
        self._summary = "all quiet"
        self._choices: list[dict] = []
        self._harbor_boats: list[dict] = []
        self._fleet_loaded_once = False
        self._search = ""
        self._busy = False
        self._refreshing = False
        self._again = False
        self._last_error = ""
        self._results_cache: OrderedDict = OrderedDict()
        self._cache_lock = threading.Lock()
        self._saved: set[tuple] = set()
        self._artifacts_loaded_for = ""
        self._delete_id = ""
        self._stream_generation = 0
        self._stream_worker: TranscriptWorker | None = None
        self._stream_live = False
        self._live: LiveFeed | None = None
        self._live_starting = False
        self._orders = orderlist.OrderList()
        self._orders_error = ""
        self._orders_busy = False
        self._scheduler_lock = None
        self._scheduler_timer = QTimer(self)
        self._scheduler_timer.setInterval(30000)
        self._scheduler_timer.timeout.connect(self._check_orders)
        self._settings_form = settings.form()
        self._base_building = False
        self._closing = False
        self._last = {"provider": settings.default_provider, "model": settings.default_model,
                      "snapshot": settings.snapshot or ""}
        self.liveEvent.connect(self._on_live_event)

        self._timer = QTimer(self)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(lambda: self._refresh(manual=False))
        if autostart:
            self._timer.start()
            QTimer.singleShot(0, self.bootstrap)

    # Lifecycle

    @Slot()
    def bootstrap(self) -> None:
        self._refresh(manual=True)
        self.load_repos()
        self.loadSnapshots()
        if self.settings.live_events:
            self.start_live()

    @Slot(result=str)
    def reloadSettings(self) -> str:
        """Read the config file again. Returns a problem, or empty when it read."""
        try:
            settings = load()
            if settings.git:
                settings.identity()
        except (ValueError, OSError) as error:
            return error_text(error)
        self._adopt(settings)
        return ""

    @Slot("QVariantMap", result=str)
    def saveSettings(self, values: dict) -> str:
        """Validate and write the config, then make the new settings live."""
        try:
            settings = save_form(dict(values))
        except (ValueError, OSError) as error:
            return error_text(error)
        old = self.settings
        self._adopt(settings)
        self.load_repos(force=True)
        if (old.token_env, old.base_url) != (settings.token_env, settings.base_url):
            self.toast.emit("Settings saved. Restart Harbor to change the Boat connection.",
                            "warning")
        else:
            self.toast.emit("Settings saved.", "success")
        return ""

    def _adopt(self, settings: Settings) -> None:
        """Make new settings live: identity, live events, and the form."""
        old = self.settings
        self.settings = settings
        self._settings_form = settings.form()
        if settings.snapshot and not self._last["snapshot"]:
            self._last["snapshot"] = settings.snapshot
        if not self._last["provider"] or self._last["provider"] == old.default_provider:
            self._last["provider"] = settings.default_provider
        if not self._last["model"] or self._last["model"] == old.default_model:
            self._last["model"] = settings.default_model
        if settings.git is not None or old.git is not None:
            try:
                self.boat.identity = settings.identity()
            except ValueError:
                pass
        if settings.live_events and not self._live and not self._live_starting:
            self.start_live()
        elif not settings.live_events and self._live:
            self.stop_live()
        self.settingsChanged.emit()
        self.defaultsChanged.emit()

    @Slot()
    def shutdown(self) -> None:
        self._closing = True
        self._timer.stop()
        self._scheduler_timer.stop()
        if self._scheduler_lock:
            self._scheduler_lock.release()
            self._scheduler_lock = None
        self._stream_generation += 1
        if self._stream_worker:
            self._stream_worker.cancel()
        self.stop_live()
        self._jobs.shutdown()

    # Properties QML reads

    agentsModel = Property(QObject, lambda self: self._agents, constant=True)
    transcriptModel = Property(QObject, lambda self: self._transcript, constant=True)
    summary = Property(str, lambda self: self._summary, notify=agentsChanged)
    agentChoices = Property("QVariantList", lambda self: self._choices, notify=agentsChanged)
    agentCount = Property(int, lambda self: self._agents.rowCount(), notify=agentsChanged)
    fleetLoaded = Property(bool, lambda self: self._fleet_loaded_once, notify=agentsChanged)
    harborBoats = Property("QVariantList", lambda self: self._harbor_boats,
                           notify=harborChanged)
    selected = Property("QVariantMap", lambda self: self._selected, notify=selectedChanged)
    selectedId = Property(str, lambda self: self._selected_id, notify=selectedChanged)
    hasSelection = Property(bool, lambda self: bool(self._selected), notify=selectedChanged)
    results = Property("QVariantList", lambda self: self._results, notify=resultsChanged)
    artifacts = Property("QVariantList", lambda self: self._artifacts, notify=artifactsChanged)
    artifact = Property("QVariantMap", lambda self: self._artifact, notify=artifactChanged)
    snapshots = Property("QVariantList", lambda self: self._snapshots, notify=snapshotsChanged)
    reposError = Property(str, lambda self: self._repos_error, notify=reposChanged)
    repos = Property("QVariantList", lambda self: self._repos, notify=reposChanged)
    reposLoading = Property(bool, lambda self: self._repos_loading, notify=reposChanged)
    snapshotsLoading = Property(bool, lambda self: self._snapshots_loading,
                                notify=snapshotsChanged)
    busy = Property(bool, lambda self: self._busy, notify=busyChanged)
    search = Property(str, lambda self: self._search, notify=agentsChanged)
    providers = Property("QVariantList", lambda self: list(self.boat.providers), constant=True)
    providerChoices = Property("QVariantList", lambda self: list(
        self.settings.provider_choices or self.boat.providers), notify=settingsChanged)
    defaultProvider = Property(str, lambda self: self.settings.default_provider,
                               notify=settingsChanged)
    defaultModel = Property(str, lambda self: self.settings.default_model,
                            notify=settingsChanged)
    lastProvider = Property(str, lambda self: self._last["provider"], notify=defaultsChanged)
    lastModel = Property(str, lambda self: self._last["model"], notify=defaultsChanged)
    lastSnapshot = Property(str, lambda self: self._last["snapshot"], notify=defaultsChanged)
    settingsForm = Property("QVariantMap", lambda self: self._settings_form, notify=settingsChanged)
    orders = Property("QVariantList", lambda self: self._order_rows(), notify=ordersChanged)
    orderListForm = Property("QVariantMap", lambda self: self._order_list_form(),
                             notify=ordersChanged)
    ordersError = Property(str, lambda self: self._orders_error, notify=ordersChanged)
    ordersBusy = Property(bool, lambda self: self._orders_busy, notify=ordersChanged)
    schedulerActive = Property(bool, lambda self: bool(
        self._scheduler_lock and self._scheduler_lock.active), notify=ordersChanged)
    ordersPath = Property(str, lambda self: str(orderlist.ORDER_LIST_PATH), constant=True)
    baseBuilding = Property(bool, lambda self: self._base_building,
                            notify=baseBuildingChanged)
    liveOn = Property(bool, lambda self: self._live is not None, notify=liveChanged)
    version = Property(str, lambda self: app_version(), constant=True)
    configPath = Property(str, lambda self: str(CONFIG_PATH), constant=True)
    logsPath = Property(str, lambda self: str(LOGS), constant=True)
    downloadsPath = Property(str, lambda self: str(DOWNLOADS), constant=True)

    # Refresh

    @Slot()
    def refresh(self) -> None:
        self._refresh(manual=True)

    def _refresh(self, manual: bool) -> None:
        if self._refreshing:
            self._again = True
            return
        self._refreshing = True
        if manual:
            self._busy = True
            self.busyChanged.emit()
        self._jobs.submit(self._load_fleet, self._fleet_loaded, self._refresh_failed)

    def _load_fleet(self) -> list[Pick]:
        fleet = []
        for box in self.boat.boxes():
            agent = self.boat.agent_of(box)
            if agent:
                key = (agent.id, agent.prompts, agent.running)
                with self._cache_lock:
                    cached = self._results_cache.get(key)
                if cached is None:
                    cached = tuple(self.boat.results(box.id, agent.id))
                    with self._cache_lock:
                        self._results_cache[key] = cached
                        while len(self._results_cache) > CACHE_LIMIT:
                            self._results_cache.popitem(last=False)
                agent = replace(agent, results=cached)
            fleet.append(Pick(box, agent))
        return fleet

    def _fleet_loaded(self, fleet: list[Pick]) -> None:
        self._fleet_loaded_once = True
        self._refreshing = False
        self._busy = False
        self._last_error = ""
        self._fleet = fleet
        self._refresh_agents()
        self._save_finished(fleet)
        if self._selected_id and self._pick() is None:
            self._selected_id = ""
            self._selected = {}
            self._results = []
            self._start_transcript()
            self.selectedChanged.emit()
            self.resultsChanged.emit()
        if not self._selected_id and fleet:
            self.selectAgent(fleet[0].box.id)
        elif self._selected_id:
            self._sync_selected()
        self.busyChanged.emit()
        self.agentsChanged.emit()
        if self._again:
            self._again = False
            QTimer.singleShot(0, lambda: self._refresh(manual=False))

    def _refresh_failed(self, message: str) -> None:
        self._refreshing = False
        self._busy = False
        self.busyChanged.emit()
        if message != self._last_error:
            self._last_error = message
            self.toast.emit(message, "error")

    def _refresh_agents(self) -> None:
        rows = [support.agent_row(pick) for pick in self._fleet if self._matches(pick)]
        self._agents.set_rows(rows)
        self._summary = support.summary(self._fleet)
        boats = support.harbor_rows(self._fleet)
        key = lambda boat: (boat["boxId"], boat["zone"], boat["slot"], boat["count"],
                            boat["status"], boat["task"], boat["repo"], boat["harness"],
                            boat["model"], boat["statusLabel"], boat["live"],
                            boat["stopSoon"])
        if [key(boat) for boat in boats] != [key(boat) for boat in self._harbor_boats]:
            self._harbor_boats = boats
            self.harborChanged.emit()
        self._choices = [{"title": row["task"], "hint": f'{row["statusLabel"]} · {row["repo"]}',
                          "boxId": row["boxId"]} for row in rows]

    def _matches(self, pick: Pick) -> bool:
        if not self._search:
            return True
        row = support.agent_row(pick)
        haystack = " ".join(str(row[key]) for key in
                            ("task", "repo", "harness", "sandbox", "statusLabel")).lower()
        return all(word in haystack for word in self._search.split())

    @Slot(str, result=int)
    def agentIndex(self, box_id: str) -> int:
        for i, row in enumerate(self._agents.rows):
            if row.get("boxId") == box_id:
                return i
        return -1

    @Slot(result=str)
    def transcriptText(self) -> str:
        return self._transcript.text()

    @Slot(str)
    def setSearch(self, text: str) -> None:
        self._search = text.strip().lower()
        self._refresh_agents()
        self.agentsChanged.emit()

    @Slot()
    def clearSearch(self) -> None:
        self.setSearch("")

    def _save_finished(self, fleet: list[Pick]) -> None:
        for pick in fleet:
            agent = pick.agent
            if not agent or agent.running:
                continue
            key = (pick.box.id, agent.id, agent.prompts, len(agent.results))
            if key in self._saved:
                continue
            self._saved.add(key)
            if len(self._saved) > 1000:
                self._saved = set(list(self._saved)[-500:])
            self._jobs.submit(lambda p=pick: save_logs(self.boat, p, LOGS),
                              None, lambda message: None)

    # Selection

    def _pick(self) -> Pick | None:
        return next((pick for pick in self._fleet if pick.box.id == self._selected_id), None)

    @Slot(str)
    def selectAgent(self, box_id: str) -> None:
        if box_id == self._selected_id:
            return
        self._selected_id = str(box_id)
        self._artifacts_loaded_for = ""
        self._artifacts = []
        self._artifact = {}
        self._artifact_items = []
        self._results = []
        self._start_transcript()
        self._sync_selected(force=True)
        self.artifactsChanged.emit()
        self.artifactChanged.emit()
        self.selectedChanged.emit()

    def _sync_selected(self, force: bool = False) -> None:
        pick = self._pick()
        if pick is None:
            changed = bool(self._selected)
            self._selected, self._results = {}, []
            if force or changed:
                self.selectedChanged.emit()
                self.resultsChanged.emit()
            return
        detail = support.selected_detail(pick)
        results = support.result_rows(pick)
        selected_changed = detail != self._selected
        if force or selected_changed:
            self._selected = detail
            self.selectedChanged.emit()
        if force or results != self._results:
            self._results = results
            self.resultsChanged.emit()
        if pick.box.live != self._stream_live:
            self._start_transcript()

    # Transcript

    def _start_transcript(self) -> None:
        self._stream_generation += 1
        generation = self._stream_generation
        if self._stream_worker:
            self._stream_worker.cancel()
            self._stream_worker = None
        self._transcript.reset_rows([])
        pick = self._pick()
        if pick is None or pick.agent is None:
            self._stream_live = False
            return
        self._stream_live = pick.box.live
        worker = TranscriptWorker(self.boat, pick.box.id, pick.agent.id, pick.box.live, generation)
        worker.history.connect(self._transcript_history)
        worker.batch.connect(self._transcript_batch)
        worker.failed.connect(self._transcript_failed)
        self._stream_worker = worker
        threading.Thread(target=worker.run, name="harbor-transcript", daemon=True).start()

    def _transcript_history(self, generation: int, rows: list) -> None:
        if generation == self._stream_generation:
            self._transcript.reset_rows(rows)

    def _transcript_batch(self, generation: int, updates: list) -> None:
        if generation == self._stream_generation:
            self._transcript.apply(updates)

    def _transcript_failed(self, generation: int, message: str) -> None:
        if generation == self._stream_generation:
            self._transcript.apply([("error", "error", message, ())])

    # The managed order list

    def _order_rows(self) -> list[dict]:
        now = datetime.now().astimezone()
        rows = []
        for order in self._orders.orders:
            moment = order.next_run(now)
            rows.append({
                "name": order.name, "prompt": order.prompt, "repo": order.repo,
                "provider": order.provider, "model": order.model,
                "snapshot": order.snapshot, "enabled": order.enabled,
                "dependsOn": ", ".join(order.depends_on),
                "schedule": schedule_summary(order.every, order.at, order.days),
                "nextRun": when_text(moment, now),
                "lastRun": when_text(order.last_run, now) if order.last_run else "",
                "lastStatus": order.last_status, "lastMessage": order.last_message,
                "due": order.due(now),
            })
        return rows

    def _order_list_form(self) -> dict:
        now = datetime.now().astimezone()
        moment = self._orders.next_run(now)
        return {"enabled": self._orders.enabled, "every": self._orders.every,
                "at": self._orders.at, "days": list(self._orders.days),
                "schedule": schedule_summary(self._orders.every, self._orders.at,
                                             self._orders.days),
                "nextRun": when_text(moment, now),
                "lastRun": when_text(self._orders.last_run, now) if self._orders.last_run else "",
                "lastStatus": self._orders.last_status}

    @Slot()
    def loadOrders(self) -> None:
        try:
            self._orders = orderlist.load()
            self._orders_error = ""
        except (OSError, ValueError) as error:
            self._orders_error = error_text(error)
            self.toast.emit(self._orders_error, "error")
        self.ordersChanged.emit()

    @Slot(str, result="QVariantMap")
    def orderFor(self, name: str) -> dict:
        for order in self._orders.orders:
            if order.name == name:
                form = order.form()
                form["editing"] = True
                return form
        return {"name": "", "prompt": "", "provider": self.settings.default_provider,
                "repo": "", "model": self.settings.default_model,
                "snapshot": self.settings.snapshot, "enabled": True, "depends_on": [],
                "every": "", "at": "", "days": [], "editing": False}

    @Slot("QVariantMap", result=str)
    def saveOrder(self, values: dict) -> str:
        try:
            every, at, days = schedule_normalize(values.get("every", ""), values.get("at", ""),
                                                 values.get("days") or ())
            name = str(values.get("name") or "").strip()
            prompt = str(values.get("prompt") or "").strip()
            provider = str(values.get("provider") or "").strip()
            if not name:
                return "Give the order a name."
            if not prompt:
                return "Write the order's prompt."
            if not provider:
                return "Choose a provider."
            repo = str(values.get("repo") or "").strip()
            if repo:
                repo = parse_repo(repo)
            old = next((order for order in self._orders.orders if order.name == name), None)
            changed = bool(old and (old.prompt, old.provider, old.repo, old.model,
                                    old.snapshot) != (prompt, provider, repo,
                                                      str(values.get("model") or "").strip(),
                                                      str(values.get("snapshot") or "").strip()))
            order = orderlist.ManagedOrder(
                name=name, prompt=prompt, provider=provider, repo=repo,
                model=str(values.get("model") or "").strip(),
                snapshot=str(values.get("snapshot") or "").strip(),
                enabled=bool(values.get("enabled", True)),
                depends_on=tuple(values.get("depends_on") or ()),
                every=every, at=at, days=days,
                last_run=None if changed or not old else old.last_run,
                last_status="" if changed or not old else old.last_status,
                last_message="" if changed or not old else old.last_message,
            )
            orders = list(self._orders.orders)
            if old:
                orders[orders.index(old)] = order
            else:
                orders.append(order)
            updated = orderlist.OrderList(orders=tuple(orders), enabled=self._orders.enabled,
                                          every=self._orders.every, at=self._orders.at,
                                          days=self._orders.days, last_run=self._orders.last_run,
                                          last_status=self._orders.last_status,
                                          last_message=self._orders.last_message)
            orderlist.save(updated)
        except (OSError, ValueError) as error:
            return error_text(error)
        self.loadOrders()
        self.toast.emit(f"Saved order {name}.", "success")
        return ""

    @Slot(str, result=str)
    def deleteOrder(self, name: str) -> str:
        dependent = next((order.name for order in self._orders.orders
                          if name in order.depends_on), "")
        if dependent:
            return f"{dependent} depends on {name}; remove that dependency first."
        orders = tuple(order for order in self._orders.orders if order.name != name)
        try:
            orderlist.save(replace(self._orders, orders=orders))
        except (OSError, ValueError) as error:
            return error_text(error)
        self.loadOrders()
        self.toast.emit(f"Deleted order {name}.", "success")
        return ""

    @Slot(str, bool)
    def setOrderEnabled(self, name: str, enabled: bool) -> None:
        orders = tuple(replace(order, enabled=enabled) if order.name == name else order
                       for order in self._orders.orders)
        try:
            orderlist.save(replace(self._orders, orders=orders))
        except (OSError, ValueError) as error:
            self.toast.emit(error_text(error), "error")
            return
        self.loadOrders()

    @Slot("QVariantMap", result=str)
    def saveOrderList(self, values: dict) -> str:
        try:
            every, at, days = schedule_normalize(values.get("every", ""), values.get("at", ""),
                                                 values.get("days") or ())
            orderlist.save(replace(self._orders, enabled=bool(values.get("enabled", True)),
                                   every=every, at=at, days=days))
        except (OSError, ValueError) as error:
            return error_text(error)
        self.loadOrders()
        self.toast.emit("Order list schedule saved.", "success")
        return ""

    @Slot(str)
    def runOrder(self, name: str) -> None:
        if self._orders_busy:
            self.toast.emit("An order run is already in progress.", "warning")
            return
        self._orders_busy = True
        self.ordersChanged.emit()
        self._jobs.submit(
            lambda: orderlist.run(self.boat, self.settings, [name], log=self.orderLog.emit),
            lambda results: self._orders_done(results, name),
            lambda message: self._orders_failed(message))

    @Slot()
    def runAllOrders(self) -> None:
        if self._orders_busy:
            self.toast.emit("An order run is already in progress.", "warning")
            return
        self._orders_busy = True
        self.ordersChanged.emit()
        self._jobs.submit(
            lambda: orderlist.run_all(self.boat, self.settings, log=self.orderLog.emit),
            lambda results: self._orders_done(results, "the order list"),
            lambda message: self._orders_failed(message))

    def _check_orders(self) -> None:
        if self._orders_busy or not (self._scheduler_lock and self._scheduler_lock.active):
            return
        now = datetime.now().astimezone()
        try:
            order_list = orderlist.load()
        except (OSError, ValueError) as error:
            message = error_text(error)
            if message != self._orders_error:
                self._orders_error = message
                self.ordersChanged.emit()
                self.toast.emit(message, "error")
            return
        due = order_list.due(now) or any(order.due(now) for order in order_list.orders)
        if not due:
            return
        self._orders_busy = True
        self.ordersChanged.emit()
        self._jobs.submit(
            lambda: orderlist.run_due(self.boat, self.settings, now=now,
                                      log=self.orderLog.emit),
            lambda results: self._orders_done(results, "the schedule"),
            lambda message: self._orders_failed(message),)

    def _orders_done(self, results: list, what: str) -> None:
        self._orders_busy = False
        self.loadOrders()
        if not results:
            self.toast.emit(f"No orders were due for {what}.", "info")
            return
        good = sum(1 for _, status in results if status == "ok")
        self.toast.emit(f"{what}: {good}/{len(results)} order(s) finished.", "success"
                        if good == len(results) else "warning")

    def _orders_failed(self, message: str) -> None:
        self._orders_busy = False
        self.loadOrders()
        self.toast.emit(message, "error")

    @Slot()
    def openOrdersFile(self) -> None:
        path = orderlist.ORDER_LIST_PATH
        if not path.exists():
            orderlist.save(orderlist.OrderList())
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # A new agent

    @Slot(str)
    def beginNewAgent(self, snapshot: str = "") -> None:
        if snapshot:
            self._last["snapshot"] = snapshot
            self.defaultsChanged.emit()
        self.newAgentRequested.emit(snapshot)

    @Slot(str, str, str, str, str, result=str)
    def startAgent(self, repo: str, provider: str, model: str, prompt: str,
                   snapshot: str) -> str:
        prompt, provider, model = prompt.strip(), provider.strip(), model.strip()
        if not prompt:
            return "Write a prompt first."
        if not provider:
            return "Choose a provider."
        try:
            repo = parse_repo(repo) if repo.strip() else ""
        except ValueError as error:
            return str(error)
        order = Order(prompt=prompt, provider=provider, model=model, repo=repo,
                      snapshot=snapshot.strip(),
                      setup=self.settings.commands_for(repo).setup)
        self._last = {"provider": provider, "model": model, "snapshot": order.snapshot}
        self.defaultsChanged.emit()
        self._jobs.submit(
            lambda: self.boat.start_agent(order, self.settings.auto_stop_seconds,
                                          self.settings.env_values()),
            self._started, self._start_failed)
        return ""

    def _started(self, result) -> None:
        _box_id, _agent_id = result
        self.toast.emit("Agent started. Its sandbox is being made.", "success")
        self.agentStarted.emit("")
        QTimer.singleShot(600, lambda: self._refresh(manual=False))

    def _start_failed(self, message: str) -> None:
        self.newAgentFailed.emit(message)
        self.toast.emit(message, "error")

    # Agent actions

    @Slot(str)
    def promptSelected(self, text: str) -> None:
        pick, text = self._pick(), text.strip()
        if not pick or not pick.agent:
            self.toast.emit("Select an agent with a conversation first.", "warning")
            return
        if not text:
            return
        agent = pick.agent
        self._jobs.submit(lambda: (self.boat.wake(pick.box.id),
                                   self.boat.prompt(pick.box.id, agent, text)),
                          lambda _: self._said("Prompt sent"), self._op_failed)

    @Slot(str)
    def steerSelected(self, text: str) -> None:
        pick, text = self._pick(), text.strip()
        if not pick or not pick.agent or not pick.agent.running:
            self.toast.emit("That agent isn't working right now.", "warning")
            return
        if not text:
            return
        self._jobs.submit(lambda: self.boat.steer(pick.box.id, pick.agent.id, text),
                          lambda _: self._said("Steer sent"), self._op_failed)

    @Slot()
    def interruptSelected(self) -> None:
        pick = self._pick()
        if not pick or not pick.agent or not pick.agent.running:
            self.toast.emit("That agent isn't working right now.", "warning")
            return
        self._jobs.submit(lambda: self.boat.interrupt(pick.box.id, pick.agent.id),
                          lambda _: self._said("Agent interrupted"), self._op_failed)

    def _said(self, text: str) -> None:
        self.toast.emit(text, "success")
        self._refresh(manual=False)

    def _op_failed(self, message: str) -> None:
        self.toast.emit(message, "error")

    @Slot()
    def prepareDelete(self) -> None:
        pick = self._pick()
        if not pick:
            return
        self._delete_id = pick.box.id
        self._jobs.submit(lambda: self._delete_question(pick),
                          lambda question: self.deleteReady.emit(question), self._op_failed)

    def _delete_question(self, pick: Pick) -> str:
        changed = []
        if pick.box.live:
            try:
                changed = [item.title for item in self.boat.artifacts(pick.box.id)
                           if item.kind == "diff"]
            except Exception:  # noqa: BLE001 - the question still stands without the list
                changed = []
        warning = f"\n\nUnpushed changes in: {', '.join(changed)}." if changed else ""
        return (f"Delete this agent's sandbox {pick.box.name}? It's gone for good.{warning}")

    @Slot()
    def deleteSelected(self) -> None:
        pick = next((p for p in self._fleet if p.box.id == self._delete_id), None)
        if pick is None:
            return
        name = pick.box.name
        self._jobs.submit(lambda: self._delete(pick),
                          lambda _: self._deleted(name, pick.box.id), self._op_failed)

    def _delete(self, pick: Pick) -> None:
        if pick.agent:
            save_logs(self.boat, pick, LOGS)
        self.boat.delete(pick.box.id)

    def _deleted(self, name: str, box_id: str) -> None:
        self.toast.emit(f"Deleted {name}. Its logs are in {LOGS / name}", "success")
        if self._selected_id == box_id:
            self._selected_id = ""
            self._selected = {}
            self._results = []
            self._start_transcript()
            self.selectedChanged.emit()
            self.resultsChanged.emit()
        self._refresh(manual=False)

    # Desktop, UAT, console

    @Slot()
    def openDesktop(self) -> None:
        pick = self._pick()
        if not pick:
            return
        self._jobs.submit(lambda: self._desktop_url(pick), self._open_url, self._op_failed)

    def _desktop_url(self, pick: Pick) -> str:
        return remote.desktop_url(self.boat, pick.box.id) or ""

    def _open_url(self, url: str) -> None:
        if url:
            QDesktopServices.openUrl(QUrl(url))
        else:
            self.toast.emit("Nothing to open yet. Try again.", "warning")

    @Slot()
    def openUat(self) -> None:
        pick = self._pick()
        if not pick:
            return
        repo = pick.box.labels.get("harbor/repo", "")
        commands = self.settings.commands_for(repo)
        if not commands.servable:
            self.toast.emit(
                f'Add serve and port under [repo."{repo or "owner/name"}"] in the config.',
                "warning")
            return
        self._jobs.submit(lambda: self._serve(pick, repo, commands),
                          lambda url: self.uatReady.emit(f"UAT: {pick.box.name}", url),
                          self._op_failed)

    def _serve(self, pick: Pick, repo: str, commands) -> str:
        return remote.serve_for_uat(self.boat, pick.box.id, repo, commands)

    @Slot()
    def connectConsole(self) -> None:
        pick = self._pick()
        if not pick:
            return
        self._jobs.submit(lambda: self._console_argv(pick),
                          lambda argv: self.consoleReady.emit(argv), self._op_failed)

    def _console_argv(self, pick: Pick) -> list[str]:
        return remote.console_argv(self.boat, self.settings, pick.box.id)

    # Artifacts

    @Slot(bool)
    def loadArtifacts(self, force: bool = False) -> None:
        pick = self._pick()
        if not pick:
            return
        if not force and self._artifacts_loaded_for == pick.box.id:
            return
        self._artifacts_loaded_for = pick.box.id
        self._artifacts = []
        self._artifact = {}
        self._artifact_items = []
        self.artifactsChanged.emit()
        self.artifactChanged.emit()
        box_id = pick.box.id
        self._jobs.submit(lambda: (box_id, self.boat.wake(box_id),
                                   self.boat.artifacts(box_id))[2],
                          lambda items: self._artifacts_loaded(box_id, items), self._op_failed)

    def _artifacts_loaded(self, box_id: str, items: list) -> None:
        if box_id != self._selected_id:
            return
        self._artifact_items = items
        self._artifacts = support.artifact_rows(items)
        self.artifactsChanged.emit()
        if items:
            self.selectArtifact(0)

    @Slot(int)
    def selectArtifact(self, index: int) -> None:
        if not (0 <= index < len(self._artifact_items)):
            return
        item = self._artifact_items[index]
        self._artifact = {"kind": item.kind, "title": item.title, "ref": item.ref,
                          "text": "", "html": "", "image": "", "loading": True}
        self.artifactChanged.emit()
        box_id = self._selected_id
        self._jobs.submit(lambda: self._load_artifact(box_id, item),
                          lambda preview: self._artifact_loaded(box_id, preview),
                          self._op_failed)

    def _load_artifact(self, box_id: str, item) -> dict:
        if item.kind == "image":
            data = self.boat.download(box_id, item.ref)
            folder = Path(tempfile.gettempdir()) / "harbor-gui"
            folder.mkdir(parents=True, exist_ok=True)
            local = folder / local_name(item)
            local.write_bytes(data)
            preview = support.artifact_preview(item, item.ref)
            preview["image"] = QUrl.fromLocalFile(str(local)).toString()
            return preview
        if item.kind == "diff":
            return support.artifact_preview(item, self.boat.diff(box_id, item.ref))
        if item.kind == "file":
            return support.artifact_preview(item, self.boat.read_text(box_id, item.ref))
        if item.kind == "document":
            if is_text_document(item.ref):
                return support.artifact_preview(item, self.boat.read_text(box_id, item.ref))
            return support.artifact_preview(item, "")
        return support.artifact_preview(item, "")

    def _artifact_loaded(self, box_id: str, preview: dict) -> None:
        if box_id == self._selected_id:
            preview["loading"] = False
            self._artifact = preview
            self.artifactChanged.emit()

    @Slot(int)
    def openArtifact(self, index: int) -> None:
        """Open an image or document in the app this machine uses for it."""
        if not (0 <= index < len(self._artifact_items)):
            return
        item = self._artifact_items[index]
        box_id = self._selected_id
        self._jobs.submit(lambda: self._fetch_artifact(box_id, item),
                          lambda local: QDesktopServices.openUrl(QUrl.fromLocalFile(str(local))),
                          self._op_failed)

    def _fetch_artifact(self, box_id: str, item) -> Path:
        folder = Path(tempfile.gettempdir()) / "harbor-gui"
        folder.mkdir(parents=True, exist_ok=True)
        local = folder / local_name(item)
        if item.kind == "diff":
            local.write_text(self.boat.diff(box_id, item.ref))
        else:
            local.write_bytes(self.boat.download(box_id, item.ref))
        return local

    @Slot(int)
    def saveArtifact(self, index: int) -> None:
        if not (0 <= index < len(self._artifact_items)):
            return
        item = self._artifact_items[index]
        box_id = self._selected_id
        self._jobs.submit(lambda: self._save_artifact(box_id, item),
                          lambda local: self.toast.emit(f"Saved {local}", "success"),
                          self._op_failed)

    def _save_artifact(self, box_id: str, item) -> Path:
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        local = DOWNLOADS / local_name(item)
        if item.kind == "diff":
            local.write_text(self.boat.diff(box_id, item.ref))
        else:
            local.write_bytes(self.boat.download(box_id, item.ref))
        return local

    # Snapshots and the base image

    @Slot()
    def loadSnapshots(self) -> None:
        if self._snapshots_loading:
            return
        self._snapshots_loading = True
        self.snapshotsChanged.emit()
        self._jobs.submit(self.boat.snapshots, self._snapshots_loaded, self._snapshots_failed)

    def _snapshots_loaded(self, snapshots: list) -> None:
        self._snapshots_loading = False
        self._snapshots = [{
            "name": item.name,
            "status": item.status,
            "size": support.human_size(item.size_bytes),
            "age": support.age(item.created),
            "source": item.source,
            "error": item.error or "",
            "ready": item.status == "ready",
        } for item in snapshots]
        self.snapshotsChanged.emit()

    def _snapshots_failed(self, message: str) -> None:
        self._snapshots_loading = False
        self.snapshotsChanged.emit()
        self._op_failed(message)

    @Slot(str)
    def deleteSnapshot(self, name: str) -> None:
        self._jobs.submit(lambda: self.boat.delete_snapshot(name),
                          lambda _: self._snapshot_deleted(name), self._op_failed)

    def _snapshot_deleted(self, name: str) -> None:
        self.toast.emit(f"Deleted snapshot {name}.", "success")
        self.loadSnapshots()

    @Slot(str)
    def startFromSnapshot(self, name: str) -> None:
        self._last["snapshot"] = name
        self.defaultsChanged.emit()
        self.newAgentRequested.emit(name)

    @Slot()
    def rebuildBase(self) -> None:
        if not self.settings.base:
            self.toast.emit('Add base = "path/to/base.sh" to the config to build a base image.',
                            "warning")
            return
        if self._base_building:
            return
        self._base_building = True
        self.baseBuildingChanged.emit()
        build = BaseBuild(self.boat, self.settings)
        self._jobs.submit(lambda: build.run(lambda text: self.baseProgress.emit(text)),
                          self._base_built, self._base_failed)

    def _base_built(self, snapshot) -> None:
        self._base_building = False
        self.baseBuildingChanged.emit()
        self.toast.emit(f"{snapshot.name} is ready. New agents start from it.", "success")
        self.loadSnapshots()
        self._refresh(manual=False)

    def _base_failed(self, message: str) -> None:
        self._base_building = False
        self.baseBuildingChanged.emit()
        self.toast.emit(message, "error")

    # Repos, live events, small helpers

    @Slot()
    def loadRepos(self) -> None:
        self.load_repos(force=True)

    def load_repos(self, force: bool = False) -> None:
        if self._repos_loading or (self._repos_loaded and not force):
            return
        self._repos_loading = True
        self._repos_loaded = False
        self._repos_error = ""
        self.reposChanged.emit()
        self._jobs.submit(self.settings.repos, self._repos_done, self._repos_failed)

    def _repos_done(self, repos: list[str]) -> None:
        self._repos_loading = False
        self._repos_loaded = True
        self._repos_error = ""
        self._repos = list(repos)
        self.reposChanged.emit()

    def _repos_failed(self, message: str) -> None:
        self._repos_loading = False
        self._repos_loaded = False
        self._repos_error = message
        self.reposChanged.emit()
        self.toast.emit(f"Could not list repos: {message}", "warning")

    @Slot()
    def start_live(self) -> None:
        if self._live or self._live_starting or self._closing:
            return
        self._live_starting = True
        self._jobs.submit(self._start_live, self._live_started, self._live_failed)

    @Slot()
    def stop_live(self) -> None:
        if self._live:
            try:
                self._live.stop()
            except Exception:  # noqa: BLE001, S110 - stopping must not fail the app
                pass
            self._live = None
            self.liveChanged.emit()

    def _start_live(self) -> LiveFeed:
        feed = LiveFeed(self.boat, lambda event: self.liveEvent.emit())
        feed.start()
        return feed

    def _live_started(self, feed: LiveFeed) -> None:
        self._live_starting = False
        if self._closing:
            feed.stop()
            return
        self._live = feed
        self.liveChanged.emit()
        self.toast.emit("Live events on.", "success")

    def _live_failed(self, message: str) -> None:
        self._live_starting = False
        self._live = None
        self.liveChanged.emit()
        self.toast.emit(f"Live events off: {message}", "warning")

    def _on_live_event(self) -> None:
        self._refresh(manual=False)

    @Slot(str)
    def copyText(self, text: str) -> None:
        if not text:
            self.toast.emit("Nothing to copy here.", "warning")
            return
        QGuiApplication.clipboard().setText(text)
        self.toast.emit(f"Copied {len(text)} characters.", "success")

    @Slot()
    def copyAgentId(self) -> None:
        pick = self._pick()
        if pick:
            self.copyText(pick.box.id)

    @Slot()
    def openConfig(self) -> None:
        path = Path(CONFIG_PATH)
        if not path.exists():
            self.toast.emit(f"{path} does not exist yet.", "warning")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    @Slot()
    def openLogs(self) -> None:
        LOGS.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(LOGS)))
