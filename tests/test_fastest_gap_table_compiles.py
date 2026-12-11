"""Offline ARTIQ compiles of the fastest loop's gap table: off, fixed and scanned (no core-device connection;
feedback_compile_harness.py). Kept apart from test_fastest_gap_table.py: that file's host harness replaces the
core driver's clock for its whole module. Skipped without %db% / %code%.
"""
import os

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("db") and os.environ.get("code")),
                                reason="needs the lab env vars %db% and %code%")

from feedback_compile_harness import EXPT, _build, _compile  # noqa: E402

TABLE3 = "self.p.fastest_gap_table_mu = np.array([[5000, 5000], [51792, 5000]], dtype=np.int64)"


@pytest.fixture(autouse=True)
def _no_liveod(monkeypatch):
    import waxx.util.live_od.live_od_client as c

    def refuse(*a, **k):
        raise RuntimeError("test: no liveOD connection")

    monkeypatch.setattr(c.LiveODClient, "__init__", refuse)


def _text(lines):
    return EXPT.replace("        self.p.N_repeats = 1\n", "        self.p.N_repeats = 1\n" + "".join(
        f"        {line}\n" for line in lines))


@pytest.mark.parametrize("lines", [
    [], [TABLE3, "self.p.fastest_gap_pattern = 1"],
    [TABLE3, "self.xvar('fastest_gap_pattern', np.array([0, 1]))"]], ids=["off", "fixed", "scanned"])
def test_compiles(monkeypatch, tmp_path, lines):
    cls, exp, dm = _build(monkeypatch, tmp_path, expt=_text(lines))
    try:
        assert int(exp.p.fastest_gap_table_on) == int(bool(lines))
        _compile(cls, exp)
    finally:
        dm.close_devices()
