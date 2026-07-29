#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "usage: $0 RELEASE_ARCHIVE RELEASE_NAME" >&2
  exit 2
fi

archive=$1
release_name=$2
release_root=/opt/polymeteo_releases
release_dir="${release_root}/${release_name}"
current_link="${release_root}/current"
executor_root=/opt/polymeteo_executor
prepare_only=${POLYMETEO_PREPARE_ONLY:-0}

if [[ ! -f "$archive" ]]; then
  echo "release archive not found: $archive" >&2
  exit 2
fi

if [[ ! "$release_name" =~ ^[0-9]{8}T[0-9]{4}Z$ ]]; then
  echo "release name must look like 20260729T1210Z" >&2
  exit 2
fi

if [[ -e "$release_dir" ]]; then
  echo "release already exists: $release_dir" >&2
  exit 2
fi

archive_listing=$(tar -tzf "$archive")
if grep -Eq '(^/|(^|/)\.\.(/|$))' <<<"$archive_listing"; then
  echo "release archive contains an unsafe path" >&2
  exit 2
fi
if grep -Eq '^(\./)?(\.env|\.venv|data|reports|runtime|logs|outputs|archive|backups|cache)(/|$)' <<<"$archive_listing"; then
  echo "release archive contains persistent data or secrets" >&2
  exit 2
fi

mkdir -p "$release_root" "$release_dir"
tar -xzf "$archive" -C "$release_dir"

if [[ ! -f "${release_dir}/polymeteo_unified.py" ]]; then
  echo "release does not contain polymeteo_unified.py" >&2
  exit 2
fi
if [[ ! -f "${release_dir}/RELEASE.json" ]] \
  || ! grep -Fq "\"release_name\": \"${release_name}\"" "${release_dir}/RELEASE.json" \
  || ! grep -Eq '"commit": "[0-9a-f]{40}"' "${release_dir}/RELEASE.json"; then
  echo "release metadata is missing or invalid" >&2
  exit 2
fi

for persistent in .env .venv data reports runtime logs outputs archive; do
  source_path="${executor_root}/${persistent}"
  target_path="${release_dir}/${persistent}"
  if [[ ! -e "$source_path" && ! -L "$source_path" ]]; then
    continue
  fi
  if [[ -e "$target_path" || -L "$target_path" ]]; then
    echo "persistent target unexpectedly exists: $target_path" >&2
    exit 2
  fi
  ln -s "$source_path" "$target_path"
done

"${executor_root}/.venv/bin/python" -B -c \
  "from pathlib import Path; path = Path('${release_dir}/polymeteo_unified.py'); compile(path.read_text(), str(path), 'exec')" \
  </dev/null

if [[ -f "${release_dir}/SHA256SUMS" ]]; then
  (cd "$release_dir" && sha256sum --check SHA256SUMS)
fi

if [[ "$prepare_only" == "1" ]]; then
  echo "prepared release: $release_dir"
  exit 0
fi

ln -sfn "$release_dir" "${current_link}.new"
mv -Tf "${current_link}.new" "$current_link"

echo "installed release: $release_dir"
echo "current release: $(readlink -f "$current_link")"
