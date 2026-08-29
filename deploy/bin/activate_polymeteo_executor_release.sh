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
installer="$(dirname "$0")/install_polymeteo_executor_release.sh"
unit_root=/etc/systemd/system
backup_dir=$(mktemp -d)
previous_release=$(readlink -f "$current_link" 2>/dev/null || true)
transaction_started=0

units=(
  "polymeteo-executor-174.service:polymeteo-executor.service"
  "polymeteo-executor-state-publish.service:polymeteo-executor-state-publish.service"
  "polymeteo-executor-state-publish.timer:polymeteo-executor-state-publish.timer"
  "polymeteo-source-high-water-receipt-publish.service:polymeteo-source-high-water-receipt-publish.service"
  "polymeteo-source-high-water-receipt-publish.path:polymeteo-source-high-water-receipt-publish.path"
  "polymeteo-heavy-context-refresh.service:polymeteo-heavy-context-refresh.service"
  "polymeteo-heavy-context-refresh.timer:polymeteo-heavy-context-refresh.timer"
)

rollback() {
  status=$?
  if [[ "$transaction_started" == "1" && "$status" -ne 0 ]]; then
    if [[ -n "$previous_release" ]]; then
      ln -sfn "$previous_release" "${current_link}.rollback"
      mv -Tf "${current_link}.rollback" "$current_link"
    fi
    for mapping in "${units[@]}"; do
      destination=${mapping#*:}
      if [[ -f "${backup_dir}/${destination}" ]]; then
        install -m 0644 "${backup_dir}/${destination}" "${unit_root}/${destination}.rollback"
        mv -Tf "${unit_root}/${destination}.rollback" "${unit_root}/${destination}"
      elif [[ -f "${backup_dir}/${destination}.absent" ]]; then
        rm -f "${unit_root}/${destination}"
      fi
    done
    systemctl daemon-reload
    if [[ -f "${backup_dir}/polymeteo-heavy-context-refresh.timer.absent" ]]; then
      systemctl disable --now polymeteo-heavy-context-refresh.timer || true
    fi
    systemctl restart polymeteo-executor.service || true
  fi
  rm -rf "$backup_dir"
  exit "$status"
}
trap rollback EXIT

POLYMETEO_PREPARE_ONLY=1 "$installer" "$archive" "$release_name"

for mapping in "${units[@]}"; do
  source_name=${mapping%%:*}
  destination=${mapping#*:}
  source_path="${release_dir}/deploy/systemd/${source_name}"
  if [[ ! -f "$source_path" ]]; then
    echo "release is missing unit: $source_name" >&2
    exit 2
  fi
  if [[ -f "${unit_root}/${destination}" ]]; then
    cp -p "${unit_root}/${destination}" "${backup_dir}/${destination}"
  else
    touch "${backup_dir}/${destination}.absent"
  fi
  install -m 0644 "$source_path" "${unit_root}/${destination}.incoming"
done

transaction_started=1
for mapping in "${units[@]}"; do
  destination=${mapping#*:}
  mv -Tf "${unit_root}/${destination}.incoming" "${unit_root}/${destination}"
done
ln -sfn "$release_dir" "${current_link}.new"
mv -Tf "${current_link}.new" "$current_link"
systemctl daemon-reload
systemctl enable polymeteo-executor.service polymeteo-executor-state-publish.timer polymeteo-source-high-water-receipt-publish.path polymeteo-heavy-context-refresh.timer
systemctl restart polymeteo-executor.service
systemctl restart polymeteo-executor-state-publish.timer
systemctl restart polymeteo-source-high-water-receipt-publish.path
systemctl restart polymeteo-heavy-context-refresh.timer
systemctl start polymeteo-executor-state-publish.service

systemctl is-active --quiet polymeteo-executor.service
systemctl is-active --quiet polymeteo-executor-state-publish.timer
systemctl is-active --quiet polymeteo-source-high-water-receipt-publish.path
systemctl is-active --quiet polymeteo-heavy-context-refresh.timer
safe_environment=$(systemctl show polymeteo-executor.service --property=Environment --value)
grep -q 'POLYMETEO_AUTO_BOT_ENABLED=false' <<<"$safe_environment"
grep -q 'POLYMETEO_LIVE_TRADING_ENABLED=false' <<<"$safe_environment"
grep -q 'POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false' <<<"$safe_environment"
grep -q 'POLYMETEO_TELEGRAM_LISTENER_ENABLED=false' <<<"$safe_environment"
grep -q 'POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false' <<<"$safe_environment"
heavy_safe_environment=$(systemctl show polymeteo-heavy-context-refresh.service --property=Environment --value)
grep -q 'POLYMETEO_AUTO_BOT_ENABLED=false' <<<"$heavy_safe_environment"
grep -q 'POLYMETEO_LIVE_TRADING_ENABLED=false' <<<"$heavy_safe_environment"
grep -q 'POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false' <<<"$heavy_safe_environment"

transaction_started=0
echo "activated release: $(readlink -f "$current_link")"
