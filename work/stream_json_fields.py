#!/usr/bin/env python3
"""Strict bounded readers for selected fields in large top-level JSON objects."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterator


class StreamingJsonReader:
    _CONTAINER_SPECIAL = re.compile(r'["\[\]{}]')
    _STRING_SPECIAL = re.compile(r'["\\]')
    _PRIMITIVE_END = re.compile(r'[,}\]\s]')
    def __init__(self, path: Path, *, chunk_size: int = 64 * 1024) -> None:
        self.path = path
        self.chunk_size = chunk_size
        self.handle = path.open("r", encoding="utf-8")
        self.buffer = ""
        self.position = 0
        self.eof = False
        self.decoder = json.JSONDecoder()

    def close(self) -> None:
        self.handle.close()

    def _compact(self) -> None:
        if self.position:
            self.buffer = self.buffer[self.position :]
            self.position = 0

    def _read_more(self) -> bool:
        self._compact()
        chunk = self.handle.read(self.chunk_size)
        if not chunk:
            self.eof = True
            return False
        self.buffer += chunk
        return True

    def skip_whitespace(self) -> None:
        while True:
            while self.position < len(self.buffer) and self.buffer[self.position].isspace():
                self.position += 1
            if self.position < len(self.buffer) or self.eof:
                return
            self._read_more()

    def peek(self) -> str | None:
        self.skip_whitespace()
        if self.position >= len(self.buffer):
            return None
        return self.buffer[self.position]

    def take(self) -> str | None:
        while self.position >= len(self.buffer):
            if not self._read_more():
                return None
        value = self.buffer[self.position]
        self.position += 1
        return value

    def _search(self, pattern: re.Pattern[str]) -> str | None:
        """Consume through the next pattern match using C-level scanning."""

        while True:
            match = pattern.search(self.buffer, self.position)
            if match is not None:
                self.position = match.end()
                return match.group(0)
            if self.eof:
                return None
            # These scanners match one-character tokens, so an unmatched
            # buffered suffix can be discarded before the next chunk. This
            # keeps large skipped fields linear instead of repeatedly
            # rescanning an ever-growing buffer.
            self.position = len(self.buffer)
            if not self._read_more():
                return None

    def expect(self, token: str, *, context: str) -> None:
        if self.peek() != token:
            raise ValueError(f"expected {token!r} {context} in {self.path}")
        self.position += 1

    def value(self, *, context: str) -> Any:
        while True:
            self.skip_whitespace()
            try:
                value, end = self.decoder.raw_decode(self.buffer, self.position)
            except json.JSONDecodeError as exc:
                if self.eof or not self._read_more():
                    raise ValueError(f"invalid or truncated JSON {context} in {self.path}") from exc
                continue
            self.position = end
            return value

    def skip_value(self, *, context: str) -> None:
        """Consume one JSON value without materialising its object graph."""

        self.skip_whitespace()
        first = self.take()
        if first is None:
            raise ValueError(f"missing JSON value {context} in {self.path}")
        if first == '"':
            while True:
                char = self._search(self._STRING_SPECIAL)
                if char is None:
                    raise ValueError(f"unterminated string {context} in {self.path}")
                if char == "\\":
                    if self.take() is None:
                        raise ValueError(f"unterminated escape {context} in {self.path}")
                else:
                    return
        if first in "[{":
            stack = [first]
            in_string = False
            while stack:
                char = self._search(
                    self._STRING_SPECIAL if in_string else self._CONTAINER_SPECIAL
                )
                if char is None:
                    raise ValueError(f"unterminated container {context} in {self.path}")
                if in_string:
                    if char == "\\":
                        if self.take() is None:
                            raise ValueError(f"unterminated escape {context} in {self.path}")
                    else:
                        in_string = False
                    continue
                if char == '"':
                    in_string = True
                elif char in "[{":
                    stack.append(char)
                elif char in "]}":
                    expected = "[" if char == "]" else "{"
                    if stack[-1] != expected:
                        raise ValueError(f"mismatched container {context} in {self.path}")
                    stack.pop()
            return
        # Primitive values are small, but use the same bounded C-level scan.
        match = self._search(self._PRIMITIVE_END)
        if match is not None:
            self.position -= 1

    def require_eof(self) -> None:
        self.skip_whitespace()
        if self.peek() is not None:
            raise ValueError(f"trailing JSON data in {self.path}")


def iter_mapping_fields(
    path: Path,
    fields: set[str] | frozenset[str],
    *,
    stop_after_fields: bool = False,
) -> Iterator[tuple[str, str, Any]]:
    """Yield entries from selected top-level mapping fields in one file pass.

    ``stop_after_fields`` is for atomically replaced state files when later
    fields are intentionally outside the consumer's contract.  It avoids
    scanning a large historical tail after every requested mapping is read.
    """

    reader = StreamingJsonReader(path)
    found: set[str] = set()
    try:
        reader.expect("{", context="at top level")
        first_top = True
        while True:
            token = reader.peek()
            if token == "}":
                reader.position += 1
                break
            if not first_top:
                reader.expect(",", context="between top-level fields")
            field = reader.value(context="top-level key")
            if not isinstance(field, str):
                raise ValueError(f"non-string top-level key in {path}")
            reader.expect(":", context=f"after top-level field {field!r}")
            if field not in fields:
                reader.skip_value(context=f"for top-level field {field!r}")
                first_top = False
                continue
            if field in found:
                raise ValueError(f"duplicate top-level field {field!r} in {path}")
            found.add(field)
            reader.expect("{", context=f"for top-level field {field!r}")
            first_item = True
            while True:
                if reader.peek() == "}":
                    reader.position += 1
                    break
                if not first_item:
                    reader.expect(",", context=f"between items in {field!r}")
                key = reader.value(context=f"key in {field!r}")
                if not isinstance(key, str):
                    raise ValueError(f"non-string key in {field!r} in {path}")
                reader.expect(":", context=f"after key in {field!r}")
                yield field, key, reader.value(context=f"value in {field!r}")
                first_item = False
            if stop_after_fields and found == set(fields):
                return
            first_top = False
        missing = set(fields) - found
        if missing:
            raise ValueError(f"missing top-level fields {sorted(missing)!r} in {path}")
        reader.require_eof()
    finally:
        reader.close()


def read_mapping_subset(
    path: Path,
    mapping_field: str,
    keys: set[str] | frozenset[str],
    *,
    value_fields: set[str] | frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Read scalar/object metadata plus selected entries of one large mapping."""

    reader = StreamingJsonReader(path)
    result: dict[str, Any] = {mapping_field: {}}
    found_mapping = False
    found_values: set[str] = set()
    try:
        reader.expect("{", context="at top level")
        first_top = True
        while True:
            token = reader.peek()
            if token == "}":
                reader.position += 1
                break
            if not first_top:
                reader.expect(",", context="between top-level fields")
            field = reader.value(context="top-level key")
            if not isinstance(field, str):
                raise ValueError(f"non-string top-level key in {path}")
            reader.expect(":", context=f"after top-level field {field!r}")
            if field == mapping_field:
                if found_mapping:
                    raise ValueError(f"duplicate top-level field {field!r} in {path}")
                found_mapping = True
                reader.expect("{", context=f"for top-level field {field!r}")
                first_item = True
                while True:
                    if reader.peek() == "}":
                        reader.position += 1
                        break
                    if not first_item:
                        reader.expect(",", context=f"between items in {field!r}")
                    key = reader.value(context=f"key in {field!r}")
                    if not isinstance(key, str):
                        raise ValueError(f"non-string key in {field!r} in {path}")
                    reader.expect(":", context=f"after key in {field!r}")
                    if key in keys:
                        result[mapping_field][key] = reader.value(context=f"value {key!r}")
                    else:
                        reader.skip_value(context=f"value {key!r}")
                    first_item = False
            elif field in value_fields:
                if field in found_values:
                    raise ValueError(f"duplicate top-level field {field!r} in {path}")
                found_values.add(field)
                result[field] = reader.value(context=f"value {field!r}")
            else:
                reader.skip_value(context=f"for top-level field {field!r}")
            first_top = False
        if not found_mapping:
            raise ValueError(f"missing top-level field {mapping_field!r} in {path}")
        reader.require_eof()
        return result
    finally:
        reader.close()
