# CONFIRM: GENERATED from insitu_line_loss_far_F1M1_FINE.py (DESIGN.md amendment F2): only the cell block, the class
# name and this header changed; the kernel, the light record and NO_RAMAN are FINE's.
from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import T_HOLD_FIXED, T_COMMON_AFTER
from kexp.util.artiq.async_print import aprint
from waxx.control.beat_lock import T_APD_SAMPLER_CONV_MU
import numpy as np

# FINE: GENERATED from insitu_line_loss_far_F1M1.py, then edited by hand (DESIGN.md amendment F1): the cell block, the
# class name, and NO RAMAN (the Raman FP lock went to HOLD 01:48:56 and the relock failed; coordinator, before any FINE
# data): prep_raman is replaced by prep_no_raman (same delays and the same line-trigger wait; no Raman DDS, RF switch or
# shutter), and prepare() refuses any cell with state != 0, so no Raman pulse can run. The rest of the kernel is F1M1's.
# F1M1 was DERIVED BY HAND from insitu_line_loss_far_L3.py (2026-11-27, the |1,-1> in-trap loss audit). Same shot, far read, 30 ms
# dark wait, dark twins, warm-ups and randomised order as L3. Changes, all stated in DESIGN.md
# (C:\lab\skynet_log\outputs\2026-11-27_f1m1_loss_audit\DESIGN.md):
#   - |1,-1> only, plus a short |1,0> known positive at its accepted in-trap line (-469.3 MHz, 97892); no |2,-2>;
#   - ONE probe set point (0.10 V); dose = the NUMBER of 2 us pulses (1, 2, 4) on a 3 us pitch in an 11 us window
#     (L3: up to 2 pulses in a 5 us window). The window is the same in every cell (equal delays);
#   - dose-matched far-detuned controls on both sides (-1000 and -420 MHz) at every dose; dark twins at two detunings;
#   - a per-shot PROBE-LIGHT RECORD with no atoms: after the fast reference has emptied the trap, the cell's own probe
#     pattern is replayed into the APD (same set point, detuning, pulse count, same step from the far detuning), then the
#     same gate dark, then 1 x 2 us at 0.05 V and at 0.20 V (set-point calibration, a label) and a 1-pulse dark;
#     -> data.probe_light. Nothing before the far read 'after' changes except the window length;
#   - the per-shot group code is written into cell_applied[6] (0 in L3).
# No calibrates(): no write-back. Reader: analysis/imaging_lines/read_f1m1.py.
# --- RUN-SPECIFIC CELLS (CONFIRM; generated from insitu_line_loss_far_F1M1_FINE.py, kernel identical) -----------
# DESIGN.md amendment F2 (2026-11-27, before any CONFIRM data): the |1,-1> confirmation run asked for by the user after
# 98083 (FINE: FIT ACCEPTED, CORE SELECTIVITY NOT CONFIRMED; d0 -581.9 +/- 5.1 MHz a label). One pre-registered test:
# a FIXED core -590 .. -574 MHz (5 cells, 4 MHz steps, centred on 98083's label d0) at D4 = 0.10 V x 4 pulses against
# dose-matched far controls (-1000 / -420 MHz, also D4). D4 because 98078 gave Delta -0.75 +/- 0.16 there (D2 -0.48 +/-
# 0.12) and 98083's control scatter (~1.1 per shot) leaves D2 underpowered at this run length. Flank cells are labels.
# NO RAMAN, as FINE (lock in HOLD).
RUN_NAME = "FAR_F1M1_CONFIRM"
AMP = 0.10                        # V, the one probe set point on atoms (as F1M1 / FINE)
DOSES = (4,)                      # D4 only
D_MAIN = 4
CORE_CENTRE = -582.
CORE = [CORE_CENTRE - 8. + 4. * k for k in range(5)]     # MHz, -590 .. -574 (the fixed core)
FLANKS = [-622., -606., -558., -542.]                    # MHz, labels (location / width), D4
RED, BLUE = -1000., -420.                            # MHz, the dose-matched far controls (as F1M1)
DT_NEAR, DT_FAR = -582., -1000.                      # MHz, the |1,-1> dark twins (as F1M1)
NO_RAMAN = True                                      # Raman lock in HOLD: |1,-1> cells only, no Raman channel touched
# group codes (cell_applied[6]): 1 CORE, 2 RED, 3 BLUE, 4 FLANK, 6 DT_NEAR, 7 DT_FAR
# cell: (kind, state, ABSOLUTE light detuning MHz, set point V, pulses, shots, group)
CELLS = []
for _d in CORE:
    CELLS.append((0, 0, round(_d, 6), AMP, D_MAIN, 18, 1))
CELLS.append((0, 0, RED, AMP, D_MAIN, 50, 2))
CELLS.append((0, 0, BLUE, AMP, D_MAIN, 50, 3))
for _d in FLANKS:
    CELLS.append((0, 0, round(_d, 6), AMP, D_MAIN, 5, 4))
CELLS.append((1, 0, DT_NEAR, AMP, 0, 30, 6))
CELLS.append((1, 0, DT_FAR, AMP, 0, 30, 7))
WARMUPS = 5
# --- END RUN-SPECIFIC CELLS ----------------------------------------------------------------------------------------
F_C1M1 = -568.0e6                 # pinned |1,-1> imaging setpoint = frequency_detuned_hf_f1m1 (checked in prepare)
FRACTION = 0.25                   # = fraction_power_raman (the |1,0> pi time is at 0.25)
T_PULSE = 2.e-6                   # in-situ probe pulse length (fixed; dose by pulse count)
T_PITCH = 3.e-6                   # pulse k starts at +k * 3 us (L3: pulse 2 at +3 us)
N_PULSE_MAX = 4
T_WINDOW = 11.e-6                 # probe window, the same in every cell: 3 x 3 us + 2 us
T_GAP = 1.e-6                     # between the pi pulses and the window
MARGIN_FAR = 200.e-6              # margin of steps to / from the far detuning (> 1.5 GHz steps get 200 us, as f2m2)
T_LIGHT_WAIT = 30.e-3             # probe -> far read: dark, in the trap; atoms pushed by the probe leave (user)
T_HOLD = 0.300
N_FAR = 40                        # the established far read: 40 x 5 us at -2019.5 MHz, 2.0 V, 20 us gaps
N_TR = 32                         # transducer block: 32 samples 1.5 ms apart over the last 60 ms of the hold
T_TR_STEP = 1.5e-3
T_TR_WIN = 60.e-3
TAU_OCC_MAX = [0., 35.e-6]        # time-in-state budget (|1,0>: 97023)
AMP_ATOMS_MIN, AMP_ATOMS_MAX = 0.10, 0.20
T_REPLICA_PRE = 0.5e-3            # light off before the replica's set_power, as before the slot's
REPLICA_CAL_AMPS = [0.05, 0.20]   # V, 1 x 2 us each with no atoms (set-point calibration label)
T_REPLICA_CAL_OFF = 0.6e-3        # set_power -> calibration pulse (the slot's set_power -> window is ~0.55 ms)
N_LIGHT = 5                       # probe_light: [own pattern, own-gate dark, 0.05 V x1, 0.20 V x1, 1-pulse dark]


class insitu_line_loss_far_F1M1_CONFIRM(EnvExperiment, Base):
    """|1,-1> in-trap CONFIRMATION at D4 (0.10 V x 4), fixed core -590..-574 MHz vs far controls, APD far read (2026-11-27, CONFIRM; kernel = FINE).

    FINE / NO_RAMAN: |1,-1> cells only (prepare refuses others); prep_raman below reads prep_no_raman (same timeline,
    Raman shutter closed, Raman switch never opened); the "|1,0>" text below is F1M1's and does not apply here. The
    t_pi delays (from params) are kept as equal delays so the timeline is F1M1's. The rest of this docstring is F1M1's.

    Question (user, via the audit C:\\lab\\skynet_log\\outputs\\2026-11-27_f1m1_loss_audit\\REPORT.md): does |1,-1> show
    detuning-SELECTIVE loss in the trap, and where; if not, is its loss non-resonant (equal at far controls, same dose)?

    Per shot (APD stage IN, SLM phase spot as every APD run), as L3: far detuning (-2019.5 MHz) + far set point 2.0 V;
    transducer [0]; HF tweezer BEC (standard load); 300 ms hold with transducer block [1..32]; prep_raman at the |1,0>
    line (0.25; warm-up with the shutter closed; line trigger) BEFORE the reads, in every cell; N_FAR far reads ->
    data.apd_far_before; 30 us; transducer [33]; 0.5 ms; probe set point and detuning; the slot: pi (|1,0> cells only;
    equal delay otherwise), 1 us, 11 us window (0, 1, 2 or 4 pulses of 2 us at +0/3/6/9 us), 1 us, pi back at once
    (|1,0> cells; equal delay otherwise); Raman shutter off; imaging off; step to the far detuning and set point; 30 ms
    dark in the trap; N_FAR far reads -> data.apd_far_after; 30 us; fast reference: resonant blast at f1m1 (1 ms,
    tweezer on), N_FAR far reads with no atoms -> data.apd_far_fastref; dark read -> data.apd_dark. NEW, no atoms left:
    the probe-light record -> data.probe_light (see N_LIGHT). Tweezer off; imaging off; 10 ms.
    Count: FAR-READ SIGNAL Q = (E - after)/(E - before), E = the fast-reference level; S = Q / Q(dark twins) (never atom
    number); S is read 30 ms after the light.
    Time in state: |1,0> cells t_pi + 1 + 11 + 1 us = ~21.8 us (budget 35 us; prepare checks).
    Record per shot: data.cell_applied = [cell, kind, state, light detuning MHz, set point V, pulses, GROUP, measured slot
    us, tau_occ us]; data.i_outer_transducer_v[34] raw volts; data.probe_light[5] raw integrated APD volts.
    End state: tweezer off, imaging off, Raman shutter closed in the kernel; coils reset by cleanup_scan_kernel (normal
    end, RTIOUnderflow); any other exception in a shot: the scanner's cleanup_abort_kernel (shutter off, coils reset,
    lightsheet and tweezer off), then run()'s handler (coils, Raman RF, tweezer, imaging, shutter off) and re-raise.
    Currents: the standard 182 A PID point only. Nothing hard to reverse is touched. No calibrates(), no write-back.
    """

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=WARMUPS)
        p = self.p
        # the |1,0> Raman line and pi time come from the params at run time (as the L3 re-run), printed here and recorded
        # in params/; they set only the state transfer of the 24 |1,0> known-positive shots
        print(f"[{RUN_NAME} Raman from params] f10 {p.frequency_raman_transition / 1e6:.7f} MHz, "
              f"t_pi10 {p.t_raman_pi_pulse * 1e6:.4f} us")
        pins = [("frequency_detuned_hf_f1m1", F_C1M1, 1.), ("fraction_power_raman", FRACTION, 1.e-9),
                ("frequency_detuned_imaging_hf_far", -2019.5e6, 1.), ("amp_imaging_hf_far", 2.0, 1.e-9)]
        for key, val, tol in pins:
            if abs(getattr(p, key) - val) > tol:
                raise ValueError(f"{key} = {getattr(p, key)} differs from the in-file {val}: update the file on purpose")
        p.t_hold_post_evap = T_HOLD
        p.N_far = N_FAR
        p.t_pci_pulse = 5.e-6
        p.t_read_gap = 20.e-6
        p.t_blast = 1.e-3
        p.t_slack_before_switch = 30.e-6   # RTIO slack after a blocking read block (96969 underflowed with 20 us)
        tp10 = float(p.t_raman_pi_pulse)
        t_pi = [tp10 + p.t_raman_pulse_offset, tp10 + p.t_raman_pulse_offset]
        self.t_pi_state = t_pi
        self.f_raman_state = [float(p.frequency_raman_transition), float(p.frequency_raman_transition)]
        # pulse spacing and window guards
        if T_PITCH - T_PULSE < 1.e-6 - 1.e-12:
            raise ValueError("pulse gap < 1 us")
        if (N_PULSE_MAX - 1) * T_PITCH + T_PULSE > T_WINDOW + 1.e-12:
            raise ValueError("the window does not hold N_PULSE_MAX pulses")
        for a in REPLICA_CAL_AMPS:
            if not (0.05 <= a <= AMP_ATOMS_MAX):
                raise ValueError(f"replica calibration set point {a} V outside 0.05-0.20 V")
        N = self.imaging._N_beatref_mult
        self.kind_cells, self.state_cells, self.det_cells, self.amp_cells = [], [], [], []
        self.npul_cells, self.tau_cells, self.group_cells = [], [], []
        for det in [p.frequency_detuned_hf_f1m1, p.frequency_detuned_imaging_hf_far]:
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        for c in CELLS:
            kind, s, d_abs, amp, npul, shots, grp = c
            if kind not in (0, 1) or s not in (0, 1) or npul not in (0, 1, 2, 4) or shots < 1 or not (1 <= grp <= 9):
                raise ValueError(f"bad cell {c}")
            if kind == 1 and npul != 0:
                raise ValueError(f"cell {c}: a dark twin has 0 pulses")
            if NO_RAMAN and s != 0:
                raise ValueError(f"cell {c}: NO_RAMAN (Raman lock in HOLD) allows |1,-1> cells only")
            if kind == 0 and (npul < 1 or not (AMP_ATOMS_MIN <= amp <= AMP_ATOMS_MAX)):
                raise ValueError(f"cell {c}: a probe cell needs >= 1 pulse and a set point in 0.10-0.20 V")
            det = d_abs * 1.e6
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
            tau = 0. if s == 0 else (t_pi[s] + 2 * T_GAP + T_WINDOW)
            if s > 0 and tau > TAU_OCC_MAX[s]:
                raise ValueError(f"cell {c}: time in state {tau*1e6:.1f} us > budget {TAU_OCC_MAX[s]*1e6:.0f} us")
            self.kind_cells.append(int(kind)); self.state_cells.append(int(s)); self.det_cells.append(float(det))
            self.amp_cells.append(float(amp)); self.npul_cells.append(int(npul)); self.tau_cells.append(float(tau))
            self.group_cells.append(int(grp))
        if T_HOLD - T_HOLD_FIXED - p.t_tweezer_paint_rampdown1 - T_TR_WIN < 10.e-3:
            raise ValueError("hold too short for the transducer block")
        self.window_mu = self.core.seconds_to_mu(T_WINDOW)
        self.pitch_mu = self.core.seconds_to_mu(T_PITCH)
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
        self.data.probe_light = self.data.add_data_container(N_LIGHT)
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
    def probe_window_v(self, npul, dark) -> TFloat:
        """The integrated APD voltage over a probe pattern: npul pulses of T_PULSE on the T_PITCH grid (a 1-pulse gate
        for npul 0), or the same gate with no light (dark). The integrator steps of imaging._integrated_pulse_v, with
        the gate held open over the whole pattern. Blocking read: slack ~0 on return. No atoms are present when called."""
        n_eff = npul
        if n_eff < 1:
            n_eff = 1
        t1 = now_mu()
        self.imaging.integrator.begin_integrate(reset=False)
        for k in range(n_eff):
            at_mu(t1 + k * self.pitch_mu)
            if dark or npul < 1:
                delay(T_PULSE)
            else:
                self.imaging.pulse(T_PULSE)
        self.imaging.integrator.stop_and_settle()
        t0 = now_mu()
        at_mu(t0 + T_APD_SAMPLER_CONV_MU)
        self.imaging.integrator.clear(t=0)
        at_mu(t0)
        v = self.imaging.integrator.sample()
        return v

    @kernel
    def prep_no_raman(self):
        """prep_raman's timeline (kexp/base/control.py: 3 ms warm-up, 10 us, 3 ms, line trigger, 4.7 ms) with no Raman
        DDS init, no Raman RF pulse and the Raman shutter left closed. Keeps the line-trigger phase of every shot."""
        delay(3.e-3)
        delay(10.e-6)
        delay(3.e-3)
        self.ttl.line_trigger.wait_for_line_trigger()
        delay(4.7e-3)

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
        self.data.cell_applied.put_data(float(self.group_cells[cell]), 6)
        self.data.cell_applied.put_data(self.tau_cells[cell] * 1.e6, 8)

        self.integrator.init()
        self.core.break_realtime()
        self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), 0)   # coil off: offset
        delay(10.e-3)
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_with_transducer()
        self.prep_no_raman()                             # NO_RAMAN: prep_raman's timeline, no Raman channel touched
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
        for k in range(npul):
            at_mu(t1 + k * self.pitch_mu)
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

        # probe-light record, no atoms (trap emptied by the blast): the cell's own pattern from the same far-detuning
        # step and set point history as the slot, then its gate dark, then the set-point calibration pulses
        delay(self.p.t_slack_before_switch)
        delay(T_REPLICA_PRE)
        self.imaging.set_power(amp)
        self.imaging.step_detuning(det, MARGIN_FAR)
        delay(t_pi + T_GAP)
        vl = self.probe_window_v(npul, False)
        delay(self.p.t_slack_before_switch)
        vld = self.probe_window_v(npul, True)
        delay(self.p.t_slack_before_switch)
        self.imaging.set_power(REPLICA_CAL_AMPS[0])
        delay(T_REPLICA_CAL_OFF)
        v05 = self.probe_window_v(1, False)
        delay(self.p.t_slack_before_switch)
        self.imaging.set_power(REPLICA_CAL_AMPS[1])
        delay(T_REPLICA_CAL_OFF)
        v20 = self.probe_window_v(1, False)
        delay(self.p.t_slack_before_switch)
        vd1 = self.probe_window_v(1, True)
        self.data.probe_light.put_data(vl, 0)
        self.data.probe_light.put_data(vld, 1)
        self.data.probe_light.put_data(v05, 2)
        self.data.probe_light.put_data(v20, 3)
        self.data.probe_light.put_data(vd1, 4)
        delay(50.e-6)
        self.tweezer.off()
        self.imaging.off()
        delay(10.e-3)
        self.data.cell_applied.put_data(self.core.mu_to_seconds(t_s1 - t_s0) * 1.e6, 7)
        aprint("PSHOT", cell, kind, state, (vr - vb) * 1.e3, (vr - va) * 1.e3, (vl - vld) * 1.e3)

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.reset_coils()
            self.raman.off()                      # the Raman RF switch (cleanup_abort_kernel does not open it); after the coils
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
