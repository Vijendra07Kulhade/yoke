"""Select complete original exchanges without replaying tools."""

import hashlib
import json
from dataclasses import asdict

from yoke.memory.models import Exchange, ExtractionInput, MemoryError
from yoke.storage.sessions import Session


def encode_input(source: ExtractionInput) -> str:
    return json.dumps(asdict(source), ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def input_digest(source: ExtractionInput) -> str:
    return hashlib.sha256(encode_input(source).encode()).hexdigest()


def extraction_input(session: Session, *, max_characters: int = 64000) -> ExtractionInput:
    if type(max_characters) is not int or max_characters < 1:
        raise ValueError("Extraction limit must be a positive integer.")
    if not session.turns:
        raise MemoryError("Session has no completed exchanges.")
    exchanges = tuple(
        Exchange(index, turn.messages[0].content, turn.messages[-1].content)
        for index, turn in enumerate(session.turns, 1)
    )
    source = ExtractionInput(session.id, exchanges[-1], exchanges[:-1])
    if len(encode_input(source)) > max_characters:
        raise MemoryError(
            "Entire session exceeds --max-extraction-chars; increase it within model capacity. "
            "No history was truncated or submitted."
        )
    return source
