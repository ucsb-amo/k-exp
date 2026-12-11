# trap_freq_fm_bec.py -- E6: FM on the UNCHANGED library BEC at the end power (library prepare_hf_tweezers, PD2 0.85 V, painting
# -4.982 V = unpainted to 0.2 %), |1,-1> at 182 A, Andor absorption f1m1, TOF 3.5 ms. Kohn: the dipole mode of a BEC is exactly
# f_trap (no anharmonic shift). Builder: Sonnet, 2026-11-25, from measurements/trap_frequency.py + W2a's records; design
# trap_freq_design.md sec. 4 (E6), 11(g). NOT YET COMPILED OR RUN.
# [PLAN] f_y(E6) = f_y(E3b) within 2 combined SE (same PD2 setpoint, same painting voltage to 3 mV; only the history differs).
# The sequence is the library's, untouched: prepare_hf_tweezers(squeeze=False, ramp_down_painting=False) (also the feedback base's
# call). Added: references (f_mod_abs <= 0, armed + triggered identically, zero amplitude), 5 warm-ups (Base's default warm-up
# kernel IS prepare_hf_tweezers), f_mod_applied / x_mod_applied, the servo-PD record (10 reads after the sequence's own 30 ms
# settle, ~7 ms, before the trigger), and the SLM mask write as W2a.
# HARDWARE TOUCHED: the library BEC sequence (MOT/CMOT/GM, magtrap, lightsheet, outer coil, tweezer AO1/AO2, PID1 up to 8.4 V, PID2 to
# 0.85 V, painting DAC down to -4.982 V: all library values, unchanged);  AWG trap-0 tone program (modulation or
# zero-amplitude reference, armed at the shot start, started by the AWG trigger TTL); Sampler reads (power record); Andor
# (cameras.andor, absorption, f1m1 at 182 A) + the diagnostic Baslers. NO laser on/off, stage, picomotor, Precilaser/ALS change.
# AN ANDOR RUN MOVES THE APD PICKOFF STAGE OUT (the next APD run moves it back, ~13 s): never run during someone's APD batch.
# END STATE: tweezer.off() every shot (AO1 + rf off, PID2 disabled, AO2 idle-on, PID1 held at 0); cleanup_scan_kernel -> reset_coils,
# lightsheet off; a caught RTIOUnderflow -> cleanup + run()'s tweezer.off(); any other exception -> cleanup_abort_kernel + run()'s
# tweezer.off(); a FORCE KILL RUNS NO CLEANUP (the tweezer may stay on at the library power, coil at 182 A). The AWG keeps its last tone until the
# next reset_tweezers; post_scan resets it. A bounded 5 s AWG close hang at run end is benign; "Card is already in use" = stop, find
# the holder, never open the card from here.
# PRE-REGISTERED RULES (design trap_freq_design.md sec. 5; the reader trap_freq_read.py implements them verbatim):
#  R0 only Andor frames with image_timestamps == 0 are excluded (counted). R1 reference N_box > 5x box noise, else INCONCLUSIVE.
#  R2 >= 2 adjacent f points each > 3 SE_diff below the pooled references. R3 Lorentzian dip: accept if depth > 5 SE, chi2r < 3,
#  >= 2 grid points each side of f0, gamma > 0.5 grid step; SE(f0) = cov SE x sqrt(max(1, chi2r)). R4 a null is reported with its
#  grid; ONE pre-planned retry (3x drive within the guards, or a 2x wider grid), no further tuning. Signal = clipped OD summed
#  in ONE fixed box per run, centred on the reference shots (never unclipped OD).

import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel, now_mu
from kexp import Base, img_types, cameras
from kexp.util.artiq.async_print import aprint

# X_MOD_MAX_UM = 0.15
X_MOD_MAX_UM = 0.15 * (1.380 / 1.620)   # 0.128 um, same tone excursion as before the new map (X_PER_F 1.620e-11 -> 1.380e-11, #101333-101338), 2026-12-01
N_AWG_STEPS_MAX = 20000
T_MOD_MAX = 0.5

# ======================= CONFIG (E6) : edit only this block =======================
F_E3B_HZ = 849.            # PLACEHOLDER (design prediction at PD2 0.85 V): replace by the accepted E3b f0, then GRID_INPUT_CONFIRMED = True
# X_MOD_UM = 0.10            # um at the atoms; guard <= 0.15 um
X_MOD_UM = 0.10 * (1.380 / 1.620)   # um at the atoms, same tone excursion as before the new map (X_PER_F 1.620e-11 -> 1.380e-11, #101333-101338), 2026-12-01
T_MOD = 0.1                # s
T_MOD_RAMP = 0.02          # s
T_TOF = 3.5e-3             # s
T_HOLD = 0.05              # s at 182 A after the PD reads, before the modulation (= E3b's hold; physicist review 11-25)
N_REFS = 4
N_REPEATS = 4
WARMUP_SHOTS = 5           # user 11-23
F_GRID_HZ = F_E3B_HZ * np.linspace(0.85, 1.15, 16)     # Hz
GRID_INPUT_CONFIRMED = False
# ======================= end CONFIG =======================


class trap_freq_fm_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      setup_camera=True,
                      save_data=True,
                      warmup_shots=WARMUP_SHOTS)
        if not GRID_INPUT_CONFIRMED:
            raise RuntimeError('GRID_INPUT_CONFIRMED is False: F_E3B_HZ is a PLACEHOLDER; set it from E3b, then set True')

        self.p.t_tof = T_TOF
        self.p.amp_imaging = 0.2
        self.p.t_mot_load = 1.
        self.p.t_tweezer_mod = T_MOD
        self.p.t_tweezer_mod_ramp = T_MOD_RAMP
        self.p.t_tweezer_hold = T_HOLD
        self.p.x_tweezer_pos_mod = X_MOD_UM * 1.e-6
        self.p.f_mod_abs = -1.
        self.N_handoff_reads = 10
        self.p.t_handoff_read_margin = 2.e-3

        self.data.pd1_handoff = self.data.add_data_container(1)
        self.data.pd2_handoff = self.data.add_data_container(1)
        self.data.pd1_handoff_std = self.data.add_data_container(1)
        self.data.pd2_handoff_std = self.data.add_data_container(1)
        self.data.f_mod_applied = self.data.add_data_container(1)
        self.data.x_mod_applied = self.data.add_data_container(1)
        self._ho = np.zeros(4)

        self.p.N_repeats = N_REPEATS
        self.xvar('f_mod_abs', np.concatenate([-np.arange(1., N_REFS + 1.), np.asarray(F_GRID_HZ, dtype=float)]))

        fa = np.asarray(F_GRID_HZ, dtype=float)
        dt = float(self.p.t_tweezer_movement_dt)
        if not (0. < X_MOD_UM <= X_MOD_MAX_UM):
            raise ValueError(f'X_MOD_UM {X_MOD_UM} outside (0, {X_MOD_MAX_UM}] um')
        if not (0.02 <= T_MOD <= T_MOD_MAX) or not (0. <= T_MOD_RAMP < T_MOD):
            raise ValueError('T_MOD / T_MOD_RAMP outside the guards')
        if np.any(fa <= 0.) or fa.max() * dt > 0.25 or T_MOD / dt > N_AWG_STEPS_MAX:
            raise ValueError('F_GRID_HZ / dt / step-count guard')
        if abs(float(self.p.i_hf_raman) - 182.) > 1e-9:
            raise ValueError('this series runs at 182 A (i_hf_raman must be 182)')
        print(f'[E6] FM x_mod {X_MOD_UM} um, {T_MOD} s; f_mod {fa.min():.0f}-{fa.max():.0f} Hz ({len(fa)} points), {N_REFS} refs, '
              f'{N_REPEATS} repeats = {(len(fa)+N_REFS)*N_REPEATS} shots (+ {WARMUP_SHOTS} warm-ups); library BEC sequence unchanged')
        self.finish_prepare(shuffle=True)

    @portable
    def _std(self, sum_sq, mean, n) -> TFloat:
        if n < 2:
            return 0.
        var = (sum_sq - n * mean * mean) / (n - 1)
        if var < 0.:
            var = 0.
        return var ** 0.5

    @kernel
    def read_handoff_pds(self):
        """10 reads of both servo PDs at the held power -> self._ho = (pd1, std, pd2, std); ends with break_realtime + 2 ms."""
        n = self.N_handoff_reads
        s1 = 0.
        q1 = 0.
        s2 = 0.
        q2 = 0.
        for i in range(n):
            self.core.break_realtime()
            v1, v2 = self.tweezer.read_pds()
            s1 += v1
            q1 += v1 * v1
            s2 += v2
            q2 += v2 * v2
        self.core.break_realtime()
        delay(self.p.t_handoff_read_margin)
        m1 = s1 / n
        m2 = s2 / n
        self._ho[0] = m1
        self._ho[1] = self._std(q1, m1, n)
        self._ho[2] = m2
        self._ho[3] = self._std(q2, m2, n)

    @kernel
    def scan_kernel(self):
        f_m = self.p.f_mod_abs
        x_m = self.p.x_tweezer_pos_mod
        if f_m <= 0.:
            # in-run reference: armed + triggered identically, zero amplitude
            f_m = 400.
            x_m = 0.
            self.data.f_mod_applied.put_data(0.)
            self.data.x_mod_applied.put_data(0.)
        else:
            self.data.f_mod_applied.put_data(f_m)
            self.data.x_mod_applied.put_data(self.p.x_tweezer_pos_mod * 1.e6)

        self.tweezer.sine_move(tweezer_idx=0,
                               t_mod=self.p.t_tweezer_mod,
                               x_mod=x_m,
                               f_mod=f_m,
                               t_xmod_ramp=self.p.t_tweezer_mod_ramp,
                               trigger=False)
        delay(100.e-3)

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.imaging.set_power(self.p.amp_imaging)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask)

        self.prepare_hf_tweezers(squeeze=False, ramp_down_painting=False)    # the library BEC, unchanged

        self.read_handoff_pds()
        self.data.pd1_handoff.put_data(self._ho[0])
        self.data.pd1_handoff_std.put_data(self._ho[1])
        self.data.pd2_handoff.put_data(self._ho[2])
        self.data.pd2_handoff_std.put_data(self._ho[3])

        # hold at 182 A before the modulation, as E3b (the library ends 30 ms after the coil PID start; without this the
        # drive would start ~9 ms after the 193 -> 182 A ramp and the reads, with ~2 ms RTIO slack)
        delay(self.p.t_tweezer_hold)
        self.tweezer.trigger()
        delay(self.p.t_tweezer_mod)

        self.tweezer.off()

        delay(self.p.t_tof)

        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.tweezer.off()
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath, restart_monitor=False)
