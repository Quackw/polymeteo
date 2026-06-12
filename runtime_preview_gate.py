"""Compatibility module alias for runtime preview gate helpers."""

import sys

from gates import project_runtime_preview_gate as _impl

sys.modules[__name__] = _impl
