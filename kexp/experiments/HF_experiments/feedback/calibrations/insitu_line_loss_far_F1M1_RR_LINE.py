# RR_LINE: GENERATED from insitu_line_loss_far_F1M1_RR_CONTROL.py (sha16 467df46c1632be12; DESIGN.md amendment F4,
# 2026-11-27) after its control run 98592 gave GO (rec20 0.960 +/- 0.082, far/T20 1.065 +/- 0.097). Changes, nothing else:
#   - the cell block (the |1,-1> line grid inside a 20 us release, far controls, dark twins), the class name, this header;
#   - the probe window starts T_LEAD = 4 us after the RF switch goes off (RR_CONTROL: 1 us), so the AOD's acoustic
#     turn-off cannot leave trap light on the first pulse (gate GATE_RR_CONTROL.md note); a release must now hold
#     4 us + 11 us + 1 us (T_REL_MIN 16 us). The slot is still padded to REL_MAX in every cell.
# The far read (one fixed frequency) and everything else are RR_CONTROL's. NO RAMAN. No calibrates(): a write-back, if any,
# is by hand after the reader accepts and the physics gate passes. Reader: read_f1m1_rr_line.py.
# --- below: RR_CONTROL's header, kept for the record ---
# RR_CONTROL: DERIVED BY HAND from insitu_line_loss_far_F1M1_CONFIRM.py (sha16 2caff7104858f535; DESIGN.md amendment F3,
# 2026-11-27). The user asked for the |1,-1> line by LOSS with the read at ONE fixed frequency, the probe applied in a
# RELEASE-AND-RECAPTURE of the tweezer (no trap light during the probe), and a CONTROL first. This file is that control.
# Changes from CONFIRM, nothing else:
#   - the cell table carries a release time t_rel (us) per cell (8th field);
#   - RELEASE in the slot: the tweezer AWG RF switch (tweezer.sw_ttl) goes OFF at the slot start t_b and back ON at
#     t_b + t_rel; the probe window (if any) starts at t_b + 1 us and ends by t_b + 12 us; the slot always lasts SLOT
#     (= REL_MAX) before the closing 1 us gap, in every cell, so the timeline does not depend on t_rel. AO1, AO2, PID1 and
#     PID2 are not touched (toggling the PID2 enable presets its integrator to AO2's peak: a larger transient);
#   - a per-shot PD2 BLINK RECORD with no atoms (after the probe-light record, PID2 still engaged): PD2 once with no
#     release, then 8 replays of the cell's own release, PD2 sampled at t_rel/2 (inside the release) and t_rel + 2, 5,
#     10, 20, 50, 100, 300 us -> data.pd2_blink[9] (raw Sampler volts);
#   - data.t_release_us[1] per shot.
# The far read (40 x 5 us at -2019.5 MHz, 2.0 V) before and 30 ms after the slot is CONFIRM's: the read is at one fixed
# frequency in every cell. NO RAMAN, as CONFIRM. No calibrates(): no write-back. Reader: read_f1m1_rr_control.py.
from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import T_HOLD_FIXED, T_COMMON_AFTER
from kexp.util.artiq.async_print import aprint
from waxx.control.beat_lock import T_APD_SAMPLER_CONV_MU
import numpy as np

# --- RUN-SPECIFIC CELLS (RR_LINE) ------------------------------------------------------------------------------------
# DESIGN.md amendment F4 (before any RR_LINE data). D4 (0.10 V x 4 pulses) inside a 20 us release at every probe cell.
# Groups (cell_applied[6]): 1 GRID, 2 FAR control (-1000 MHz), 6 DT_NEAR (dark twin -582), 7 DT_FAR (dark twin -1000).
RUN_NAME = "FAR_F1M1_RR_LINE"
AMP = 0.10
T_REL_US = 20.
GRID = [-604. + 3. * k for k in range(21)]         # MHz, -604 .. -544, 3 MHz steps
DET_DARK = -582.
DET_FAR = -1000.
# cell: (kind, state, ABSOLUTE light detuning MHz, set point V, pulses, shots, group, t_rel us)
CELLS = []
for _d in GRID:
    CELLS.append((0, 0, round(_d, 6), AMP, 4, 10, 1, T_REL_US))
CELLS.append((0, 0, DET_FAR, AMP, 4, 40, 2, T_REL_US))
CELLS.append((1, 0, DET_DARK, AMP, 0, 25, 6, T_REL_US))
CELLS.append((1, 0, DET_FAR, AMP, 0, 25, 7, T_REL_US))
WARMUPS = 5
# --- END RUN-SPECIFIC CELLS --------------------------------------------------------------------------------------------
REL_MAX = 50.e-6                  # the slot lasts this long in every cell (as RR_CONTROL)
T_LEAD = 4.e-6                    # RF switch off -> first probe pulse (RR_CONTROL: T_GAP = 1 us)
T_REL_MIN = 16.e-6                # a nonzero release must hold T_LEAD + the 11 us window + 1 us
PD_POST = [2.e-6, 5.e-6, 10.e-6, 20.e-6, 50.e-6, 100.e-6, 300.e-6]   # PD2 samples after the release ends
N_PD = 2 + len(PD_POST)           # [no release, t_rel/2, t_rel + PD_POST...]
T_PD_GAP = 1.e-3                  # between PD2 replays
F_C1M1 = -568.0e6                 # pinned |1,-1> imaging setpoint = frequency_detuned_hf_f1m1 (checked in prepare)
FRACTION = 0.25                   # = fraction_power_raman (kept from CONFIRM's pins)
T_PULSE = 2.e-6
T_PITCH = 3.e-6
N_PULSE_MAX = 4
T_WINDOW = 11.e-6
T_GAP = 1.e-6
MARGIN_FAR = 200.e-6
T_LIGHT_WAIT = 30.e-3
T_HOLD = 0.300
N_FAR = 40
N_TR = 32
T_TR_STEP = 1.5e-3
T_TR_WIN = 60.e-3
TAU_OCC_MAX = [0., 35.e-6]
AMP_ATOMS_MIN, AMP_ATOMS_MAX = 0.10, 0.20
T_REPLICA_PRE = 0.5e-3
REPLICA_CAL_AMPS = [0.05, 0.20]
T_REPLICA_CAL_OFF = 0.6e-3
N_LIGHT = 5


class insitu_line_loss_far_F1M1_RR_LINE(EnvExperiment, Base):
    """|1,-1> release-and-recapture LINE run (DESIGN.md F4; kernel = RR_CONTROL's with a 4 us probe lead). RR_CONTROL docstring: (2026-11-27, DESIGN.md F3; kernel = CONFIRM's plus the release and the PD2
    record). Per shot, as CONFIRM: far detuning + far set point; transducer [0]; HF tweezer BEC (standard load); 300 ms
    hold with the transducer block; prep_no_raman; far reads -> apd_far_before; 0.5 ms; probe set point + detuning; SLOT:
    tweezer RF switch off at t_b (t_rel > 0), 1 us, 11 us window (0 or 4 pulses of 2 us), switch on at t_b + t_rel, slot
    padded to REL_MAX, 1 us; imaging off; far detuning; 30 ms dark in the trap; far reads -> apd_far_after; fast reference
    (1 ms resonant blast, tweezer on) and its far reads; dark read; probe-light record (no atoms); PD2 blink record (no
    atoms); tweezer off; imaging off; 10 ms.
    Count: FAR-READ SIGNAL Q = (E - after)/(E - before) (never atom number), read 30 ms after the slot.
    End state: tweezer off, imaging off, Raman shutter closed; the RF switch is back ON after every release, and
    tweezer.off() opens it at the shot end. Normal end and RTIOUnderflow: cleanup_scan_kernel. Any other exception:
    cleanup_abort_kernel, then run()'s handler (coils, Raman RF, tweezer, imaging, shutter off) and re-raise.
    Currents: the standard 182 A PID point only. Nothing hard to reverse is touched. No calibrates(), no write-back.
    """

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=WARMUPS)
        p = self.p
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
        p.t_slack_before_switch = 30.e-6
        tp10 = float(p.t_raman_pi_pulse)
        t_pi = [tp10 + p.t_raman_pulse_offset, tp10 + p.t_raman_pulse_offset]
        self.t_pi_state = t_pi
        if T_PITCH - T_PULSE < 1.e-6 - 1.e-12:
            raise ValueError("pulse gap < 1 us")
        if (N_PULSE_MAX - 1) * T_PITCH + T_PULSE > T_WINDOW + 1.e-12:
            raise ValueError("the window does not hold N_PULSE_MAX pulses")
        if T_REL_MIN < T_LEAD + T_WINDOW + 1.e-6 - 1.e-12 or REL_MAX < T_REL_MIN:
            raise ValueError("release bounds do not hold the probe window")
        N = self.imaging._N_beatref_mult
        self.kind_cells, self.state_cells, self.det_cells, self.amp_cells = [], [], [], []
        self.npul_cells, self.tau_cells, self.group_cells, self.rel_cells = [], [], [], []
        for det in [p.frequency_detuned_hf_f1m1, p.frequency_detuned_imaging_hf_far]:
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        for c in CELLS:
            kind, s, d_abs, amp, npul, shots, grp, rel_us = c
            rel = rel_us * 1.e-6
            if kind not in (0, 1) or s != 0 or npul not in (0, 4) or shots < 1 or not (1 <= grp <= 9):
                raise ValueError(f"bad cell {c} (|1,-1> only, NO RAMAN)")
            if kind == 1 and npul != 0:
                raise ValueError(f"cell {c}: a dark cell has 0 pulses")
            if kind == 0 and (npul < 1 or not (AMP_ATOMS_MIN <= amp <= AMP_ATOMS_MAX)):
                raise ValueError(f"cell {c}: a probe cell needs >= 1 pulse and a set point in 0.10-0.20 V")
            if not (rel == 0. or T_REL_MIN - 1.e-12 <= rel <= REL_MAX + 1.e-12):
                raise ValueError(f"cell {c}: t_rel must be 0 or {T_REL_MIN*1e6:.0f}-{REL_MAX*1e6:.0f} us")
            det = d_abs * 1.e6
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
            self.kind_cells.append(int(kind)); self.state_cells.append(int(s)); self.det_cells.append(float(det))
            self.amp_cells.append(float(amp)); self.npul_cells.append(int(npul)); self.tau_cells.append(0.)
            self.group_cells.append(int(grp)); self.rel_cells.append(self.core.seconds_to_mu(rel))
        if T_HOLD - T_HOLD_FIXED - p.t_tweezer_paint_rampdown1 - T_TR_WIN < 10.e-3:
            raise ValueError("hold too short for the transducer block")
        self.window_mu = self.core.seconds_to_mu(T_WINDOW)
        self.pitch_mu = self.core.seconds_to_mu(T_PITCH)
        self.gap_mu = self.core.seconds_to_mu(T_GAP)
        self.lead_mu = self.core.seconds_to_mu(T_LEAD)
        self.slot_mu = self.core.seconds_to_mu(REL_MAX)
        self.pd_post_mu = [self.core.seconds_to_mu(t) for t in PD_POST]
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
        self.data.pd2_blink = self.data.add_data_container(N_PD)
        self.data.t_release_us = self.data.add_data_container(1)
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
    def pd2_blink_record(self, rel_mu):
        """No atoms, PID2 engaged: PD2 with no release, then 8 replays of the release, one PD2 sample per replay."""
        delay(self.p.t_slack_before_switch)
        delay(T_PD_GAP)
        self.data.pd2_blink.put_data(self.tweezer.read_pid2_pd(), 0)
        for k in range(N_PD - 1):
            delay(self.p.t_slack_before_switch)
            delay(T_PD_GAP)
            t_b = now_mu()
            if rel_mu > 0:
                self.tweezer.sw_ttl.off()
                at_mu(t_b + rel_mu)
                self.tweezer.sw_ttl.on()
            if k == 0:
                at_mu(t_b + rel_mu // 2)
            else:
                at_mu(t_b + rel_mu + self.pd_post_mu[k - 1])
            self.data.pd2_blink.put_data(self.tweezer.read_pid2_pd(), k + 1)
        delay(self.p.t_slack_before_switch)

    @kernel
    def scan_kernel(self):
        cell = int(self.p.cell_idx + 0.5)
        kind = self.kind_cells[cell]
        state = self.state_cells[cell]
        det = self.det_cells[cell]
        amp = self.amp_cells[cell]
        npul = self.npul_cells[cell]
        rel_mu = self.rel_cells[cell]
        t_pi = self.t_pi_state[state]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(kind), 1)
        self.data.cell_applied.put_data(float(state), 2)
        self.data.cell_applied.put_data(det * 1.e-6, 3)
        self.data.cell_applied.put_data(amp, 4)
        self.data.cell_applied.put_data(float(npul), 5)
        self.data.cell_applied.put_data(float(self.group_cells[cell]), 6)
        self.data.cell_applied.put_data(self.tau_cells[cell] * 1.e6, 8)
        self.data.t_release_us.put_data(self.core.mu_to_seconds(rel_mu) * 1.e6, 0)

        self.integrator.init()
        self.core.break_realtime()
        self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), 0)
        delay(10.e-3)
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        self.hold_with_transducer()
        self.prep_no_raman()
        vb = self.far_reads(self.data.apd_far_before)
        delay(self.p.t_slack_before_switch)
        self.data.i_outer_transducer_v.put_data(self.sampler.outer_coil_transducer.sample(), N_TR + 1)
        delay(0.5e-3)

        self.imaging.set_power(amp)
        self.imaging.step_detuning(det, MARGIN_FAR)
        t_s0 = now_mu()
        delay(t_pi)                                      # equal delay (NO RAMAN), as CONFIRM
        # SLOT: release, window, recapture; the slot lasts slot_mu in every cell
        t_b = now_mu()
        if rel_mu > 0:
            self.tweezer.sw_ttl.off()
        t1 = t_b + self.lead_mu                       # RR_LINE: 4 us lead (RR_CONTROL: gap_mu)
        for k in range(npul):
            at_mu(t1 + k * self.pitch_mu)
            self.imaging.pulse(T_PULSE)
        at_mu(t1 + self.window_mu)
        if rel_mu > 0:
            at_mu(t_b + rel_mu)                          # >= t1 + window + 1 us (prepare)
            self.tweezer.sw_ttl.on()
        at_mu(t_b + self.slot_mu)
        delay(T_GAP)
        delay(t_pi)
        t_s1 = now_mu()
        self.ttl.raman_shutter.off()
        self.imaging.off()
        self.to_far(MARGIN_FAR)
        delay(T_LIGHT_WAIT)
        va = self.far_reads(self.data.apd_far_after)

        delay(self.p.t_slack_before_switch)
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_f1m1, 25.e-6)
        self.imaging.pulse(self.p.t_blast)
        delay(10.e-6)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 25.e-6)
        vr = self.far_reads(self.data.apd_far_fastref)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)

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
        self.pd2_blink_record(rel_mu)
        delay(50.e-6)
        self.tweezer.off()
        self.imaging.off()
        delay(10.e-3)
        self.data.cell_applied.put_data(self.core.mu_to_seconds(t_s1 - t_s0) * 1.e6, 7)
        aprint("PSHOT", cell, kind, rel_mu, (vr - vb) * 1.e3, (vr - va) * 1.e3, (vl - vld) * 1.e3)

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.reset_coils()
            self.raman.off()
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
