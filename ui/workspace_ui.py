from __future__ import annotations

PROJECT_STATUS_LABELS = {
    "planned": "Запланирован",
    "active": "Активный",
    "paused": "На паузе",
    "done": "Завершён",
}

TASK_STATUS_LABELS = {
    "todo": "К выполнению",
    "in_progress": "В работе",
    "done": "Готово",
    "cancelled": "Отменено",
}

PRIORITY_LABELS = {
    "low": "Низкий",
    "normal": "Обычный",
    "high": "Высокий",
    "critical": "Критический",
}


def add_mapping_items(combo, mapping: dict[str, str]) -> None:
    for value, label in mapping.items():
        combo.addItem(label, value)


def select_data(combo, value) -> None:
    index = combo.findData(value)
    if index >= 0:
        combo.setCurrentIndex(index)
