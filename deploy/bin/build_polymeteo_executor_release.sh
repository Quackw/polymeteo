#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "usage: $0 SOURCE_REPOSITORY RELEASE_ARCHIVE RELEASE_NAME" >&2
  exit 2
fi

source_repo=$1
archive=$2
release_name=$3

if [[ ! "$release_name" =~ ^[0-9]{8}T[0-9]{4}Z$ ]]; then
  echo "release name must look like 20260729T1210Z" >&2
  exit 2
fi
if ! git -C "$source_repo" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "source repository is not a Git worktree: $source_repo" >&2
  exit 2
fi
if [[ -e "$archive" ]]; then
  echo "archive already exists: $archive" >&2
  exit 2
fi

temporary=$(mktemp -d)
chmod 0755 "$temporary"
cleanup() {
  rm -rf "$temporary"
}
trap cleanup EXIT
commit=$(git -C "$source_repo" rev-parse HEAD)
built_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)

tracked_paths=$(git -C "$source_repo" ls-tree -r --name-only HEAD)
if grep -Eq '^(\.env|\.venv)(/|$)' <<<"$tracked_paths"; then
  echo "Git commit contains persistent data or secrets" >&2
  exit 2
fi

git -C "$source_repo" archive HEAD -- . \
  ':(exclude).env' \
  ':(exclude).venv' \
  ':(exclude)data' \
  ':(exclude)reports' \
  ':(exclude)runtime' \
  ':(exclude)logs' \
  ':(exclude)outputs' \
  ':(exclude)archive' \
  ':(exclude)backups' \
  ':(exclude)cache' \
  | tar -xf - -C "$temporary"
if find "$temporary" -maxdepth 1 \( \
  -name .env -o -name .venv -o -name data -o -name reports \
  -o -name runtime -o -name logs -o -name outputs -o -name backups \
  -o -name archive -o -name cache \
\) -print -quit | grep -q .; then
  echo "Git archive unexpectedly contains persistent data or secrets" >&2
  exit 2
fi

printf '{\n  "release_name": "%s",\n  "commit": "%s",\n  "built_at_utc": "%s"\n}\n' \
  "$release_name" "$commit" "$built_at" >"${temporary}/RELEASE.json"

(
  cd "$temporary"
  find . -type f ! -name SHA256SUMS -print0 \
    | sort -z \
    | xargs -0 sha256sum > SHA256SUMS
)
COPYFILE_DISABLE=1 tar --no-xattrs -czf "$archive" -C "$temporary" .

echo "release: $release_name"
echo "commit: $commit"
echo "archive: $archive"
echo "sha256: $(sha256sum "$archive" | awk '{print $1}')"
