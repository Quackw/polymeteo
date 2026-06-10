#!/usr/bin/env python3
"""Read-only API review for one package module cleanup candidate."""

from __future__ import annotations

import argparse
import ast
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import package_module_inventory as inventory


REPORT_DIR = ROOT / "reports" / "analysis"


@dataclass(frozen=True)
class ApiSymbolRow:
    name: str
    kind: str
    line_start: int
    line_end: int
    size_lines: int
    public: bool
    cluster: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def slug_for(path: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", Path(path).with_suffix("").as_posix()).strip("_")


def parse_tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def exported_names(tree: ast.AST) -> set[str]:
    exports: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "__all__" for target in node.targets):
            continue
        if isinstance(node.value, (ast.List, ast.Tuple)):
            for item in node.value.elts:
                if isinstance(item, ast.Constant) and isinstance(item.value, str):
                    exports.add(item.value)
    return exports


def cluster_for(name: str) -> str:
    prefixes = (
        "build_",
        "render_",
        "write_",
        "load_",
        "parse_",
        "classify_",
        "fmt",
        "_",
    )
    for prefix in prefixes:
        if name.startswith(prefix):
            return prefix.rstrip("_") or "private"
    if name.isupper():
        return "constant"
    return name.split("_", 1)[0] if "_" in name else "misc"


def top_level_symbols(tree: ast.AST) -> list[ApiSymbolRow]:
    exports = exported_names(tree)
    rows: list[ApiSymbolRow] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = node.name
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            line_start = int(getattr(node, "lineno", 0) or 0)
            line_end = int(getattr(node, "end_lineno", line_start) or line_start)
            public = name in exports or not name.startswith("_")
            rows.append(
                ApiSymbolRow(
                    name=name,
                    kind=kind,
                    line_start=line_start,
                    line_end=line_end,
                    size_lines=max(1, line_end - line_start + 1),
                    public=public,
                    cluster=cluster_for(name),
                )
            )
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    name = target.id
                    line_start = int(getattr(node, "lineno", 0) or 0)
                    line_end = int(getattr(node, "end_lineno", line_start) or line_start)
                    rows.append(
                        ApiSymbolRow(
                            name=name,
                            kind="constant",
                            line_start=line_start,
                            line_end=line_end,
                            size_lines=max(1, line_end - line_start + 1),
                            public=True,
                            cluster="constant",
                        )
                    )
    return rows


def importers_for(root: Path, module_path: str) -> list[str]:
    try:
        tracked = inventory.git_ls_files(root=root)
    except Exception:
        tracked = sorted(str(path.relative_to(root)) for path in root.rglob("*.py"))
    module = inventory.module_name_for(module_path)
    refs = inventory.import_reference_map(root, tracked)
    return sorted(refs.get(module, set()))


def build_api_review(root: Path = ROOT, *, module_path: str) -> dict[str, object]:
    path = root / module_path
    tree = parse_tree(path)
    symbols = top_level_symbols(tree)
    by_kind = Counter(row.kind for row in symbols)
    by_cluster = Counter(row.cluster for row in symbols)
    public_symbols = [row for row in symbols if row.public and row.kind != "constant"]
    large_symbols = [row for row in symbols if row.size_lines >= 80]
    importers = importers_for(root, module_path)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "package_module_api_review",
        "read_only": True,
        "module_path": module_path,
        "summary": {
            "symbols": len(symbols),
            "public_symbols": len(public_symbols),
            "large_symbols": len(large_symbols),
            "by_kind": dict(sorted(by_kind.items())),
            "by_cluster": dict(sorted(by_cluster.items())),
            "direct_importers": importers,
            "next_action": "map owner/split groups from public clusters before editing this module",
        },
        "symbols": [asdict(row) for row in symbols],
    }


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    module_path = str(payload.get("module_path") or "module")
    slug = slug_for(module_path)
    json_path = output_dir / f"package_module_api_review_{slug}.json"
    csv_path = output_dir / f"package_module_api_review_{slug}.csv"
    md_path = output_dir / f"package_module_api_review_{slug}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("symbols", []) if isinstance(row, Mapping)]
    fieldnames = ["name", "kind", "line_start", "line_end", "size_lines", "public", "cluster"]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Package Module API Review",
        "",
        f"- Module: `{module_path}`",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Symbols: `{summary_map.get('symbols')}`",
        f"- Public symbols: `{summary_map.get('public_symbols')}`",
        f"- Large symbols: `{summary_map.get('large_symbols')}`",
        f"- By kind: `{summary_map.get('by_kind')}`",
        f"- By cluster: `{summary_map.get('by_cluster')}`",
        f"- Direct importers: `{summary_map.get('direct_importers')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Largest Symbols",
        "",
    ]
    for row in sorted(rows, key=lambda item: int(item.get("size_lines") or 0), reverse=True)[:30]:
        lines.append(
            f"- `{row.get('name')}` kind={row.get('kind')} lines={row.get('size_lines')} "
            f"public={row.get('public')} cluster=`{row.get('cluster')}`"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module_path", help="Tracked package module path, e.g. legacy/project_paris_dual_readiness.py")
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_api_review(module_path=args.module_path)
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "package_module_api_review "
        f"module={payload['module_path']} "
        f"symbols={summary['symbols']} "
        f"public_symbols={summary['public_symbols']} "
        f"large_symbols={summary['large_symbols']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
