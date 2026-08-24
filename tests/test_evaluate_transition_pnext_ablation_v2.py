from work.evaluate_transition_pnext_ablation_v2 import FEATURE_NAMES, GROUPS, drop


def test_drop_removes_only_requested_feature_positions() -> None:
    assert drop([10, 20, 30, 40], (1, 3)) == [10, 30]


def test_ablation_groups_reference_valid_feature_positions() -> None:
    assert len(FEATURE_NAMES) == 21
    for indices in GROUPS.values():
        assert all(0 <= index < len(FEATURE_NAMES) for index in indices)


def test_feature_groups_do_not_overlap_except_full() -> None:
    seen = set()
    for group, indices in GROUPS.items():
        if group == "FULL":
            continue
        assert seen.isdisjoint(indices)
        seen.update(indices)
    assert seen == set(range(len(FEATURE_NAMES)))
