from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtWidgets import QApplication, QWidget

from .widgets import EditorStatus, PolishedTable


@dataclass(slots=True)
class RowEditor:
    is_active: Callable[[], bool]
    status: EditorStatus
    clear: Callable[[], None]
    table: PolishedTable


class EditorDismissalFilter(QObject):
    """Clears clean row editors on outside clicks and protects dirty edits."""

    def __init__(self, window: QWidget, editors: Iterable[RowEditor]) -> None:
        super().__init__(window)
        self.window = window
        self.editors = tuple(editors)
        application = QApplication.instance()
        if application:
            application.installEventFilter(self)

    @staticmethod
    def _is_within(widget: QWidget, ancestor: QWidget) -> bool:
        current: QWidget | None = widget
        while current is not None:
            if current is ancestor:
                return True
            current = current.parentWidget()
        return False

    def table_viewport_at(self, target: QWidget) -> PolishedTable | None:
        return next(
            (
                editor.table
                for editor in self.editors
                if self._is_within(target, editor.table.viewport())
            ),
            None,
        )

    def row_table_at(
        self, target: QWidget, global_position: QPoint
    ) -> PolishedTable | None:
        table = self.table_viewport_at(target)
        if table is None:
            return None
        position = table.viewport().mapFromGlobal(global_position)
        return table if table.indexAt(position).isValid() else None

    def handle_click(
        self,
        target: QWidget,
        row_table: PolishedTable | None = None,
    ) -> bool:
        active = [editor for editor in self.editors if editor.is_active()]
        if not active:
            return False

        outside_dirty_editor = any(
            editor.status.is_dirty
            and not any(
                self._is_within(target, widget)
                for widget in editor.status.editor_widgets
            )
            for editor in active
        )
        if outside_dirty_editor and self.table_viewport_at(target) is not None:
            for editor in active:
                if editor.status.is_dirty:
                    editor.status.mark_switch_blocked()
            return True

        for editor in active:
            inside_editor = any(
                self._is_within(target, widget)
                for widget in editor.status.editor_widgets
            )
            if (
                not inside_editor
                and row_table is not editor.table
                and not editor.status.is_dirty
            ):
                editor.clear()
        return False

    def eventFilter(self, watched, event) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
            and isinstance(watched, QWidget)
            and watched.window() is self.window
            and self.handle_click(
                watched,
                self.row_table_at(watched, event.globalPosition().toPoint()),
            )
        ):
            return True
        return super().eventFilter(watched, event)
