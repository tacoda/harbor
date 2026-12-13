"""List models the QML views can update in place.

A plain list property would make Qt rebuild a list on every poll, which loses
the scroll position. The models compare the new rows with the old ones and emit
only what changed, so a five-second refresh is invisible.
"""

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt

USER = int(Qt.ItemDataRole.UserRole)
ROOT = QModelIndex()


class DictModel(QAbstractListModel):
    """Rows are dictionaries; one role per key, in the order the caller names them."""

    def __init__(self, fields: tuple[str, ...], key: str, parent=None):
        super().__init__(parent)
        self.fields, self.key = fields, key
        self.rows: list[dict] = []

    def roleNames(self) -> dict[int, bytes]:
        return {USER + i: name.encode() for i, name in enumerate(self.fields)}

    def rowCount(self, parent=ROOT) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index: QModelIndex, role: int = USER):
        if not index.isValid() or role < USER:
            return None
        name = self.fields[role - USER]
        return self.rows[index.row()].get(name)

    def set_rows(self, rows: list[dict]) -> None:
        old = [row.get(self.key) for row in self.rows]
        new = [row.get(self.key) for row in rows]
        if old != new:
            self.beginResetModel()
            self.rows = list(rows)
            self.endResetModel()
            return
        for i, (before, after) in enumerate(zip(self.rows, rows)):
            if before != after:
                self.rows[i] = after
                changed = self.index(i, 0)
                self.dataChanged.emit(changed, changed)

    def row(self, index: int) -> dict | None:
        return self.rows[index] if 0 <= index < len(self.rows) else None


class TranscriptModel(QAbstractListModel):
    """An agent's transcript: history, then live text that grows in place.

    A streamed message arrives under a `msg:` key, word by word; the stored event
    that records it later replaces those keys. Rewrites happen only at the tail, so
    a single-row change is enough to repaint them.
    """

    KindRole, TextRole, KeyRole = USER + 1, USER + 2, USER + 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []
        self._at: dict[str, int] = {}

    def roleNames(self) -> dict[int, bytes]:
        return {self.KindRole: b"kind", self.TextRole: b"text", self.KeyRole: b"key"}

    def rowCount(self, parent=ROOT) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index: QModelIndex, role: int = USER):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        return {self.KindRole: row["kind"], self.TextRole: row["text"],
                self.KeyRole: row["key"]}.get(role)

    def reset_rows(self, rows: list[tuple[str, str, str]]) -> None:
        self.beginResetModel()
        self.rows = [{"key": key, "kind": kind, "text": text} for key, kind, text in rows]
        self._at = {row["key"]: i for i, row in enumerate(self.rows)}
        self.endResetModel()

    def apply(self, updates: list[tuple[str, str, str, tuple[str, ...]]]) -> None:
        """[(key, kind, text, keys it replaces)], in arrival order.

        A batch can hold several deltas for the same new key (`msg:1` grows word by
        word), so a fresh key is collapsed to its last text before it is inserted.
        """
        removed = {key for *_, replaces in updates for key in replaces}
        if removed.intersection(self._at):
            kept = [row for row in self.rows if row["key"] not in removed]
            self.beginResetModel()
            self.rows = kept
            self._at = {row["key"]: i for i, row in enumerate(self.rows)}
            self.endResetModel()
        fresh_keys: list[str] = []
        fresh_rows: dict[str, dict] = {}
        for key, kind, text, _ in updates:
            at = self._at.get(key)
            if at is None:
                if key not in fresh_rows:
                    fresh_keys.append(key)
                fresh_rows[key] = {"key": key, "kind": kind, "text": text}
                continue
            row = self.rows[at]
            if row["kind"] != kind or row["text"] != text:
                row["kind"], row["text"] = kind, text
                changed = self.index(at, 0)
                self.dataChanged.emit(changed, changed)
        if fresh_keys:
            start = len(self.rows)
            self.beginInsertRows(ROOT, start, start + len(fresh_keys) - 1)
            for key in fresh_keys:
                self._at[key] = len(self.rows)
                self.rows.append(fresh_rows[key])
            self.endInsertRows()

    def text(self) -> str:
        return "\n".join(row["text"] for row in self.rows)
