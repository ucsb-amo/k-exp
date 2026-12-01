"""Moved to ``waxa.analysis.rabi.posterior`` (2026-12-01); this name is that module."""
import sys

from waxa.analysis.rabi import posterior as _moved

sys.modules[__name__] = _moved
