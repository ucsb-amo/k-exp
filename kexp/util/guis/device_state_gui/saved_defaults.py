"""What Device Control's "default" buttons fill in, from the saved
``kexp/config/expt_params.py`` (re-read when the file changes)."""

from __future__ import annotations

from types import SimpleNamespace


def build_defaults(params) -> SimpleNamespace:
    """The params with DAC and DDS frames made from them.  Both frames are
    given the params: their default argument is made once, at import."""
    from kexp.config.dac_id import dac_frame  # noqa: PLC0415
    from kexp.config.dds_id import dds_frame  # noqa: PLC0415
    dac = dac_frame(expt_params=params)
    dds = dds_frame(expt_params=params, dac_frame_obj=dac)
    return SimpleNamespace(params=params, dds=dds, dac=dac)


def saved_defaults():
    """The :class:`waxx.util.guis.saved_defaults.SavedDefaults` of this PC's
    ``expt_params.py``."""
    from waxx.util.guis.saved_defaults import SavedDefaults  # noqa: PLC0415
    from kexp.config import expt_params  # noqa: PLC0415
    return SavedDefaults(expt_params.__file__, expt_params.__name__, build_defaults)


__all__ = ["build_defaults", "saved_defaults"]
