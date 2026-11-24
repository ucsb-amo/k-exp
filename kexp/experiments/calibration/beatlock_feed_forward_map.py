from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base
from kexp.util.artiq.async_print import aprint
import numpy as np

class beatlock_feed_forward_map(EnvExperiment, Base):
    """Maps the imaging beat lock servo output against its set point and the
    feed-forward voltage, for kexp.calibrations.beatlock.

    No atoms, no camera. The servo output is read on the Sampler
    (sampler.img_beatlock_servo, ch 5); the feed-forward is the DAC
    dac.img_beatlock_feed_forward (Zotino ch 13). Set points are beat offsets
    f_offset = N * f(beatlock_ref) (Image.set_beatlock_offset).

    Each shot is one full sweep, inside the kernel (the per-shot
    reset_devices puts the lock back to the default detuning, so a sweep split
    over shots would make every step a jump from there):

        offsets f_beatlock_ff_cal_lo -> hi in N_beatlock_ff_cal_setpoints
        steps, then hi -> lo (up then down, to see hysteresis); at each offset
        the feed-forward 0, +v_beatlock_ff_cal_probe, -v_beatlock_ff_cal_probe.

    Each step: set offset + feed-forward, wait t_beatlock_ff_cal_settle, read
    the servo N_beatlock_ff_cal_samples times (mean, std, min, max, the mean of
    the first and of the last quarter of the reads). The scan repeats the
    sweep (xvar i_beatlock_ff_sweep), in order, not shuffled.

    analyze() fits the servo output at no feed-forward by a line in the
    offset -- that is the feed-forward map -- and reports what the +/- probe
    steps do to the reading (kexp.analysis.beatlock_feed_forward); when no flag
    is raised and write_back_beatlock_ff is True it writes the map into
    kexp/calibrations/beatlock.py. WAXX_CAL_NO_WRITE_BACK=1 vetoes the write.

    End state. Normal finish and every shot's end: beat lock at the default
    imaging detuning with the feed-forward the map gives there
    (set_imaging_detuning(), which writes both). Any exception out of the scan:
    run()'s handler does the same, then re-raises (scan()'s own handler has
    already sent the monitor the kernel's channel state, which can hold the
    feed-forward at a sweep value, within the +/- 9.99 V limits). No coils,
    shutters or high-power beams are used beyond what every shot's
    reset_devices does (2D MOT on, as between shots).

    The feed-forward input takes +/- 10 V (user, 2026-11-23);
    kexp.calibrations.beatlock limits every write to [BEATLOCK_FF_V_MIN,
    BEATLOCK_FF_V_MAX] (+/- 9.99 V). Its MHz per volt was not known when this
    was written: the probe is +/- 0.25 V, and g (servo V per feed-forward V)
    is what the fit measures.
    """

    def prepare(self):
        Base.__init__(self,
                      setup_camera=False,
                      save_data=True,
                      diagnostic_images=False,
                      warmup_shots=3)

        # the map this run starts with (analysis refuses to write if the file
        # changed during the run)
        import kexp.calibrations.beatlock as bl
        from kexp.analysis.beatlock_feed_forward import WRITTEN_NAMES
        for name in WRITTEN_NAMES:
            setattr(self.p, f"{name}_at_start", float(getattr(bl, name)))

        # The full valid range (user, 2026-11-23): from the lock's minimum offset
        # (frequency_minimum_offset_beatlock, 250 MHz) to N * 400 MHz (the beat
        # ref DDS limit; 3.2 GHz at N = 8). 50 MHz steps at these values.
        # Offsets in use, with the imaging AOs at their defaults (switch 100 MHz,
        # PID AO 350 MHz, sign -1, N 8): ~0.5 GHz for +640 MHz detuning (red
        # detuned readout), ~0.83 GHz LF imaging (~+300 MHz), ~1.13 GHz at 0,
        # ~1.70 GHz HF imaging at 182 A (-573 MHz).
        self.p.f_beatlock_ff_cal_lo = self.p.frequency_minimum_offset_beatlock
        self.p.f_beatlock_ff_cal_hi = self.p.N_offset_lock_reference_multiplier * 400.e6
        self.p.N_beatlock_ff_cal_setpoints = 60
        self.p.v_beatlock_ff_cal_probe = 0.25
        self.p.t_beatlock_ff_cal_settle = 50.e-3
        self.p.N_beatlock_ff_cal_samples = 200
        # a read at or beyond this |V| marks the step railed (lock may be lost)
        self.p.v_beatlock_servo_rail = 9.5

        self.write_back_beatlock_ff = True

        self.p.i_beatlock_ff_sweep = 0
        self.xvar('i_beatlock_ff_sweep', np.arange(3))
        self.p.N_repeats = 1

        self._check_ranges(bl)

        # the steps of one sweep (kernel attributes)
        up = np.linspace(self.p.f_beatlock_ff_cal_lo, self.p.f_beatlock_ff_cal_hi,
                         self.p.N_beatlock_ff_cal_setpoints)
        offsets = np.concatenate([up, up[::-1]])
        directions = np.concatenate([np.ones(up.size), -np.ones(up.size)]).astype(np.int32)
        probes = np.array([0., self.p.v_beatlock_ff_cal_probe, -self.p.v_beatlock_ff_cal_probe])
        self._step_f = np.repeat(offsets, probes.size)
        self._step_dir = np.repeat(directions, probes.size).astype(np.int32)
        self._step_v = np.tile(probes, offsets.size)
        self._n_steps = int(self._step_f.size)
        # (mean, std, min, max, first-quarter mean, last-quarter mean) of one step
        self._meas = np.zeros(6)

        n = self._n_steps
        self.data.bl_f_offset = self.data.add_data_container(n, np.float64)
        self.data.bl_v_ff = self.data.add_data_container(n, np.float64)
        self.data.bl_direction = self.data.add_data_container(n, np.int32)
        self.data.bl_v_servo = self.data.add_data_container(n, np.float64)
        self.data.bl_v_servo_std = self.data.add_data_container(n, np.float64)
        self.data.bl_v_servo_min = self.data.add_data_container(n, np.float64)
        self.data.bl_v_servo_max = self.data.add_data_container(n, np.float64)
        self.data.bl_v_servo_first = self.data.add_data_container(n, np.float64)
        self.data.bl_v_servo_last = self.data.add_data_container(n, np.float64)

        self.finish_prepare(shuffle=False)

    def _check_ranges(self, bl):
        p = self.p
        N = p.N_offset_lock_reference_multiplier
        if p.f_beatlock_ff_cal_lo < p.frequency_minimum_offset_beatlock:
            raise ValueError(f"f_beatlock_ff_cal_lo {p.f_beatlock_ff_cal_lo / 1e6:.0f} MHz is below the "
                             f"lock's minimum offset {p.frequency_minimum_offset_beatlock / 1e6:.0f} MHz")
        if p.f_beatlock_ff_cal_hi / N > 400.e6:
            raise ValueError(f"f_beatlock_ff_cal_hi needs a {p.f_beatlock_ff_cal_hi / N / 1e6:.0f} MHz "
                             f"reference (> 400 MHz)")
        if not p.f_beatlock_ff_cal_hi > p.f_beatlock_ff_cal_lo:
            raise ValueError("f_beatlock_ff_cal_hi must be above f_beatlock_ff_cal_lo")
        if not (bl.BEATLOCK_FF_V_MIN <= -p.v_beatlock_ff_cal_probe < 0.
                < p.v_beatlock_ff_cal_probe <= bl.BEATLOCK_FF_V_MAX):
            raise ValueError("v_beatlock_ff_cal_probe must be > 0 and within the feed-forward limits")
        if p.N_beatlock_ff_cal_samples < 8:
            raise ValueError("N_beatlock_ff_cal_samples must be at least 8")
        if p.N_beatlock_ff_cal_setpoints < 2:
            raise ValueError("N_beatlock_ff_cal_setpoints must be at least 2")

    @kernel
    def measure_servo(self):
        """N_beatlock_ff_cal_samples reads of the servo output into self._meas.
        The first read is at the current timeline position (a settle delay
        before this call is kept); the rest follow as fast as the reads go.
        Ends with the timeline in the future (break_realtime)."""
        n = self.p.N_beatlock_ff_cal_samples
        nq = n // 4
        s = 0.
        q = 0.
        s_first = 0.
        s_last = 0.
        v_min = 1.e9
        v_max = -1.e9
        for i in range(n):
            # a Sampler read blocks until its timestamp: room for the next one
            self.core.break_realtime()
            v = self.sampler.img_beatlock_servo.sample()
            s += v
            q += v * v
            if v < v_min:
                v_min = v
            if v > v_max:
                v_max = v
            if i < nq:
                s_first += v
            if i >= n - nq:
                s_last += v
        self.core.break_realtime()
        mean = s / n
        var = (q - n * mean * mean) / (n - 1)
        if var < 0.:
            var = 0.
        self._meas[0] = mean
        self._meas[1] = var ** 0.5
        self._meas[2] = v_min
        self._meas[3] = v_max
        self._meas[4] = s_first / nq
        self._meas[5] = s_last / nq

    @kernel
    def return_to_idle(self):
        """Beat lock at the default imaging detuning, feed-forward from the map."""
        self.core.break_realtime()
        self.set_imaging_detuning()
        self.core.break_realtime()

    @kernel
    def sweep(self):
        for i in range(self._n_steps):
            self.set_beatlock_offset(self._step_f[i], self._step_v[i])
            delay(self.p.t_beatlock_ff_cal_settle)
            self.measure_servo()
            self.data.bl_f_offset.put_data(self._step_f[i], i)
            self.data.bl_v_ff.put_data(self._step_v[i], i)
            self.data.bl_direction.put_data(self._step_dir[i], i)
            self.data.bl_v_servo.put_data(self._meas[0], i)
            self.data.bl_v_servo_std.put_data(self._meas[1], i)
            self.data.bl_v_servo_min.put_data(self._meas[2], i)
            self.data.bl_v_servo_max.put_data(self._meas[3], i)
            self.data.bl_v_servo_first.put_data(self._meas[4], i)
            self.data.bl_v_servo_last.put_data(self._meas[5], i)
        self.return_to_idle()

    @kernel
    def warmup_kernel(self):
        # the first set point only (the default warm-up is the full hf tweezer sequence)
        self.set_beatlock_offset(self._step_f[0], 0.)
        delay(self.p.t_beatlock_ff_cal_settle)
        self.measure_servo()
        self.return_to_idle()

    @kernel
    def scan_kernel(self):
        self.sweep()

    @kernel
    def run(self):
        self.init_kernel()
        self.core.break_realtime()
        try:
            self.scan()
        except:
            self.return_to_idle()
            raise
        self.return_to_idle()

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
        if not self.run_info.save_data:
            return
        try:
            from kexp.analysis.beatlock_feed_forward import calibrate_run
            calibrate_run(self.run_info.run_id, write_back=self.write_back_beatlock_ff)
        except Exception as e:
            print(f"[beatlock ff cal] analysis failed ({e!r}); the run is saved. Redo with "
                  f"kexp.analysis.beatlock_feed_forward.calibrate_run({self.run_info.run_id}, "
                  f"write_back=True).")
