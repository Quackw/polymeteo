"""Memory-bounded projection of selected members from a top-level JSON object."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable


def _skip_space(text: str, offset: int) -> int:
    while offset < len(text) and text[offset].isspace():
        offset += 1
    return offset


def _skip_value(text: str, offset: int) -> int:
    """Find the end of one JSON value without materialising that value."""

    offset = _skip_space(text, offset)
    if offset >= len(text):
        raise ValueError("missing JSON value")
    if text[offset] not in "[{\"":
        end = offset
        while end < len(text) and text[end] not in ",}]":
            end += 1
        return end

    stack: list[str] = []
    quoted = False
    escaped = False
    index = offset
    if text[index] == '"':
        quoted = True
    else:
        stack.append(text[index])
    index += 1
    while index < len(text):
        char = text[index]
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
                if not stack:
                    return index + 1
        elif char == '"':
            quoted = True
        elif char in "[{":
            stack.append(char)
        elif char in "]}":
            if not stack:
                raise ValueError("unbalanced JSON value")
            opening = stack.pop()
            if (opening, char) not in (("[", "]"), ("{", "}")):
                raise ValueError("mismatched JSON value")
            if not stack:
                return index + 1
        index += 1
    raise ValueError("unterminated JSON value")


def read_top_level_projection(path: Path, selected: Iterable[str]) -> dict[str, Any]:
    """Decode selected top-level members and skip every other member in-place."""

    wanted = set(selected)
    text = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    offset = _skip_space(text, 0)
    if offset >= len(text) or text[offset] != "{":
        raise ValueError(f"top-level JSON object required: {path}")
    offset += 1
    result: dict[str, Any] = {}
    while True:
        offset = _skip_space(text, offset)
        if offset < len(text) and text[offset] == "}":
            return result
        key, offset = decoder.raw_decode(text, offset)
        if not isinstance(key, str):
            raise ValueError(f"JSON object key must be a string: {path}")
        offset = _skip_space(text, offset)
        if offset >= len(text) or text[offset] != ":":
            raise ValueError(f"missing JSON object colon: {path}")
        offset = _skip_space(text, offset + 1)
        if key in wanted:
            result[key], offset = decoder.raw_decode(text, offset)
        else:
            offset = _skip_value(text, offset)
        offset = _skip_space(text, offset)
        if offset < len(text) and text[offset] == ",":
            offset += 1
            continue
        if offset < len(text) and text[offset] == "}":
            return result
        raise ValueError(f"invalid JSON object separator: {path}")
