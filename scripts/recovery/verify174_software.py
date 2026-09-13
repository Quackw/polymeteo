"""Verify the bounded server174 software/config recovery archive offline."""

import argparse
import hashlib
import json
import tarfile
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("archive", type=Path)
parser.add_argument("--report", type=Path)
args = parser.parse_args()

errors = []
with tarfile.open(args.archive, "r:gz") as archive:
    members = {member.name: member for member in archive.getmembers() if member.isfile()}
    manifest_member = members.get("RECOVERY/manifest.json")
    if manifest_member is None:
        raise SystemExit("MISSING_MANIFEST")
    manifest = json.loads(archive.extractfile(manifest_member).read())
    expected = dict(manifest.get("files", {}))
    expected.update(manifest.get("virtual_files", {}))
    for source_path, item in expected.items():
        name = source_path.lstrip("/")
        member = members.get(name)
        if member is None:
            errors.append({"path": source_path, "error": "MISSING"})
            continue
        body = archive.extractfile(member).read()
        if len(body) != item["size"]:
            errors.append({"path": source_path, "error": "SIZE_MISMATCH"})
        if hashlib.sha256(body).hexdigest() != item["sha256"]:
            errors.append({"path": source_path, "error": "HASH_MISMATCH"})

result = {
    "status": "VERIFIED" if not errors else "FAILED",
    "archive": str(args.archive),
    "verified_files": len(expected) - len(errors),
    "skipped": manifest.get("skipped", []),
    "errors": errors,
}
report = args.report or args.archive.with_suffix(args.archive.suffix + ".verification.json")
report.write_text(json.dumps(result, indent=2))
print(json.dumps({"status": result["status"], "verified_files": result["verified_files"],
                  "skipped": len(result["skipped"]), "errors": len(errors)}))
raise SystemExit(1 if errors else 0)
