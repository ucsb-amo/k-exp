"""Shared post-evaporation hold of number_pci_vs_hold_apd.py and
number_pci_vs_hold_andor.py (2026-11-23): ONE definition of the hold array and
of the hold kernel, so the two runs cannot drift apart.

Hold definition (t_hold_post_evap, seconds, measured from the end of
prepare_hf_tweezers()):
    0           no hold; the read / the tweezer release follows the common 1 ms
    >= 47 ms    delay(2 ms), ramp_down_painting() (45 ms, p.t_tweezer_paint_rampdown1),
                then a plain delay for the rest (hold - 47 ms)
    0 < hold < 47 ms is refused in prepare (the painting ramp does not fit).
Both runs then wait the same common 1 ms (hold_post_evap ends with it) before
the first read (APD) / the tweezer release (Andor).
"""
import numpy as np
from artiq.experiment import kernel
from artiq.language import delay

T_HOLD_FIXED = 2.e-3                  # delay before the painting ramp-off
HOLDS = np.array([0., 50., 100., 200., 300., 400., 500., 600.]) * 1.e-3   # s
N_REPEATS = 8                         # 8 holds x 8 repeats = 64 shots
T_COMMON_AFTER = 1.e-3                # after the hold, both runs


class HoldPostEvap:
    """Mixin: add_hold_xvar() in prepare() before finish_prepare(), then
    hold_post_evap() in scan_kernel() right after prepare_hf_tweezers()."""

    def add_hold_xvar(self):
        t_min = T_HOLD_FIXED + self.p.t_tweezer_paint_rampdown1
        for h in HOLDS:
            if h != 0. and h < t_min:
                raise ValueError(f"hold {h * 1e3:.1f} ms is shorter than the 2 ms + painting "
                                 f"ramp-off ({t_min * 1e3:.1f} ms); allowed: 0 or >= that")
        self.p.t_hold_post_evap = 0.
        self.xvar('t_hold_post_evap', HOLDS)
        self.p.N_repeats = N_REPEATS

    @kernel
    def hold_post_evap(self):
        if self.p.t_hold_post_evap > 0.:
            delay(T_HOLD_FIXED)
            self.ramp_down_painting()          # 45 ms
            delay(self.p.t_hold_post_evap - T_HOLD_FIXED - self.p.t_tweezer_paint_rampdown1)
        delay(T_COMMON_AFTER)
