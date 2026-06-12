import sys

from analysis import project_system_source_reliability_hardening as _impl

if __name__ == "__main__":
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
