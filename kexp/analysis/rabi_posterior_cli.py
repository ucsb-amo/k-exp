"""Moved to ``waxa.analysis.rabi.posterior_cli`` (2026-12-01); this name is that module,
and ``python -m kexp.analysis.rabi_posterior_cli`` still runs it."""
import sys

from waxa.analysis.rabi import posterior_cli as _moved

if __name__ == "__main__":
    _moved.main()
else:
    sys.modules[__name__] = _moved
