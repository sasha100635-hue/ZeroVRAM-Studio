from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from services.memory_review_service import (
    MemoryReviewCandidate,
)


class MemoryReviewDialog(QDialog):
    def __init__(
        self,
        candidates: tuple[
            MemoryReviewCandidate,
            ...,
        ],
        rejected: int,
        parent=None,
    ) -> None:
        super().__init__(parent)

        self._candidates = candidates

        self.setWindowTitle(
            "Разобрать текущий чат"
        )
        self.resize(1050, 620)

        layout = QVBoxLayout(self)

        info = QLabel(
            f"Кандидатов: {len(candidates)} · "
            f"отклонено: {rejected}. "
            "Сними галочку с ненужных записей."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.table = QTableWidget(
            len(candidates),
            5,
        )

        self.table.setHorizontalHeaderLabels(
            [
                "Сохранить",
                "Пространство",
                "Категория",
                "Память",
                "Статус",
            ]
        )

        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior
            .SelectRows
        )

        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger
            .NoEditTriggers
        )

        self.table.verticalHeader().setVisible(
            False
        )

        header = self.table.horizontalHeader()

        for column in (0, 1, 2, 4):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeToContents,
            )

        header.setSectionResizeMode(
            3,
            QHeaderView.Stretch,
        )

        labels = {
            "GLOBAL": "Общее постоянное",
            "SOCIAL": "Общение",
            "PROJECTS": "Проекты",
            "PROMPTS": "Промпты",
        }

        for row, candidate in enumerate(
            candidates
        ):
            keep = QTableWidgetItem()

            keep.setFlags(
                keep.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
            )

            keep.setCheckState(
                Qt.CheckState.Checked
                if candidate.selected
                else Qt.CheckState.Unchecked
            )

            self.table.setItem(
                row,
                0,
                keep,
            )

            self.table.setItem(
                row,
                1,
                QTableWidgetItem(
                    labels.get(
                        candidate.namespace,
                        candidate.namespace,
                    )
                ),
            )

            self.table.setItem(
                row,
                2,
                QTableWidgetItem(
                    candidate.category
                ),
            )

            self.table.setItem(
                row,
                3,
                QTableWidgetItem(
                    candidate.content
                ),
            )

            self.table.setItem(
                row,
                4,
                QTableWidgetItem(
                    candidate.status
                ),
            )

        layout.addWidget(
            self.table,
            1,
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(
            self.accept
        )

        buttons.rejected.connect(
            self.reject
        )

        layout.addWidget(buttons)

    def selected_candidates(
        self,
    ) -> tuple[
        MemoryReviewCandidate,
        ...,
    ]:
        selected: list[
            MemoryReviewCandidate
        ] = []

        for row, candidate in enumerate(
            self._candidates
        ):
            keep = self.table.item(
                row,
                0,
            )

            if (
                keep is not None
                and keep.checkState()
                == Qt.CheckState.Checked
            ):
                selected.append(candidate)

        return tuple(selected)