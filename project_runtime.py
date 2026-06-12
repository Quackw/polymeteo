import sys

from core import project_runtime as _impl

sys.modules[__name__] = _impl
