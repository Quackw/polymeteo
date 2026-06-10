#!/usr/bin/env python3
"""Read-only API and split review for one large script.

This tool is deliberately diagnostic-only: it parses a script, groups top-level
symbols into proposed owners, and writes a review artifact. It does not move,
rename, import, execute, or edit the target script.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


REPORT_DIR = ROOT / "reports" / "analysis"
LONG_SYMBOL_LINES = 80


@dataclass(frozen=True)
class ScriptSymbol:
    name: str
    kind: str
    line_start: int
    line_end: int
    loc: int
    public: bool
    calls: str


@dataclass(frozen=True)
class ScriptSplitGroup:
    group: str
    target_path_hint: str
    migration_phase: str
    rationale: str
    symbol_count: int
    public_symbols: int
    long_symbols: int
    line_start: int
    line_end: int
    symbols: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def slug_for(path: str) -> str:
    return path.replace("/", "_").replace(".", "_").replace("-", "_")


def read_source(root: Path, script_path: str) -> tuple[Path, str, ast.Module]:
    path = root / script_path
    if not path.exists():
        raise FileNotFoundError(f"script path does not exist: {script_path}")
    text = path.read_text(encoding="utf-8")
    return path, text, ast.parse(text, filename=script_path)


def call_names(node: ast.AST) -> list[str]:
    names: set[str] = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if isinstance(func, ast.Name):
            names.add(func.id)
        elif isinstance(func, ast.Attribute):
            names.add(func.attr)
    return sorted(names)


def assignment_names(node: ast.Assign | ast.AnnAssign) -> Iterable[str]:
    targets: Sequence[ast.expr]
    if isinstance(node, ast.AnnAssign):
        targets = [node.target]
    else:
        targets = list(node.targets)
    for target in targets:
        if isinstance(target, ast.Name):
            yield target.id
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                if isinstance(item, ast.Name):
                    yield item.id


def top_level_symbols(tree: ast.Module) -> list[ScriptSymbol]:
    symbols: list[ScriptSymbol] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            end = int(getattr(node, "end_lineno", node.lineno))
            symbols.append(
                ScriptSymbol(
                    name=node.name,
                    kind="class" if isinstance(node, ast.ClassDef) else "function",
                    line_start=int(node.lineno),
                    line_end=end,
                    loc=end - int(node.lineno) + 1,
                    public=not node.name.startswith("_"),
                    calls=", ".join(call_names(node)),
                )
            )
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            end = int(getattr(node, "end_lineno", node.lineno))
            for name in assignment_names(node):
                if name.isupper():
                    symbols.append(
                        ScriptSymbol(
                            name=name,
                            kind="constant",
                            line_start=int(node.lineno),
                            line_end=end,
                            loc=end - int(node.lineno) + 1,
                            public=True,
                            calls="",
                        )
                    )
    return sorted(symbols, key=lambda item: (item.line_start, item.name))


def import_modules(tree: ast.Module) -> list[str]:
    modules: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".", 1)[0])
    return sorted(modules)


def _contains_any(name: str, parts: Sequence[str]) -> bool:
    return any(part in name for part in parts)


def group_for(symbol: ScriptSymbol, script_path: str) -> tuple[str, str, str, str]:
    name = symbol.name
    lower = name.lower()
    base = script_path.removeprefix("scripts/").removesuffix(".py")
    target_base = f"scripts/boards/{base}"

    if symbol.kind == "constant":
        return (
            "path_and_contract_constants",
            f"{target_base}_paths.py",
            "phase_2_constants_only",
            "file/path constants and output contract names; extract only after preserving old script path",
        )
    if name in {"main", "write_outputs"} or lower.startswith("run_") or lower.startswith("render_"):
        return (
            "cli_and_output_orchestration",
            f"{target_base}_cli.py",
            "phase_3_after_snapshot_tests",
            "CLI, renderers, and output writers need snapshot tests before any split",
        )
    if lower.startswith(("read_", "rows", "by_", "csv_", "safe_", "listify", "market_bucket", "observed_temp")):
        return (
            "shared_io_and_parsing_helpers",
            f"{target_base}_io.py",
            "phase_2_helper_extraction",
            "small local IO/parsing helpers that can move only with compatibility tests",
        )
    if "source_split" in lower or lower.startswith("observed_source_split"):
        return (
            "source_split_evidence_journal",
            f"{target_base}_source_split.py",
            "phase_3_after_journal_tests",
            "source split journal, replay samples, and durability rules",
        )
    if lower.endswith("_detail") or lower in {"root_cause", "source_detail", "resolution_detail"}:
        return (
            "repair_detail_classifiers",
            f"{target_base}_repair_details.py",
            "phase_3_after_characterization_tests",
            "root-cause/detail classifiers; require characterization tests before extraction",
        )
    if _contains_any(lower, ("priority", "diagnostic", "queue", "exposure", "settlement_status")):
        return (
            "source_repair_prioritization",
            f"{target_base}_prioritization.py",
            "phase_3_after_behavior_tests",
            "priority, lane exposure, and hard diagnostic helpers that affect operator interpretation",
        )
    if lower == "build_payload":
        return (
            "payload_builder",
            f"{target_base}_payload.py",
            "phase_3_after_end_to_end_tests",
            "main aggregation body; split last after helper groups are tested",
        )
    return (
        "manual_review_residual",
        f"{target_base}_manual_review.py",
        "phase_3_manual_review",
        "residual symbol needs owner decision before any move",
    )


def build_split_review(root: Path = ROOT, *, script_path: str) -> dict[str, object]:
    path, text, tree = read_source(root, script_path)
    symbols = top_level_symbols(tree)
    grouped: dict[tuple[str, str, str, str], list[ScriptSymbol]] = {}
    for symbol in symbols:
        grouped.setdefault(group_for(symbol, script_path), []).append(symbol)

    groups: list[ScriptSplitGroup] = []
    for (group, target, phase, rationale), members in sorted(grouped.items()):
        lines = [member.line_start for member in members]
        ends = [member.line_end for member in members]
        groups.append(
            ScriptSplitGroup(
                group=group,
                target_path_hint=target,
                migration_phase=phase,
                rationale=rationale,
                symbol_count=len(members),
                public_symbols=sum(1 for member in members if member.public and member.kind != "constant"),
                long_symbols=sum(1 for member in members if member.loc >= LONG_SYMBOL_LINES),
                line_start=min(lines) if lines else 0,
                line_end=max(ends) if ends else 0,
                symbols=", ".join(member.name for member in members),
            )
        )
    groups.sort(key=lambda row: (row.migration_phase, row.group))
    by_phase = Counter(group.migration_phase for group in groups)
    by_group = {group.group: group.symbol_count for group in groups}
    long_symbols = [symbol for symbol in symbols if symbol.loc >= LONG_SYMBOL_LINES]
    long_symbols.sort(key=lambda symbol: (-symbol.loc, symbol.name))
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "script_split_review",
        "read_only": True,
        "script_path": script_path,
        "loc": len(text.splitlines()),
        "size_bytes": path.stat().st_size,
        "summary": {
            "symbols": len(symbols),
            "public_symbols": sum(1 for symbol in symbols if symbol.public and symbol.kind != "constant"),
            "groups": len(groups),
            "long_symbol_rows": len(long_symbols),
            "long_symbol_threshold_lines": LONG_SYMBOL_LINES,
            "by_phase": dict(sorted(by_phase.items())),
            "by_group": dict(sorted(by_group.items())),
            "imports": import_modules(tree),
            "next_action": "add characterization/snapshot tests for top long symbols before extracting helpers",
        },
        "symbols": [asdict(symbol) for symbol in symbols],
        "groups": [asdict(group) for group in groups],
        "long_symbols": [asdict(symbol) for symbol in long_symbols],
    }


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    script_path = str(payload.get("script_path") or "script")
    slug = slug_for(script_path)
    json_path = output_dir / f"script_split_review_{slug}.json"
    csv_path = output_dir / f"script_split_review_{slug}.csv"
    md_path = output_dir / f"script_split_review_{slug}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("groups", []) if isinstance(row, Mapping)]
    fieldnames = [
        "group",
        "target_path_hint",
        "migration_phase",
        "rationale",
        "symbol_count",
        "public_symbols",
        "long_symbols",
        "line_start",
        "line_end",
        "symbols",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Script Split Review",
        "",
        f"- Script: `{script_path}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- LOC: `{payload.get('loc')}`",
        f"- Symbols: `{summary_map.get('symbols')}`",
        f"- Public symbols: `{summary_map.get('public_symbols')}`",
        f"- Groups: `{summary_map.get('groups')}`",
        f"- Long symbol rows: `{summary_map.get('long_symbol_rows')}`",
        f"- By phase: `{summary_map.get('by_phase')}`",
        f"- Imports: `{summary_map.get('imports')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Proposed Groups",
        "",
    ]
    for row in rows:
        lines.extend(
            [
                f"### `{row.get('group')}`",
                "",
                f"- Target hint: `{row.get('target_path_hint')}`",
                f"- Phase: `{row.get('migration_phase')}`",
                f"- Symbols: `{row.get('symbol_count')}` public=`{row.get('public_symbols')}` long=`{row.get('long_symbols')}` lines=`{row.get('line_start')}-{row.get('line_end')}`",
                f"- Rationale: {row.get('rationale')}",
                f"- Members: `{row.get('symbols')}`",
                "",
            ]
        )
    long_symbols = [row for row in payload.get("long_symbols", []) if isinstance(row, Mapping)]
    lines.extend(["## Long Symbols", ""])
    if long_symbols:
        for row in long_symbols[:50]:
            lines.append(f"- `{row.get('name')}` kind=`{row.get('kind')}` loc={row.get('loc')} lines={row.get('line_start')}-{row.get('line_end')}")
    else:
        lines.append("- None.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script_path", help="Tracked script path to review")
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_split_review(script_path=args.script_path)
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "script_split_review "
        f"script={payload['script_path']} "
        f"loc={payload['loc']} "
        f"groups={summary['groups']} "
        f"symbols={summary['symbols']} "
        f"long_symbol_rows={summary['long_symbol_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
