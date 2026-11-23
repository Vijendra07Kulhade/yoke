"""Store-qualified task references shared by tracking and session persistence."""

import re
from dataclasses import dataclass

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")


def validate_task_id(value: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid task ID.")
    return value


@dataclass(frozen=True)
class TaskLink:
    store_id: str
    task_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.store_id, str) or not re.fullmatch(r"[0-9a-f]{64}", self.store_id):
            raise ValueError("Invalid task store identity.")
        validate_task_id(self.task_id)
