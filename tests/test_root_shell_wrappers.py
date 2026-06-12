from __future__ import annotations

import subprocess
from pathlib import Path

from project_paths import BASE_DIR


ROOT_WRAPPERS = {
    "auto_restart.sh": "scripts/bin/auto_restart.sh",
    "bot_supervisor.sh": "scripts/bin/bot_supervisor.sh",
    "check_health.sh": "scripts/bin/check_health.sh",
    "restart_bot.sh": "scripts/bin/restart_bot.sh",
    "run_bot.sh": "scripts/bin/run_bot.sh",
    "stop_bot.sh": "scripts/bin/stop_bot.sh",
}


def test_root_shell_wrappers_delegate_to_scripts_bin_targets() -> None:
    for wrapper_name, target_rel in ROOT_WRAPPERS.items():
        wrapper_path = BASE_DIR / wrapper_name
        target_path = BASE_DIR / target_rel
        wrapper_text = wrapper_path.read_text(encoding="utf-8")

        assert target_path.exists(), target_rel
        assert f'scripts/bin/{Path(target_rel).name}' in wrapper_text, wrapper_name
        assert 'exec bash "$SCRIPT_DIR/scripts/bin/' in wrapper_text, wrapper_name


def test_root_shell_wrappers_and_targets_are_shell_parse_clean() -> None:
    for wrapper_name, target_rel in ROOT_WRAPPERS.items():
        subprocess.run(["bash", "-n", wrapper_name], cwd=BASE_DIR, check=True)
        subprocess.run(["bash", "-n", target_rel], cwd=BASE_DIR, check=True)
