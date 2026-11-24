"""Imaging beat lock feed-forward map.

The beat lock servo output is read on the Sampler (sampler_frame.img_beatlock_servo,
ch 5); a feed-forward voltage is added through the DAC
(dac_frame.img_beatlock_feed_forward, Zotino ch 13). Every set-point change
writes the beat ref DDS and the feed-forward together
(kexp.control.imaging_beat_lock.BeatLockImagingFF.set_imaging_detuning, the
baseline way the imaging detuning is set since 2026-11-23), so the drive is at
the new set point's voltage at once and the servo only takes up what the map
misses.

The map is keyed on the BEAT OFFSET, f_offset = N * f(beatlock_ref) in Hz
(N = ExptParams.N_offset_lock_reference_multiplier): the beat note frequency
itself, which does not depend on the imaging AO frequencies.

    drive(f_offset) = beatlock_ff_v_per_hz * f_offset + beatlock_ff_v0
    v_ff(f_offset) = BEATLOCK_FF_POLARITY * drive(f_offset)

then clamped to [BEATLOCK_FF_V_MIN, BEATLOCK_FF_V_MAX]. set_beat_offset refuses
offsets outside the lock's range (0.25-3.2 GHz at N = 8), so the line is never
used far outside the calibrated range.

What the map is (user, 2026-11-23): drive() is the D2-135 SERVO OUT (Sampler
ch 5) measured with the lock engaged and no feed-forward, at each offset -- the
drive the laser needs at that set point -- fit by a line
(kexp.analysis.beatlock_feed_forward). Linear since 2026-11-23 (user; was a
cubic): run 96784's cubic terms were resolved but a line differs from the cubic
by at most 43 mV over 0.25-3.2 GHz and 17 mV over 0.5-1.9 GHz, below the
servo's up/down hysteresis (23 mV rms). The D2-135 manual: SERVO OUT "monitors
the output signal that is fed back to the laser" and the FEED FORWARD INPUT "gets
summed in with the SERVO OUTPUT", so ch 5 is loop output + feed-forward; at DC
the loop integrates any feed-forward away and ch 5 does not see it (run 96784).

BEATLOCK_FF_POLARITY: a feed-forward step of +1 V moved ch 5 by -1.00 V within
15 us (run 96787), i.e. the feed-forward reaches the drive inverted. With
v_ff = -drive the loop output sits near 0 V at every set point and a jump needs
no loop slew (the manual: phase lock "typically in under 100 us").

To recalibrate: run kexp/experiments/calibration/beatlock_feed_forward_map.py
(no atoms). Its analyze() fits the run and, when no flag is raised, writes the
values below (the old line is commented out, the new one is tagged #run_id, date).
WAXX_CAL_NO_WRITE_BACK=1 vetoes the write. Check the jump response with
kexp/experiments/calibration/beatlock_feed_forward_jump_test.py.

Uncalibrated (both coefficients 0) the feed-forward is 0 V at every set point,
which is how the lock ran before the feed-forward existed.
"""
from artiq.experiment import portable, TFloat

# ---- written by kexp.analysis.beatlock_feed_forward ----
# beatlock_ff_cal_run_id = -1
# beatlock_ff_cal_run_id = 96784 #96784, 2026-11-23
beatlock_ff_cal_run_id = 96784 #96784, 2026-11-23
# cubic map in x = (f_offset - f_center) / f_halfspan, retired 2026-11-23 (user:
# a line is enough; see the module docstring). Its last values:
# beatlock_ff_f_center = 1.125e9 # Hz
# beatlock_ff_f_center = 1725000000.0 # Hz #96784, 2026-11-23
# beatlock_ff_f_halfspan = 0.675e9 # Hz
# beatlock_ff_f_halfspan = 1475000000.0 # Hz #96784, 2026-11-23
# beatlock_ff_c0 = 0. # V
# beatlock_ff_c0 = 0.6108 # +/- 0.0014 V #96784, 2026-11-23
# beatlock_ff_c1 = 0. # V
# beatlock_ff_c1 = 1.4613 # +/- 0.0039 V #96784, 2026-11-23
# beatlock_ff_c2 = 0. # V
# beatlock_ff_c2 = -0.0360 # +/- 0.0029 V #96784, 2026-11-23
# beatlock_ff_c3 = 0. # V
# beatlock_ff_c3 = 0.0516 # +/- 0.0057 V #96784, 2026-11-23
# beatlock_ff_v_per_hz = 0.0e+00 # V/Hz
beatlock_ff_v_per_hz = 1.0124e-09 # +/- 1.3e-12 V/Hz #96784, 2026-11-23
# beatlock_ff_v0 = 0. # V
beatlock_ff_v0 = -1.1480 # +/- 0.0026 V #96784, 2026-11-23

# ---- fixed by hand ----
# Hard limits of the feed-forward DAC output, in every path that writes it
# (set_beat_offset raises outside them, the map clamps to them).
# The feed-forward input takes +/- 10 V (user, 2026-11-23); 9.99 V is the
# Zotino channel's max_v.
BEATLOCK_FF_V_MIN = -9.99
BEATLOCK_FF_V_MAX = 9.99
# The beat lock sign (ExptParams.beatlock_sign) the map holds for: with the
# other sign the laser sits on the other side of the reference and the map is
# meaningless. BeatLockImagingFF holds the feed-forward at 0 V (and warns at
# every prepare) when they differ.
BEATLOCK_FF_SIGN = -1
# Sign with which the feed-forward input reaches the laser drive, relative to
# the SERVO OUT monitor: -1 from run 96787 (2026-11-23; +1 V of feed-forward
# step -> -1.00 V on ch 5 at 17-55 us, both jump directions). Before this
# constant existed the map was applied as +drive (2026-11-23 from 16:36; run
# 96787 is the only run that used it on purpose).
BEATLOCK_FF_POLARITY = -1. # from run 96787, set 2026-11-23 after code-99 chain 7808-7810 (96788-96790, which ran on +1)

# ---- jump settle time (written by kexp.analysis.beatlock_settle) ----
# Time from a set-point change (DDS + feed-forward together, the baseline) until
# the f1m1 atoms absorb >= 80 % of the no-jump level, vs the beat-offset step:
#     t_settle = beatlock_settle_t0 + beatlock_settle_s_per_hz * |step|
# Measured with atoms (HF tweezer BEC; jumps onto the f1m1 line from the red
# side). Each arrival time is a point of the scan's delay grid at which the
# signal is on to stay, i.e. an upper bound; the fit is over those points.
# Valid for steps up to the largest measured (see the run ids); it is not a
# guarantee of the laser frequency, only of the atoms' absorption.
# beatlock_settle_cal_runs = ()
beatlock_settle_cal_runs = (96794, 96797) #96794+96797, 2026-11-23
# beatlock_settle_t0 = 0. # s
beatlock_settle_t0 = 0.000018 # +/- 3.5e-05 s #96794+96797, 2026-11-23
# beatlock_settle_s_per_hz = 0. # s/Hz
beatlock_settle_s_per_hz = 2.13e-13 # +/- 3.9e-14 s/Hz #96794+96797, 2026-11-23
# Returned while uncalibrated (s_per_hz <= 0): 96792/96794 had the atoms on
# resonance within 0.5 ms of a ~1 GHz step even without the feed-forward.
BEATLOCK_SETTLE_FALLBACK = 1.e-3 # s
# Step assumed when the starting set point is unknown (no set-point change yet
# in this kernel): the lock's span.
BEATLOCK_SETTLE_UNKNOWN_STEP = 3.e9 # Hz

@portable(flags={"fast-math"})
def beatlock_settle_time(step) -> TFloat:
    """Settle time (s) of a beat-offset step of |step| Hz."""
    if step < 0.:
        step = -step
    if beatlock_settle_s_per_hz <= 0.:
        return BEATLOCK_SETTLE_FALLBACK
    return beatlock_settle_t0 + beatlock_settle_s_per_hz * step

@portable(flags={"fast-math"})
def beatlock_feed_forward_v(f_offset) -> TFloat:
    """The feed-forward DAC voltage for beat offset f_offset (Hz)."""
    v = BEATLOCK_FF_POLARITY * (beatlock_ff_v_per_hz * f_offset + beatlock_ff_v0)
    if v > BEATLOCK_FF_V_MAX:
        v = BEATLOCK_FF_V_MAX
    elif v < BEATLOCK_FF_V_MIN:
        v = BEATLOCK_FF_V_MIN
    return v
