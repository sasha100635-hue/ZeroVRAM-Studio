from __future__ import annotations

from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from services.topic_study_service import TopicStudyService


class TopicStudySignals(QObject):
    progress = Signal(str)
    result = Signal(object)
    error = Signal(str)
    finished = Signal()


class TopicStudyWorker(QRunnable):
    def __init__(
        self,
        service: TopicStudyService,
        topic: str,
        focus: str,
        source_count: int,
        max_entries: int,
        auto_activate: bool,
        cancel_event: Event,
    ) -> None:
        super().__init__()
        self.service = service
        self.topic = topic
        self.focus = focus
        self.source_count = source_count
        self.max_entries = max_entries
        self.auto_activate = auto_activate
        self.cancel_event = cancel_event
        self.service_refresh_of: int | None = None
        self.signals = TopicStudySignals()

    @Slot()
    def run(self) -> None:
        try:
            result = self.service.study(
                topic=self.topic,
                focus=self.focus,
                source_count=self.source_count,
                max_entries=self.max_entries,
                auto_activate=self.auto_activate,
                cancel_event=self.cancel_event,
                progress=self.signals.progress.emit,
                refresh_of=self.service_refresh_of,
            )
        except Exception as exc:
            self.signals.error.emit(str(exc))
        else:
            self.signals.result.emit(result)
        finally:
            self.signals.finished.emit()
