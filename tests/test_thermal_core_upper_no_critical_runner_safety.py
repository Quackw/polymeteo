from pathlib import Path


RUNNER = Path("scripts/thermal_core_upper_no_critical_runner.sh")


def test_upper_no_critical_runner_skips_legacy_early_executor_by_default() -> None:
    text = RUNNER.read_text(encoding="utf-8")

    assert (
        'POLYMETEO_UPPER_NO_CRITICAL_RUN_CANDIDATE_GENERATOR="${POLYMETEO_UPPER_NO_CRITICAL_ALLOW_CANDIDATE_GENERATOR:-0}"'
        in text
    )
    assert 'if [[ "$POLYMETEO_UPPER_NO_CRITICAL_RUN_CANDIDATE_GENERATOR" == "1" ]]; then' in text
    assert "upper_no_critical_candidate_generator_skipped" in text
    assert (
        'POLYMETEO_UPPER_NO_CRITICAL_RUN_LEGACY_EARLY="${POLYMETEO_UPPER_NO_CRITICAL_ALLOW_LEGACY_EARLY:-0}"'
        in text
    )
    assert 'if [[ "$POLYMETEO_UPPER_NO_CRITICAL_RUN_LEGACY_EARLY" == "1" ]]; then' in text
    assert "upper_no_critical_legacy_early_executor_skipped" in text
    assert text.count("run_step scripts/thermal_core_upper_no_early_executor.py") == 1


def test_upper_no_critical_runner_closes_lock_fd_for_children() -> None:
    text = RUNNER.read_text(encoding="utf-8")

    assert 'timeout "$step_timeout" "$python_bin" "$script_path" 9>&-' in text
    assert '"$python_bin" "$script_path" 9>&-' in text
    assert 'sleep "$interval" 9>&-' in text
