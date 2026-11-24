"""The K machine's imaging beat lock: BeatLockImagingPID plus the beat lock
feed-forward DAC (dac_frame.img_beatlock_feed_forward, Zotino ch 13).

Every set-point change writes the beat ref DDS and the feed-forward DAC
together: the feed-forward gets the drive voltage the set point needs
(kexp.calibrations.beatlock.beatlock_feed_forward_v, the servo output measured
at that beat offset), so the servo only has to take up what the map misses.
This is the baseline way the imaging detuning is set (user, 2026-11-23):
Image.set_imaging_detuning, set_high_field_imaging, imaging.init() and the
monitor's imaging composite op all go through set_imaging_detuning here.
"""
from artiq.experiment import kernel, portable, TFloat
from artiq.language.core import now_mu, at_mu

from waxx.control.beat_lock import BeatLockImagingPID
from waxx.control.artiq import DAC_CH

from kexp.calibrations.beatlock import (beatlock_feed_forward_v,
                                        beatlock_settle_time,
                                        BEATLOCK_SETTLE_UNKNOWN_STEP,
                                        beatlock_ff_cal_run_id,
                                        BEATLOCK_FF_SIGN,
                                        BEATLOCK_FF_V_MIN, BEATLOCK_FF_V_MAX)


class BeatLockImagingFF(BeatLockImagingPID):
    def __init__(self, dac_feed_forward=DAC_CH, **kwargs):
        self.dac_ff = dac_feed_forward
        super().__init__(**kwargs)
        # The map holds for one beat lock sign: with the other the laser sits
        # on the other side of the reference. Then the feed-forward is held at
        # 0 V (the pre-2026-11-23 behaviour) and this says so at every prepare.
        self._ff_map_on = int(self._beat_sign) == int(BEATLOCK_FF_SIGN)
        # the beat offset last set in this kernel (Hz); < 0 = not set yet
        self._f_offset_now = -1.
        if beatlock_ff_cal_run_id >= 0 and not self._ff_map_on:
            print(f"WARNING: beatlock_sign {self._beat_sign} differs from the feed-forward map's "
                  f"BEATLOCK_FF_SIGN {BEATLOCK_FF_SIGN} (kexp/calibrations/beatlock.py): the imaging "
                  f"beat lock feed-forward is held at 0 V. Recalibrate with "
                  f"experiments/calibration/beatlock_feed_forward_map.py.")

    @portable(flags={"fast-math"})
    def feed_forward_v(self, f_offset) -> TFloat:
        """The feed-forward voltage for beat offset f_offset (Hz): the map's
        value (0 V while uncalibrated), or 0 V when the sign does not match."""
        if self._ff_map_on:
            return beatlock_feed_forward_v(f_offset)
        return 0.

    @portable(flags={"fast-math"})
    def settle_time_offset(self, f_offset) -> TFloat:
        """Settle time (s) of a change from the current beat offset to f_offset
        (kexp.calibrations.beatlock.beatlock_settle_time); the lock's span is
        assumed when nothing has been set yet in this kernel."""
        step = BEATLOCK_SETTLE_UNKNOWN_STEP
        if self._f_offset_now >= 0.:
            step = f_offset - self._f_offset_now
        return beatlock_settle_time(step)

    @kernel(flags={"fast-math"})
    def settle_time_to(self, frequency_detuned) -> TFloat:
        """Settle time (s) of a change from the current set point to the imaging
        detuning frequency_detuned (Hz), without changing anything: use it to
        schedule the change ahead of an image."""
        f_offset = self.imaging_detuning_to_beat_ref(frequency_detuned=frequency_detuned) \
            * self._N_beatref_mult
        return self.settle_time_offset(f_offset)

    @kernel(flags={"fast-math"})
    def set_imaging_detuning(self, frequency_detuned):
        """Sets the imaging detuning (Hz): beat ref DDS + feed-forward DAC
        (set_beat_offset). The detuning -> beat offset conversion is
        BeatLockImaging's (imaging_detuning_to_beat_ref). Does not wait: for
        the time the change takes to arrive use settle_time_to (before the
        call) or step_detuning (sets and waits)."""
        self.pre_set_detuning()
        f_ref = self.imaging_detuning_to_beat_ref(frequency_detuned=frequency_detuned)
        f_offset = f_ref * self._N_beatref_mult
        self.set_beat_offset(f_offset, self.feed_forward_v(f_offset))

    @kernel(flags={"fast-math"})
    def step_detuning(self, frequency_detuned, margin=0.) -> TFloat:
        """Steps the imaging detuning to frequency_detuned (Hz) and waits for it:
        beat ref DDS + feed-forward together (set_imaging_detuning), then the
        timeline moves to the start of this call + the calibrated settle time
        of this step (kexp.calibrations.beatlock.beatlock_settle_time) + margin
        (s). The next event is then on the new detuning. Returns the time
        waited from the start of the call (s).

        The settle time is measured from the start of the set-point change to
        the image (runs 96794, 96797), so the wait counts from the start of this
        call, not its end. margin: the fit runs up to ~30 us short of the
        measured arrival at 0.5-1 GHz steps (96797); pass e.g. 50.e-6 to cover it.

            t = self.imaging.step_detuning(self.p.frequency_detuned_hf_f1m1)
            self.abs_image()     # on the new detuning
        """
        t_start = now_mu()
        self.pre_set_detuning()
        f_offset = self.imaging_detuning_to_beat_ref(frequency_detuned=frequency_detuned) \
            * self._N_beatref_mult
        t_wait = self.settle_time_offset(f_offset) + margin
        self.set_beat_offset(f_offset, self.feed_forward_v(f_offset))
        t_end = t_start + self._core.seconds_to_mu(t_wait)
        if t_end < now_mu():
            t_end = now_mu()
        at_mu(t_end)
        return self._core.mu_to_seconds(t_end - t_start)

    @kernel(flags={"fast-math"})
    def set_beat_offset(self, f_offset, v_feed_forward):
        """Beat lock set point by its beat offset f_offset (Hz, = N * the beat
        ref frequency) and the feed-forward DAC to v_feed_forward (V).

        The DAC write and the DDS set start at the same timestamp (different
        RTIO channels); LDAC goes when both are done, so the feed-forward steps
        with the DDS update (the AD53xx applies an LDAC inside its <= 1.5 us
        busy period at its end). The timeline ends at the later of the two plus
        the LDAC pulse -- normally the DDS set's end, as before the
        feed-forward existed. Raises below the lock's minimum offset, for a
        reference outside (0, 400 MHz], or for a feed-forward outside
        [BEATLOCK_FF_V_MIN, BEATLOCK_FF_V_MAX].
        """
        f_ref = f_offset / self._N_beatref_mult
        if f_offset < self._frequency_minimum_beat:
            raise ValueError("The beat lock is unhappy at a lock point below the minimum offset.")
        if f_ref <= 0. or f_ref > 400.e6:
            raise ValueError("The beat lock reference must be in (0, 400 MHz].")
        if v_feed_forward < BEATLOCK_FF_V_MIN or v_feed_forward > BEATLOCK_FF_V_MAX:
            raise ValueError("Beat lock feed-forward outside [BEATLOCK_FF_V_MIN, BEATLOCK_FF_V_MAX].")
        t0 = now_mu()
        self.dac_ff.set(v=v_feed_forward, load_dac=False)
        t_dac = now_mu()
        at_mu(t0)
        self.dds_beatref.set_dds(frequency=f_ref)
        self.dds_beatref.on()
        if t_dac > now_mu():
            at_mu(t_dac)
        self.dac_ff.load()
        self._f_offset_now = f_offset
