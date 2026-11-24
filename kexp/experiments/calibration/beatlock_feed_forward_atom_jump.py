import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel, now_mu, at_mu
from kexp import Base, img_types, cameras
from kexp.util.artiq.async_print import aprint


class beatlock_feed_forward_atom_jump(EnvExperiment, Base):
    """Imaging beat lock jump, seen by the atoms: the HF tweezer BEC
    (hf_tweezer_bec.py's sequence) imaged at the HF resonance
    (frequency_detuned_hf_f1m1) after the beat lock was parked far off
    resonance and jumped onto it t_beatlock_jump before the image.

    df_beatlock_step (xvar, Hz): the park is frequency_detuned_beatlock_target
    - df_beatlock_step (red of the target); 0 = no park (on the target from
    the start of the shot: the reference OD).
    beatlock_jump_mode (xvar):
      0: park + jump with the feed-forward held at 0 V at both ends
         (set_beatlock_offset(f, 0.)) -- the lock as it was before 2026-11-23;
      1: park + jump with set_imaging_detuning (DDS + feed-forward from the map,
         kexp.calibrations.beatlock, with its BEATLOCK_FF_POLARITY).
    t_beatlock_jump (xvar): from the start of the jump call to the abs_image
    call (the imaging pulse starts there; the beat ref DDS update and the
    LDAC land within a few us of the call's start).

    The target must be a line the atoms absorb on: frequency_detuned_hf_f1m1.
    Far from the line the atoms do not absorb, so the OD says how far the
    imaging light was from resonance when the image was taken.

    History (2026-11-23): run 96792 parked f1m1 + 1.15 GHz (blue side), modes
    0/1/2 (2 = no park); run 96794 parked frequency_detuned_hf_midpoint - 1 GHz
    (= f1m1 - 951.5 MHz), modes 0/1/2. Then (user: time a 2 GHz, a 500 MHz and
    a 100 MHz step) the step became an xvar; 2 GHz cannot land on f1m1 (beat
    offset 1.70 GHz; the lock spans 0.25-3.2 GHz with the 400 MHz reference),
    so the largest step is 1.45 GHz from the red side.

    End state: as hf_tweezer_bec.py (abs_image turns the tweezer off; per-shot
    cleanup_scan_kernel resets the coils; on an RTIOUnderflow likewise). On any
    other exception run()'s handler resets the coils and turns the tweezer
    off before re-raising.
    """

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=3,
                      mot_preload=True)

        self.p.frequency_detuned_beatlock_target = self.p.frequency_detuned_hf_f1m1
        self.p.df_beatlock_step = 0.
        self.p.beatlock_jump_mode = 0
        self.p.t_beatlock_jump = 1.e-3
        steps = np.array([0., 100.e6, 500.e6, 1450.e6])
        self.xvar('df_beatlock_step', steps)
        self.xvar('beatlock_jump_mode', np.array([0, 1]))
        t_jumps = np.array([5., 10., 20., 30., 50., 75., 100., 150., 200., 300.,
                            400., 550., 750., 1000.]) * 1.e-6
        self.xvar('t_beatlock_jump', t_jumps)
        self.p.N_repeats = 3

        # every park and the target must be valid beat lock set points (checked
        # here, on the host, with the AO frequencies this run starts with)
        N = self.imaging._N_beatref_mult
        target = self.p.frequency_detuned_beatlock_target
        for det in [target] + [target - s for s in steps if s > 0.]:
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det / 1e6:.1f} MHz gives a beat offset of "
                                 f"{f_off / 1e9:.3f} GHz (outside the lock's minimum / the "
                                 f"400 MHz reference)")
            print(f"[atom jump] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")

        # the jump must fall inside the tweezer hold + TOF (after the evaporation)
        if np.max(t_jumps) > self.p.t_tweezer_hold + self.p.t_tof - 1.e-3:
            raise ValueError("t_beatlock_jump must stay below t_tweezer_hold + t_tof - 1 ms")

        # the jump time actually used (a jump due before tweezer.off() ends goes
        # right after it)
        self.data.bl_t_jump_actual = self.data.add_data_container(1, np.float64)

        self.finish_prepare(shuffle=True)

    @kernel
    def set_detuning_mode(self, frequency_detuned, mode):
        if mode == 0:
            f_ref = self.imaging.imaging_detuning_to_beat_ref(frequency_detuned)
            self.set_beatlock_offset(f_ref * self.imaging._N_beatref_mult, 0.)
        else:
            self.set_imaging_detuning(frequency_detuned=frequency_detuned)

    @kernel
    def scan_kernel(self):
        mode = self.p.beatlock_jump_mode
        f_res = self.p.frequency_detuned_beatlock_target
        self.set_detuning_mode(f_res - self.p.df_beatlock_step, mode)

        self.prepare_hf_tweezers(do_tweezer_evap_2=True)

        t_off = now_mu() + self.core.seconds_to_mu(self.p.t_tweezer_hold)
        t_img = t_off + self.core.seconds_to_mu(self.p.t_tof)
        t_jump = t_img - self.core.seconds_to_mu(self.p.t_beatlock_jump)

        # emit in timestamp order: the jump and tweezer.off() share the Zotino
        if t_jump < t_off:
            at_mu(t_jump)
            self.set_detuning_mode(f_res, mode)
            if now_mu() > t_off:
                aprint("[atom jump] the jump call ran past the tweezer-off time")
            at_mu(t_off)
            self.tweezer.off()
        else:
            at_mu(t_off)
            self.tweezer.off()
            if t_jump < now_mu():
                t_jump = now_mu()
            at_mu(t_jump)
            self.set_detuning_mode(f_res, mode)
        self.data.bl_t_jump_actual.put_data(self.core.mu_to_seconds(t_img - t_jump))
        if now_mu() > t_img:
            t_img = now_mu()
        at_mu(t_img)
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.reset_coils()
            self.tweezer.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
