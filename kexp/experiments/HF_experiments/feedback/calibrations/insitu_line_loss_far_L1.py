from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import T_HOLD_FIXED, T_COMMON_AFTER
from kexp.util.artiq.async_print import aprint
import numpy as np

# In-situ trap-loss spectroscopy of the HF imaging lines, |1,-1> / |1,0> / |2,-2>, at 182 A, COUNTED WITH THE APD FAR READ
# (2026-11-25, plan amendment 4). The Andor path stopped by the registered plan (97125 re-read: INVALID REFERENCE). The user:
# "try the far read proxy for atom number if that's easier than the Andor ... wait for atoms to be pushed away before the
# final count pulse". Same cells, slot, doses and time-in-state budgets as insitu_line_loss_L1.py. No TOF arm (the far read is
# in situ) and no C1 control (no camera frames).
# Design: insitu_loss_spectroscopy_design.md; plan: insitu_loss_plan.md (amendment 4); reader: analysis/imaging_lines/read_far.py.
# --- BEGIN RUN-SPECIFIC CELLS (the generator for L0 / the bench replaces only this block) -------------------------------
RUN_NAME = "FAR_L1"
# L0_RUN_ID = None                  # the far-read L0 run whose dose rule set AMP_MAIN; prepare() refuses while None
# AMP_MAIN = [0.05, 0.05, 0.05]     # probe set point (V) of D_main per state [|1,-1>, |1,0>, |2,-2>]: FROM far L0, on purpose
L0_RUN_ID = 97218                 # far L0 (job 8039), read 20:41 2026-11-25; set on purpose by far red from its pre-set dose rule
AMP_MAIN = [0.10, 0.20, 0.20]     # #97218 dose rule: |1,-1> 0.10 V (central loss 0.46), |1,0> 0.20 V (0.51), |2,-2> 0.20 V (0.38); no flags
GRID = [-34., -30.] + [-26. + 2. * k for k in range(16)] + [7., 10.]   # MHz from the free-space centre c_FS(state)
CORE = [-22. + 2. * k for k in range(8)]
# cell: (kind, state, light offset MHz, set point V, pulses, shots); kind 0 in-situ loss | 1 dark twin (same timeline, no light)
CELLS = []
for _s in (0, 1, 2):
    for _d in GRID:
        CELLS.append((0, _s, _d, AMP_MAIN[_s], 1, 2))          # D_main
    for _d in CORE:
        CELLS.append((0, _s, _d, AMP_MAIN[_s], 2, 2))          # D_hi = 2 x D_main (pulse count)
    CELLS.append((1, _s, -14., AMP_MAIN[_s], 0, 8))            # dark twin
WARMUPS = 5
# --- END RUN-SPECIFIC CELLS -------------------------------------------------------------------------------------------
F_C1M1 = -568.0e6                 # pinned |1,-1> imaging setpoint = frequency_detuned_hf_f1m1 (checked in prepare)
SPLIT_10 = 110.234e6              # kamo D2 line splittings at 520.34 G (cohfield_kamo2.py)
SPLIT_2M2 = -136.512e6
F_RAMAN_10 = 119.4636494e6        # = frequency_raman_transition (#96757+#96758)
F_RAMAN_2M2 = 147.27692e6         # = frequency_raman_transition_1m1_2m2 (#97036)
T_PI_10 = 8.862e-6                # = t_raman_pi_pulse (#97108+#97109, 2026-11-25 write-back)
T_PI_2M2 = 8.229e-6               # = t_raman_pi_pulse_1m1_2m2 (#97047)
FRACTION = 0.25                   # = fraction_power_raman, both pi times are at 0.25
T_PULSE = 2.e-6                   # in-situ probe pulse length (fixed; dose by power and count)
T_WINDOW = 5.e-6                  # probe window; pulse 2 starts at +3 us
T_GAP = 1.e-6                     # between the pi pulses and the window
MARGIN = 100.e-6                  # margin of the probe detuning step (atoms in |1,-1>)
MARGIN_FAR = 200.e-6              # margin of steps to / from the far detuning (> 1.5 GHz steps get 200 us, as f2m2)
T_LIGHT_WAIT = 30.e-3             # probe -> far read: dark, in the trap; atoms pushed by the probe leave (user)
T_HOLD = 0.300
N_FAR = 40                        # the established far read: 40 x 5 us at -2019.5 MHz, 2.0 V, 20 us gaps
N_TR = 32                         # transducer block: 32 samples 1.5 ms apart over the last 60 ms of the hold
T_TR_STEP = 1.5e-3
T_TR_WIN = 60.e-3
TAU_OCC_MAX = [0., 35.e-6, 100.e-6]   # time-in-state budget (97023 / 97061)


class insitu_line_loss_far_L1(EnvExperiment, Base):
    """In-situ trap-loss spectroscopy of the three HF imaging lines at 182 A, counted with the APD far read (2026-11-25).

    Per shot (APD stage IN, SLM phase spot as every APD run): far detuning (-2019.5 MHz) + far set point 2.0 V; transducer [0];
    HF tweezer BEC; 300 ms hold with transducer block [1..32] in its last 60 ms; prep_raman at the state's line (0.25; the
    warm-up with the shutter closed; line trigger) BEFORE the reads; N_FAR far reads -> data.apd_far_before (all |1,-1>);
    30 us slack; transducer [33]; 0.5 ms; probe set point and detuning set WHILE ALL ATOMS ARE IN |1,-1>; the slot: pi
    (|1,0>: 8.862 us at 119.4636494 MHz; |2,-2>: 8.229 us at 147.27692 MHz; + t_raman_pulse_offset), 1 us, 5 us window
    (1 or 2 pulses of 2 us), 1 us, pi back at once (|1,-1> cells: equal delays); Raman shutter off; step to the far
    detuning and set point with the light off; 30 ms dark in the trap; N_FAR far reads -> data.apd_far_after; 30 us; fast
    reference: resonant blast at f1m1 (1 ms, tweezer on), N_FAR far reads with no atoms -> data.apd_far_fastref; dark read;
    tweezer off; 10 ms.
    Count: FAR-READ SIGNAL Q = (E - after)/(E - before), E = the fast-reference level; S = Q / Q(dark twin) (never atom
    number); S is read 30 ms after the light.
    Time in state (occupancy-weighted): |1,0> 8.86 + 2 + 5 = ~16 us, |2,-2> ~15 us (budget 35 / 100 us; prepare checks).
    Record per shot: data.cell_applied = [cell, kind, state, light detuning MHz, set point V, pulses, 0, measured slot us,
    tau_occ us]; data.i_outer_transducer_v[34] raw volts ([0] offset, [1..32] hold block, [33] at the operation phase).
    End state: tweezer off, imaging off, Raman shutter closed in the kernel; coils reset by cleanup_scan_kernel (normal end,
    RTIOUnderflow); any other exception: run()'s handler resets the coils, then Raman RF off, tweezer, imaging, shutter off,
    and re-raises. Currents: the standard 182 A PID point only. Nothing hard to reverse is touched.
    """

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=WARMUPS)
        p = self.p
        pins = [("frequency_detuned_hf_f1m1", F_C1M1, 1.), ("frequency_raman_transition", F_RAMAN_10, 1.),
                ("frequency_raman_transition_1m1_2m2", F_RAMAN_2M2, 1.), ("t_raman_pi_pulse", T_PI_10, 1.e-10),
                ("t_raman_pi_pulse_1m1_2m2", T_PI_2M2, 1.e-10), ("fraction_power_raman", FRACTION, 1.e-9),
                ("frequency_detuned_imaging_hf_far", -2019.5e6, 1.), ("amp_imaging_hf_far", 2.0, 1.e-9)]
        for key, val, tol in pins:
            if abs(getattr(p, key) - val) > tol:
                raise ValueError(f"{key} = {getattr(p, key)} differs from the in-file {val}: update the file on purpose")
        if RUN_NAME == "FAR_L1" and L0_RUN_ID is None:
            import os
            if os.environ.get("INSITU_ALLOW_PLACEHOLDER_DOSE") != "1":
                raise ValueError("FAR_L1: AMP_MAIN must come from the far L0's dose rule; set L0_RUN_ID and AMP_MAIN on "
                                 "purpose (INSITU_ALLOW_PLACEHOLDER_DOSE=1 only for a compile check)")
            print("!! INSITU_ALLOW_PLACEHOLDER_DOSE=1: placeholder doses, this run is a COMPILE CHECK only")
            p.dose_placeholder = 1.
        else:
            p.dose_placeholder = 0.
        p.t_hold_post_evap = T_HOLD
        p.N_far = N_FAR
        p.t_pci_pulse = 5.e-6
        p.t_read_gap = 20.e-6
        p.t_blast = 1.e-3
        p.t_slack_before_switch = 30.e-6   # RTIO slack after a blocking read block (96969 underflowed with 20 us)
        c_fs = [F_C1M1, F_C1M1 + SPLIT_10, F_C1M1 + SPLIT_2M2]
        t_pi = [T_PI_10 + p.t_raman_pulse_offset, T_PI_10 + p.t_raman_pulse_offset, T_PI_2M2 + p.t_raman_pulse_offset]
        self.t_pi_state = t_pi
        self.f_raman_state = [F_RAMAN_10, F_RAMAN_10, F_RAMAN_2M2]
        N = self.imaging._N_beatref_mult
        self.kind_cells, self.state_cells, self.det_cells, self.amp_cells = [], [], [], []
        self.npul_cells, self.tau_cells = [], []
        for det in [p.frequency_detuned_hf_f1m1, p.frequency_detuned_imaging_hf_far]:
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        for c in CELLS:
            kind, s, off, amp, npul, shots = c
            if kind not in (0, 1) or s not in (0, 1, 2) or npul not in (0, 1, 2) or shots < 1:
                raise ValueError(f"bad cell {c}")
            if kind == 0 and not (0.025 <= amp <= 0.20):
                raise ValueError(f"cell {c}: set point outside 0.025-0.20 V")
            det = c_fs[s] + off * 1.e6
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
            tau = 0. if s == 0 else (t_pi[s] + 2 * T_GAP + T_WINDOW)
            if s > 0 and tau > TAU_OCC_MAX[s]:
                raise ValueError(f"cell {c}: time in state {tau*1e6:.1f} us > budget {TAU_OCC_MAX[s]*1e6:.0f} us")
            self.kind_cells.append(int(kind)); self.state_cells.append(int(s)); self.det_cells.append(float(det))
            self.amp_cells.append(float(amp)); self.npul_cells.append(int(npul)); self.tau_cells.append(float(tau))
        if T_HOLD - T_HOLD_FIXED - p.t_tweezer_paint_rampdown1 - T_TR_WIN < 10.e-3:
            raise ValueError("hold too short for the transducer block")
        self.window_mu = self.core.seconds_to_mu(T_WINDOW)
        self.pulse2_mu = self.core.seconds_to_mu(T_WINDOW - T_PULSE)
        self.tr_step_mu = self.core.seconds_to_mu(T_TR_STEP)
        self.tr_win_mu = self.core.seconds_to_mu(T_TR_WIN)
        vals = np.concatenate([np.full(int(c[5]), float(i)) for i, c in enumerate(CELLS)])
        p.cell_idx = 0.
        self.xvar('cell_idx', vals)
        p.N_repeats = 1
        self.data.apd_far_before = self.data.add_data_container(N_FAR)
        self.data.apd_far_after = self.data.add_data_container(N_FAR)
        self.data.apd_far_fastref = self.data.add_data_container(N_FAR)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.cell_applied = self.data.add_data_container(9)
        self.data.i_outer_transducer_v = self.data.add_data_container(N_TR + 2)
        print(f"[{RUN_NAME}] {len(CELLS)} cells, {vals.size} shots + {WARMUPS} warm-ups")
        self.finish_prepare(shuffle=True)

    @kernel
    def far_reads(self, container) -> TFloat:
        step = self.core.seconds_to_mu(self.p.t_pci_pulse + self.p.t_read_gap)
        t = now_mu()
        s = 0.
        for i in range(self.p.N_far):
            v = self.imaging._integrated_pulse_v(self.p.t_pci_pulse, False)
            container.put_data(v, i)
            s += v
            t += step
            at_mu(t)
        return s / self.p.N_far

    @kernel
    def to_far(self, margin):
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, margin)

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
        t_pi = self.t_pi_state[state]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(kind), 1)
        self.data.cell_applied.put_data(float(state), 2)
        self.data.cell_applied.put_data(det * 1.e-6, 3)
        self.data.cell_applied.put_data(amp, 4)
        self.data.cell_applied.put_data(float(npul), 5)
        self.data.cell_applied.put_data(0., 6)
        self.data.cell_applied.put_data(self.tau_cells[cell] * 1.e6, 8)

        self.integrator.init()
        self.core.break_realtime()
        self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), 0)   # coil off: offset
        delay(10.e-3)
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_with_transducer()
        self.prep_raman(frequency_transition=self.f_raman_state[state], fraction_power=FRACTION)   # before the reads (96969)
        vb = self.far_reads(self.data.apd_far_before)         # all |1,-1>
        delay(self.p.t_slack_before_switch)
        self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), N_TR + 1)
        delay(0.5e-3)

        # the probe's power and detuning are set while every atom is still in |1,-1>
        self.imaging.set_power(amp)
        self.imaging.step_detuning(det, MARGIN_FAR)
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
        self.imaging.off()
        self.to_far(MARGIN_FAR)                          # light off; the far read needs the settled far detuning
        delay(T_LIGHT_WAIT)                              # 30 ms dark in the trap: pushed atoms leave
        va = self.far_reads(self.data.apd_far_after)

        # fast reference: resonant blast (tweezer on), then far reads with no atoms -> the per-shot empty level E
        delay(self.p.t_slack_before_switch)
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_f1m1, 25.e-6)
        self.imaging.pulse(self.p.t_blast)
        delay(10.e-6)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 25.e-6)
        vr = self.far_reads(self.data.apd_far_fastref)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)
        delay(50.e-6)
        self.tweezer.off()
        self.imaging.off()
        delay(10.e-3)
        self.data.cell_applied.put_data(self.core.mu_to_seconds(t_s1 - t_s0) * 1.e6, 7)
        aprint("PSHOT", cell, kind, state, (vr - vb) * 1.e3, (vr - va) * 1.e3)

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
