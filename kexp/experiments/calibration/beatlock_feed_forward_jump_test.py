from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base
import numpy as np

class beatlock_feed_forward_jump_test(EnvExperiment, Base):
    """Checks the beat lock feed-forward map: the servo output reading (Sampler
    ch 5) after a set-point jump, with the feed-forward held at 0 and with it
    from the map (imaging.feed_forward_v, kexp.calibrations.beatlock).

    No atoms, no camera. Each shot runs, inside the kernel, for each mode
    (0: feed-forward 0 at both ends; 1: the map's value at each end), each
    direction (a -> b, b -> a) and each t in t_after_jump:

        set the start offset (+ its feed-forward), wait t_beatlock_jump_settle,
        read the servo (v_before); set the end offset (+ its feed-forward)
        with Image.set_beatlock_offset; one servo read t later (v_after).

    t is counted from the end of set_beatlock_offset (the LDAC pulse, right
    after the reference DDS update). Both modes end at the same reading (run
    96784: the feed-forward does not move the locked ch 5 reading); the test
    compares how fast the reading gets there. The Sampler does not see the
    beat note: the reading at its final value says the drive is there, not
    that the frequency has settled. Read with
    kexp.analysis.beatlock_feed_forward.jump_response / plot_jump_response.
    Writes no calibration.

    End state: the beat lock at the default imaging detuning with the map's
    feed-forward after every shot, at the end, and in run()'s exception
    handler (scan()'s own handler has already sent the monitor the kernel's
    channel state, which can hold the feed-forward at 0 V or a map value).
    """

    def prepare(self):
        Base.__init__(self,
                      setup_camera=False,
                      save_data=True,
                      diagnostic_images=False,
                      warmup_shots=3)

        import kexp.calibrations.beatlock as bl
        if bl.beatlock_ff_cal_run_id < 0:
            raise RuntimeError("No beat lock feed-forward map in kexp/calibrations/beatlock.py: "
                               "run beatlock_feed_forward_map.py first.")
        self.p.beatlock_ff_cal_run_id = int(bl.beatlock_ff_cal_run_id)

        # the two set points (beat offsets): 80 % of the way to each end of the
        # 0.25-3.2 GHz range, as in runs 96787 and 96791
        self.p.f_beatlock_jump_a = 0.545e9
        self.p.f_beatlock_jump_b = 2.905e9
        self.p.t_beatlock_jump_settle = 50.e-3
        t_after = np.concatenate([[2.e-6], np.geomspace(5.e-6, 50.e-3, 24)])

        self.p.i_beatlock_jump_repeat = 0
        self.xvar('i_beatlock_jump_repeat', np.arange(3))
        self.p.N_repeats = 1

        fa, fb = self.p.f_beatlock_jump_a, self.p.f_beatlock_jump_b
        modes, dirs, ts, f_from, f_to = [], [], [], [], []
        for mode in (0, 1):
            for d in (1, -1):
                for t in t_after:
                    modes.append(mode)
                    dirs.append(d)
                    ts.append(t)
                    f_from.append(fa if d > 0 else fb)
                    f_to.append(fb if d > 0 else fa)
        self._mode = np.array(modes, dtype=np.int32)
        self._dir = np.array(dirs, dtype=np.int32)
        self._t_after = np.array(ts)
        self._f_from = np.array(f_from)
        self._f_to = np.array(f_to)
        self._n_steps = int(self._t_after.size)

        n = self._n_steps
        for key, dtype in (("mode", np.int32), ("direction", np.int32), ("t_after", np.float64),
                           ("f_from", np.float64), ("f_to", np.float64),
                           ("v_ff_from", np.float64), ("v_ff_to", np.float64),
                           ("v_before", np.float64), ("v_after", np.float64)):
            setattr(self.data, f"jt_{key}", self.data.add_data_container(n, dtype))

        self.finish_prepare(shuffle=False)

    @kernel
    def return_to_idle(self):
        """Beat lock at the default imaging detuning, feed-forward from the map."""
        self.core.break_realtime()
        self.set_imaging_detuning()
        self.core.break_realtime()

    @kernel
    def jump(self, i, record):
        v0 = 0.
        v1 = 0.
        if self._mode[i] == 1:
            v0 = self.imaging.feed_forward_v(self._f_from[i])
            v1 = self.imaging.feed_forward_v(self._f_to[i])
        self.set_beatlock_offset(self._f_from[i], v0)
        delay(self.p.t_beatlock_jump_settle)
        v_before = self.sampler.img_beatlock_servo.sample()
        self.core.break_realtime()
        delay(1.e-3)
        self.set_beatlock_offset(self._f_to[i], v1)
        delay(self._t_after[i])
        v_after = self.sampler.img_beatlock_servo.sample()
        self.core.break_realtime()
        if record:
            self.data.jt_mode.put_data(self._mode[i], i)
            self.data.jt_direction.put_data(self._dir[i], i)
            self.data.jt_t_after.put_data(self._t_after[i], i)
            self.data.jt_f_from.put_data(self._f_from[i], i)
            self.data.jt_f_to.put_data(self._f_to[i], i)
            self.data.jt_v_ff_from.put_data(v0, i)
            self.data.jt_v_ff_to.put_data(v1, i)
            self.data.jt_v_before.put_data(v_before, i)
            self.data.jt_v_after.put_data(v_after, i)

    @kernel
    def warmup_kernel(self):
        self.jump(0, False)
        self.return_to_idle()

    @kernel
    def scan_kernel(self):
        for i in range(self._n_steps):
            self.jump(i, True)
        self.return_to_idle()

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
