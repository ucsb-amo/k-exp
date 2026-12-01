from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import T_HOLD_FIXED, T_COMMON_AFTER
from kexp.util.artiq.async_print import aprint
import numpy as np

# In-situ trap-loss spectroscopy of the HF imaging lines, |1,-1> / |1,0> / |2,-2>, at the 182 A PID point (2026-11-25).
# User: "How do you know where the lines are? ... in situ trap loss spectroscopy (always rotating back to 1,-1 for like to
# like comparison with on resonance imaging at our pinned resonance) for all three states ... Watch out for line shape
# distortion ... only scanning near expected resonance locations." and "Make sure atoms only spend long enough in each
# state to avoid loss due to whatever is killing them during hold".
# Design: C:\lab\skynet_log\outputs\2026-11-23_22-02_apd_total_n\insitu_loss_spectroscopy_design.md (gated: GATE_INSITU_DESIGN.md)
# Plan + pre-registered rules: ...\insitu_loss_plan.md. Reader: analysis/imaging_lines/read_insitu.py.
# --- BEGIN RUN-SPECIFIC CELLS (the generator for L0 / the bench replaces only this block) -------------------------------
RUN_NAME = "L1"
L0_RUN_ID = None                  # the L0 run whose pre-registered dose rule set AMP_MAIN; prepare() refuses while None
AMP_MAIN = [0.05, 0.05, 0.05]     # imaging set point (V) of D_main per state [|1,-1>, |1,0>, |2,-2>]: FROM L0, set on purpose
GRID = [-34., -30.] + [-26. + 2. * k for k in range(16)] + [7., 10.]   # MHz from the free-space centre c_FS(state)
CORE = [-22. + 2. * k for k in range(8)]
TOF_GRID = [-8., -5., -3., -1.5, 0., 1.5, 3., 5., 8.]
# cell: (kind, state, light offset MHz, set point V, pulses, read offset MHz, shots)
#   kind 0 in-situ loss | 1 dark twin (same timeline, no light) | 2 TOF arm (no in-situ light; read at c_FS(state)+offset,
#   the state imaged directly) | 3 no-atom, light-on control (resonant blast first; then the highest dose, most resonant)
CELLS = []
for _s in (0, 1, 2):
    for _d in GRID:
        CELLS.append((0, _s, _d, AMP_MAIN[_s], 1, 0., 2))          # D_main
    for _d in CORE:
        CELLS.append((0, _s, _d, AMP_MAIN[_s], 2, 0., 2))          # D_hi = 2 x D_main (pulse count)
    CELLS.append((1, _s, -14., AMP_MAIN[_s], 0, 0., 8))            # dark twin
    for _r in TOF_GRID:
        CELLS.append((2, _s, 0., 0., 0, _r, 2))                    # TOF arm
CELLS.append((3, 0, -14., 0.20, 2, 0., 6))                         # C1 control
WARMUPS = 5
DECLARE_CALIBRATIONS = True       # TOF |1,-1> and |2,-2> centres to the ledger, write_back=False (kcal apply after a gate)
# --- END RUN-SPECIFIC CELLS -------------------------------------------------------------------------------------------
F_C1M1 = -568.0e6                 # pinned |1,-1> imaging setpoint = frequency_detuned_hf_f1m1 (checked in prepare)
SPLIT_10 = 110.234e6              # kamo D2 line splittings at 520.34 G (cohfield_kamo2.py)
SPLIT_2M2 = -136.512e6
F_RAMAN_10 = 119.4636494e6        # = frequency_raman_transition (#96757+#96758)
F_RAMAN_2M2 = 147.27692e6         # = frequency_raman_transition_1m1_2m2 (#97036)
# T_PI_10 = 9.236e-6                # = t_raman_pi_pulse (#96967+#96968), rate pi time
T_PI_10 = 8.862e-6                # = t_raman_pi_pulse (#97108+#97109, 2026-11-25 write-back); pin updated on purpose 15:06 by far red
T_PI_2M2 = 8.229e-6               # = t_raman_pi_pulse_1m1_2m2 (#97047)
FRACTION = 0.25                   # = fraction_power_raman, both pi times are at 0.25
T_PULSE = 2.e-6                   # in-situ imaging pulse length (fixed; dose by power and count)
T_WINDOW = 5.e-6                  # light window; pulse 2 starts at +3 us
T_GAP = 1.e-6                     # between the pi pulses and the window
MARGIN = 100.e-6                  # margin of every imaging detuning step (settle 18 us + 213 us/GHz is added by step_detuning)
T_BLAST = 1.e-3                   # kind 3: resonant blast at f1m1 (tweezer on), as the f2m2 fast reference
AMP_BLAST = 0.20
T_ATOMS_GONE = 8.e-3
T_LIGHT_WAIT = 30.e-3             # last in-situ light -> release: the atoms frame comes >= 31.5 ms after the light, >= 8 Andor
                                  # keep-clean cycles (3.9 ms, camera_id); gate C1(a), amendment 2 (no clearing frame: the scanner
                                  # forces N_pwa_per_shot = 1 for absorption, bench 97123)
T_KIND2_PRE = 25.e-3              # kind 2: kept so the TOF-arm timeline is unchanged (it has no in-situ light)
T_LIGHT_TO_IMAGE_MIN = 25.e-3     # prepare() refuses less (>= 6 keep-clean cycles)
T_TOF = 1.5e-3
T_HOLD = 0.300
N_TR = 32                         # transducer block: 32 samples 1.5 ms apart over the last 60 ms of the hold
T_TR_STEP = 1.5e-3
T_TR_WIN = 60.e-3
TAU_OCC_MAX = [0., 35.e-6, 100.e-6]   # time-in-state budget (97023 / 97061)


class insitu_line_loss_L1(EnvExperiment, Base):
    """In-situ trap-loss spectroscopy of the three HF imaging lines at 182 A, read identically on |1,-1> (2026-11-25).

    Per shot (APD stage OUT: the Andor; normal Andor settings, em_gain_abs 300 from camera_id, the default; this file never
    sets self._extreme_emccd_gain):
      1. transducer [0] (coil off, offset); f1m1 imaging detuning; HF tweezer BEC (prepare_hf_tweezers, 182 A PID);
         300 ms hold (2 ms, painting ramp-off, rest) with transducer block [1..32] in its last 60 ms;
      2. blast block: set point 0.20 V, step to f1m1; kind 3 pulses 1 ms (removes the atoms), every other kind waits 1 ms;
         8 ms;
      3. kinds 0/1/3: prep_raman at the state's line (fraction 0.25; warm-up with the shutter closed, line trigger);
         transducer [33]; 0.5 ms; set point and detuning of the cell's light WHILE ALL ATOMS ARE IN |1,-1>; the slot:
         pi (|1,0>: 8.862 us (#97108+#97109) at 119.4636494 MHz; |2,-2>: 8.229 us at 147.27692 MHz; + t_raman_pulse_offset), 1 us,
         5 us window (1 or 2 pulses of 2 us), 1 us, pi back at once (|1,-1> cells: equal delays); Raman shutter off;
         read set point + step to f1m1; 50 us; 30 ms in the trap (no light: >= 8 Andor keep-clean cycles before the atoms frame, gate C1(a));
         tweezer off; 1.5 ms TOF; abs_image (atoms, light-only, dark).
         kind 2 (TOF arm): read detuning c_FS(state) + offset; 25 ms; prep_raman; [33]; 0.5 ms; pi to the
         state (none for |1,-1>); 20 us; tweezer off; TOF; abs_image at that detuning.
    Time in state (occupancy-weighted): |1,0> 8.86 + 2 + 5 = ~16 us, |2,-2> ~15 us (budget 35 / 100 us; prepare checks).
    Frames per shot: 3 (atoms, light-only, dark); the scanner forces one PWA per shot for absorption (bench 97123).
    Record per shot: data.cell_applied = [cell, kind, state, light detuning MHz, set point V, pulses, read detuning MHz,
    measured slot us, tau_occ us]; data.i_outer_transducer_v[34] raw volts ([0] offset, [1..32] hold block, [33] at the
    operation's 60 Hz phase; nominal 40 A/V).
    End state: tweezer, imaging off and the Raman shutter closed in the kernel; coils reset by cleanup_scan_kernel (normal
    end, RTIOUnderflow); any other exception: run()'s handler resets the coils, then Raman RF off, tweezer, imaging, shutter
    off, and re-raises. Currents: the standard 182 A PID point only. Nothing hard to reverse is touched.
    """

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      expt_params=ExptParams(),
                      warmup_shots=WARMUPS,
                      mot_preload=True)
        p = self.p
        # --- pins: every number this file is built on must equal the params it came from ---
        pins = [("frequency_detuned_hf_f1m1", F_C1M1, 1.), ("frequency_raman_transition", F_RAMAN_10, 1.),
                ("frequency_raman_transition_1m1_2m2", F_RAMAN_2M2, 1.), ("t_raman_pi_pulse", T_PI_10, 1.e-10),
                ("t_raman_pi_pulse_1m1_2m2", T_PI_2M2, 1.e-10), ("fraction_power_raman", FRACTION, 1.e-9)]
        for key, val, tol in pins:
            if abs(getattr(p, key) - val) > tol:
                raise ValueError(f"{key} = {getattr(p, key)} differs from the in-file {val}: update the file on purpose")
        if RUN_NAME == "L1" and L0_RUN_ID is None:
            import os
            if os.environ.get("INSITU_ALLOW_PLACEHOLDER_DOSE") != "1":
                raise ValueError("L1: AMP_MAIN must come from L0's dose rule; set L0_RUN_ID and AMP_MAIN on purpose "
                                 "(INSITU_ALLOW_PLACEHOLDER_DOSE=1 only for a compile check)")
            print("!! INSITU_ALLOW_PLACEHOLDER_DOSE=1: placeholder doses, this run is a COMPILE CHECK only")
            p.dose_placeholder = 1.
        else:
            p.dose_placeholder = 0.
        c_fs = [F_C1M1, F_C1M1 + SPLIT_10, F_C1M1 + SPLIT_2M2]
        p.t_raman_pulse_offset_used = p.t_raman_pulse_offset
        t_pi = [T_PI_10 + p.t_raman_pulse_offset, T_PI_10 + p.t_raman_pulse_offset, T_PI_2M2 + p.t_raman_pulse_offset]
        self.t_pi_state = t_pi
        self.f_raman_state = [F_RAMAN_10, F_RAMAN_10, F_RAMAN_2M2]
        self.c_fs_state = c_fs
        N = self.imaging._N_beatref_mult
        self.kind_cells, self.state_cells, self.det_cells, self.amp_cells = [], [], [], []
        self.npul_cells, self.read_cells, self.tau_cells = [], [], []
        for c in CELLS:
            kind, s, off, amp, npul, roff, shots = c
            if kind not in (0, 1, 2, 3) or s not in (0, 1, 2) or npul not in (0, 1, 2) or shots < 1:
                raise ValueError(f"bad cell {c}")
            if kind in (0, 3) and not (0.025 <= amp <= 0.20):
                raise ValueError(f"cell {c}: set point outside 0.025-0.20 V")
            if kind == 3 and (s != 0 or npul != 2):
                raise ValueError("kind 3 is |1,-1>, two pulses")
            det = c_fs[s] + off * 1.e6
            rdet = (c_fs[s] + roff * 1.e6) if kind == 2 else F_C1M1
            for d in (det, rdet):
                f_off = self.imaging.imaging_detuning_to_beat_ref(d) * N
                if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                    raise ValueError(f"detuning {d/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
            tau = 0. if s == 0 else ((t_pi[s] + 2 * T_GAP + T_WINDOW) if kind in (0, 1) else (t_pi[s] / 2. + 20.e-6))
            if s > 0 and tau > TAU_OCC_MAX[s]:
                raise ValueError(f"cell {c}: time in state {tau*1e6:.1f} us > budget {TAU_OCC_MAX[s]*1e6:.0f} us")
            self.kind_cells.append(int(kind)); self.state_cells.append(int(s)); self.det_cells.append(float(det))
            self.amp_cells.append(float(amp)); self.npul_cells.append(int(npul)); self.read_cells.append(float(rdet))
            self.tau_cells.append(float(tau))
        if T_HOLD - T_HOLD_FIXED - p.t_tweezer_paint_rampdown1 - T_TR_WIN < 10.e-3:
            raise ValueError("hold too short for the transducer block")
        if (N_TR - 1) * T_TR_STEP > T_TR_WIN - 10.e-3:
            raise ValueError("transducer block does not leave 10 ms of slack in its window")
        if T_LIGHT_WAIT + T_TOF < T_LIGHT_TO_IMAGE_MIN:
            raise ValueError("in-situ light closer to the atoms frame than the keep-clean margin (gate C1(a))")
        p.t_tof = T_TOF
        self.window_mu = self.core.seconds_to_mu(T_WINDOW)
        self.pulse2_mu = self.core.seconds_to_mu(T_WINDOW - T_PULSE)
        self.tr_step_mu = self.core.seconds_to_mu(T_TR_STEP)
        self.tr_win_mu = self.core.seconds_to_mu(T_TR_WIN)
        vals = np.concatenate([np.full(int(c[6]), float(i)) for i, c in enumerate(CELLS)])
        p.cell_idx = 0.
        self.xvar('cell_idx', vals)
        p.N_repeats = 1
        self.data.cell_applied = self.data.add_data_container(9)
        self.data.i_outer_transducer_v = self.data.add_data_container(N_TR + 2)
        if DECLARE_CALIBRATIONS:
            self.calibrates('frequency_detuned_hf_f1m1', analysis='imaging_line_tof', write_back=False,
                            opts={'state': '1m1'})
            self.calibrates('frequency_detuned_hf_f2m2', analysis='imaging_line_tof', write_back=False,
                            opts={'state': '2m2'})
        print(f"[{RUN_NAME}] {len(CELLS)} cells, {vals.size} shots + {WARMUPS} warm-ups")
        self.finish_prepare(shuffle=True)

    @kernel
    def hold_with_transducer(self):
        delay(T_HOLD_FIXED)
        self.ramp_down_painting()
        delay(T_HOLD - T_HOLD_FIXED - self.p.t_tweezer_paint_rampdown1 - T_TR_WIN)
        t0 = now_mu()
        for k in range(N_TR):
            at_mu(t0 + k * self.tr_step_mu)
            self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), k + 1)
        at_mu(t0 + self.tr_win_mu)
        delay(T_COMMON_AFTER)

    @kernel
    def scan_kernel(self):
        cell = int(self.p.cell_idx + 0.5)
        kind = self.kind_cells[cell]
        state = self.state_cells[cell]
        det = self.det_cells[cell]
        amp = self.amp_cells[cell]
        npul = self.npul_cells[cell]
        rdet = self.read_cells[cell]
        t_pi = self.t_pi_state[state]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(kind), 1)
        self.data.cell_applied.put_data(float(state), 2)
        self.data.cell_applied.put_data(det * 1.e-6, 3)
        self.data.cell_applied.put_data(amp, 4)
        self.data.cell_applied.put_data(float(npul), 5)
        self.data.cell_applied.put_data(rdet * 1.e-6, 6)
        self.data.cell_applied.put_data(self.tau_cells[cell] * 1.e6, 8)

        # transducer offset, coil off since the previous cleanup (2026-11-04 pattern)
        self.core.break_realtime()
        self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), 0)
        delay(10.e-3)
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.prepare_hf_tweezers()
        self.hold_with_transducer()

        # blast block: identical timeline in every kind; only kind 3 has light (no atoms left for the C1 control)
        self.imaging.set_power(AMP_BLAST)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_f1m1, MARGIN)
        if kind == 3:
            self.imaging.pulse(T_BLAST)
        else:
            delay(T_BLAST)
        delay(T_ATOMS_GONE)

        if kind == 2:
            # TOF arm: no in-situ light; the state is imaged directly ~20 us after its pi pulse
            self.imaging.set_power(self.camera_params.amp_imaging)
            self.imaging.step_detuning(rdet, MARGIN)
            delay(50.e-6)
            delay(T_KIND2_PRE)
            self.prep_raman(frequency_transition=self.f_raman_state[state], fraction_power=FRACTION)
            self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), N_TR + 1)
            delay(0.5e-3)
            t_s0 = now_mu()
            if state > 0:
                self.raman.pulse(t_pi)
            delay(20.e-6)
            t_s1 = now_mu()
            self.ttl.raman_shutter.off()
        else:
            self.prep_raman(frequency_transition=self.f_raman_state[state], fraction_power=FRACTION)
            self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), N_TR + 1)
            delay(0.5e-3)
            # the light's power and detuning are set while every atom is still in |1,-1>
            self.imaging.set_power(amp)
            self.imaging.step_detuning(det, MARGIN)
            t_s0 = now_mu()
            if state > 0:
                self.raman.pulse(t_pi)
            else:
                delay(t_pi)
            delay(T_GAP)
            t1 = now_mu()
            if npul >= 1:
                self.imaging.pulse(T_PULSE)
            if npul >= 2:
                at_mu(t1 + self.pulse2_mu)
                self.imaging.pulse(T_PULSE)
            at_mu(t1 + self.window_mu)
            delay(T_GAP)
            if state > 0:
                self.raman.pulse(t_pi)                       # back to |1,-1> at once
            else:
                delay(t_pi)
            t_s1 = now_mu()
            self.ttl.raman_shutter.off()
            self.imaging.set_power(self.camera_params.amp_imaging)
            self.imaging.step_detuning(rdet, MARGIN)
            delay(50.e-6)
            self.imaging.off()
            delay(T_LIGHT_WAIT)

        self.tweezer.off()
        delay(T_TOF)
        self.abs_image()
        self.data.cell_applied.put_data(self.core.mu_to_seconds(t_s1 - t_s0) * 1.e6, 7)

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.reset_coils()
            self.raman.off()                      # the Raman RF switch (neither cleanup path closes it); after the coils
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
