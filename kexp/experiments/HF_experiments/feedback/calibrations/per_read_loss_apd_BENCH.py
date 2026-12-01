from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
from kexp.util.artiq.async_print import aprint
import numpy as np

# Per-read loss at the exact feedback read (2026-11-25; user's request: "Do per read loss tests"): the far-read signal lost per spin
# read, at the feedback's read: 5 us, servo set point, -519.5 MHz, the feedback's read spacing. Plan B of the design.
# Design: C:\lab\skynet_log\outputs\2026-11-23_22-02_apd_total_n\per_read_loss_design.md ; plan (predictions, rules, written before data):
#   C:\lab\skynet_log\outputs\2026-11-23_22-02_apd_total_n\per_read_loss_plan.md ; reader: per_read_loss_read.py (same folder).
# Template: pulse_dose_apd.py (run D, 97027): prep_raman before the reads, 30 us slack after each blocking read block, the fast
# reference, the PSHOT print after the last RTIO event, run()'s handler. Park convention of f2m2_rabi_apd.py.
# Gate additions (plan amendment "gate additions a-c, 2026-11-25"; GATE_READ_MODEL_HISTORY_RESULTS.md section 3): (a) the in-train
# midpoint reads of the |1,-1> cells against the same-shot light-only level E (the light-reference train) as a pre-registered rule;
# more |1,-1> shots; (b) a LATE far block on the |1,-1> cells, ~3.0 ms after the train (the existing after block starts ~0.44 ms after
# it: the beat-lock settle of the 1.5 GHz step + 100 us margin), with the Raman re-parked for the wait; (c) E = the light-reference train, already in every shot (no kernel change).
# --- run-specific numbers ---------------------------------------------------------------------------------------------------
# The feedback's fixed pulse list (seed 532, N 11; programmed lengths, offset included; params_pw_af1.json, drawn at t_pi 8.968 us), seconds.
# prepare() scales it by t_pi(now) / 8.968 us, which keeps the drawn fractions of pi, and recomputes the steps, the mean step and the twin offset.
T_PULSES = [5.225e-6, 4.880e-6, 4.583e-6, 8.490e-6, 7.911e-6, 6.361e-6, 4.622e-6, 6.618e-6, 8.090e-6, 7.243e-6, 6.181e-6]
T_GAP_FIXED = 41.216e-6          # slack 17.0 + pretrigger 0.8 + read 5.0 + FIFO 18.416 us: step k lasts T_GAP_FIXED + t_k (mean 47.598 us)
T_PI_LIST = 8.968e-6             # t_pi the pulse list was drawn at
F_LIGHTSHIFT = 28.14e3           # Hz, frequency_lightshift (#96811): the twin's offset is F_LIGHTSHIFT x 5 us / mean step (phase-matched)
# read spacing of every train (reads cells and the light reference) = the mean step of the scaled list (about 47.8 us at t_pi 9.236 us)
F_PARK_OFFSET = -1.5e6           # Raman frequency during the hold and the first reads: >= 1 MHz from the line
T_HOLD = 0.300
N_FAR = 40
N_TRAIN = 21                     # train container length (n = 5, 11, 21; unused slots stay at the fill value)
N_LIGHTREF = 21
T_PRE_SET = 100.e-6              # 30 us slack + 70 us for the one raman.set (the f2m2 park convention) before the imaging step
T_LATE_WAIT = 1.4e-3             # |1,-1> cells: wait before the late far block (after the after block, its 30 us slack and the re-park);
                                 # the late block then starts ~3.0 ms after the train's last step (the after block at ~0.44 ms) (recorded per shot in far_block_delay)
# cells: (state 0 |1,-1> / 1 |1,0> pi...pi back / 2 superposition pi/2, no pulse back / 3 interleaved (11 feedback pulses + reads),
#         n reads, arm 0 reads / 1 dark twin, shots). n = 0 has no dark twin (the same sequence).
# PLAN[state] = (n = 0 shots, ((n, reads shots, dark shots), ...)). |1,-1> raised from 8 / 8 per n (gate additions a-b):
# its reads cells carry rule (a), and every |1,-1> cell carries the late block of rule (b).
PLAN = {0: (6, ((5, 10, 8), (11, 14, 8), (21, 30, 14))),
        1: (6, ((5, 14, 14), (11, 14, 14), (21, 12, 12))),
        2: (6, ((5, 10, 10), (11, 24, 24), (21, 10, 10)))}
CELLS = []
for _st, (_n0, _rest) in PLAN.items():
    CELLS.append((_st, 0, 0, _n0))
    for _n, _mr, _md in _rest:
        CELLS.append((_st, _n, 0, _mr))
        CELLS.append((_st, _n, 1, _md))
CELLS.append((3, 11, 0, 34))
CELLS.append((3, 11, 1, 34))
# BENCH: the three longest cells, 2 shots each, and the |1,-1> n 21 reads cell (the late block, ~3 ms after the train), 2 shots
CELLS = [(1, 21, 0, 2), (1, 21, 1, 2), (3, 11, 0, 2), (0, 21, 0, 2)]
# ------------------------------------------------------------------------------------------------------------------------------


class per_read_loss_apd_BENCH(EnvExperiment, Base, HoldPostEvap):
    """BENCH, NOT DATA (save_data=False; no warm-ups): the three longest cells of per_read_loss_apd.py, 2 shots each: |1,0> n 21 reads,
    |1,0> n 21 dark twin, interleaved n 11 reads; and |1,-1> n 21 reads, 2 shots (the late far block ~3 ms after the train, the Raman
    re-park before it). 8 shots. The kernel is the production kernel line for line; the only additions are the aprint lines at the end
    of the shot: SLACK_TRAIN / SLACK_TRAIN_LIGHTREF (minimum RTIO slack before a step, us; production records them in data.train_slack),
    SERVO (v_servo, frac_err, the threshold), BLOCKS (the after and late block start after the train, us, as data.far_block_delay; the
    after, late and fast-reference block means, V; the late block reads 0 V where it does not run). Every shot runs the fast reference
    (blast, light-reference train = E, far fast-reference reads). Criteria: no underflow or other exception; minimum train slack >= 10 us
    on every shot (30-40 us expected; < 20 us noted); PSHOT 8/8; the servo converged on every shot; BLOCKS on 8/8 with the late block
    on the 2 |1,-1> shots only, starting 2.8-3.3 ms after the train (after block 0.40-0.60 ms), every block mean finite and |V| < 10.2.
    Production docstring follows.

    PER-READ LOSS at the feedback read: far-read signal before and after n spin reads, with matched dark twins (2026-11-25).

    Per shot (APD stage in, SLM phase spot as the APD runs): midpoint detuning (-519.5 MHz), 0.5 ms settle, the imaging servo
    (stabilize_lightshift(p.imaging_lightshift_servo_hz), as the feedback) -> v_servo (= data.imaging_servo_setpoint, kept);
    far detuning + far set point 2.0 V (to_far overwrites the set point); HF tweezer BEC + 300 ms hold; prep_raman PARKED
    1.5 MHz off the line, before the reads; N_FAR far reads -> data.apd_far_before (all |1,-1>); 30 us slack; one raman.set to the
    cell's frequency (f0, or f0 + ~2.94 kHz for the interleaved dark twin); set_power(v_servo) and the step to -519.5 MHz (atoms in
    |1,-1>); the state pulse (|1,0>: pi; superposition: pi/2; |1,-1> and interleaved: none); the TRAIN of n 5 us blocking reads
    (spacing = the mean step, ~47.8 us; interleaved cells: the feedback's 11 pulses, each followed at once by its read, step k = 41.216 us + t_k, the list scaled by t_pi / 8.968 us) ->
    data.apd_train (dark twin: the same reads with the imaging switch off); |1,0>: pi back; raman shutter off; to_far (settled);
    N_FAR far reads -> data.apd_far_after (starts ~0.44 ms after the train); 30 us slack; |1,-1> cells only: Raman re-parked 1.5 MHz off
    the line, 1.4 ms wait, N_FAR far reads -> data.apd_far_late (starts ~3.0 ms after the train), 30 us slack; resonant blast (1 ms,
    tweezer on); LIGHT-REFERENCE train, no atoms (= E, the light-only midpoint level, same shot):
    set_power(v_servo), -519.5 MHz, 21 reads at the same spacing -> data.apd_lightref; 30 us slack; far point, N_FAR fast-reference reads ->
    data.apd_far_fastref; dark read; tweezer off; imaging off; 10 ms; the PSHOT print (cell, state, n, arm, ref - before, ref - after, mV).
    Cells (338 shots + 5 warm-ups, ~27.5 min): |1,-1> 90, |1,0> 86, superposition 94, interleaved (n 11, reads / phase-matched dark) 68.
    Record per shot: data.cell_applied = [cell, state (0 |1,-1>, 1 |1,0>, 2 superposition, 3 interleaved), n, arm (0 reads, 1 dark),
    Raman delta (Hz), v_servo (V)]; data.train_slack = [train, light-reference train] minimum RTIO slack before a step (us);
    data.far_block_delay = [after block, late block] first-read start after the train's last step (us; late -1 where it does not run);
    the servo record (imaging_servo_setpoint, imaging_servo_frac_err, servo_n_iter, servo_t_integration).
    Kernel containers are not reset between shots: the kernel writes 0 to apd_far_late where the late block does not run, and to the
    unused apd_train slots (reads n+1..21), so no slot carries the previous shot's values.
    End state: tweezer off and imaging off and the raman shutter off in the kernel; cleanup_scan_kernel per shot / RTIOUnderflow;
    any other exception: run()'s handler (break_realtime, reset_coils(), raman.off(), tweezer.off(), imaging.off(), raman shutter off)
    and re-raises. The servo's ValueError (stage not in) fires before atoms and is covered by the handler. Nothing hard to reverse
    is touched: no laser or amplifier state, no stage motion, no ExptParams write, no calibrates, no extreme EM gain (no Andor).
    The interleaved arm is the feedback's pulses and timing at a fixed resonant frequency (the real feedback moves its frequency by its posterior).
    prep_raman runs in its default phase mode 1 (synchronized); no DDS write happens inside a train, so the mode only fixes the phase at the raman.set.
    All values are FAR-READ SIGNAL, not atom number.
    """

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=False,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=0)
        if not (self.p.imaging_lightshift_servo_hz > 0.):
            raise ValueError("p.imaging_lightshift_servo_hz must be > 0: this experiment runs the feedback's servo")
        if abs(self.p.t_img_pulse - 5.e-6) > 1.e-9:
            raise ValueError(f"p.t_img_pulse {self.p.t_img_pulse} s is not the 5 us feedback read")
        self.p.t_hold_post_evap = T_HOLD
        self.p.N_far = N_FAR
        self.p.t_pci_pulse = 5.e-6
        self.p.t_read_gap = 20.e-6
        self.p.t_blast = 1.e-3
        self.p.t_slack_before_switch = 30.e-6   # RTIO slack after a blocking read block (96969 underflowed with 20 us)
        self.p.t_pre_set = T_PRE_SET
        self.p.t_late_wait_per_read_loss = T_LATE_WAIT
        self.p.t_raman_pi_applied = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        self.p.t_raman_half_applied = self.p.t_raman_pi_pulse / 2. + self.p.t_raman_pulse_offset
        f0 = float(np.ravel(np.asarray(self.p.frequency_raman_transition, dtype=float))[0])
        self.p.frequency_per_read_loss_park = f0 + F_PARK_OFFSET
        N = self.imaging._N_beatref_mult
        f_far = self.imaging.imaging_detuning_to_beat_ref(self.p.frequency_detuned_imaging_hf_far) * N
        for det in (self.p.frequency_detuned_hf_midpoint, self.p.frequency_detuned_hf_f1m1, self.p.frequency_detuned_imaging_hf_far):
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        f_mid = self.imaging.imaging_detuning_to_beat_ref(self.p.frequency_detuned_hf_midpoint) * N
        # steps beyond the settle calibration's range (96794/96797 to ~1.5 GHz) get extra margin
        self.margin_mid = 100.e-6 if abs(f_mid - f_far) <= 1.5e9 else 200.e-6
        if abs(f_mid - f_far) > 1.5e9:
            print(f"!! per_read_loss: the midpoint step is beyond the settle calibration; margin {self.margin_mid * 1e6:.0f} us")
        scale = float(self.p.t_raman_pi_pulse) / T_PI_LIST
        t_list = [t * scale for t in T_PULSES]
        step_mean = float(np.mean([T_GAP_FIXED + t for t in t_list]))
        delta_twin = F_LIGHTSHIFT * 5.e-6 / step_mean
        print(f"per_read_loss: pulse list x {scale:.4f}; mean step {step_mean * 1e6:.3f} us; twin offset {delta_twin:.1f} Hz")
        self.p.delta_twin_per_read_loss = delta_twin
        self.p.t_step_read_per_read_loss = step_mean
        self.t_pulse_list = [float(t) for t in t_list]
        self.t_step_list_mu = [self.core.seconds_to_mu(T_GAP_FIXED + t) for t in t_list]
        self.t_read_step_mu = self.core.seconds_to_mu(step_mean)
        self.t_lightref_step_mu = self.t_read_step_mu
        self.state_cells = [int(c[0]) for c in CELLS]
        self.n_cells = [int(c[1]) for c in CELLS]
        self.dark_cells = [int(c[2]) for c in CELLS]
        self.interleaved_cells = [1 if int(c[0]) == 3 else 0 for c in CELLS]
        self.delta_cells = [delta_twin if (int(c[0]) == 3 and int(c[2]) == 1) else 0. for c in CELLS]
        self.f_cells = [f0 + d for d in self.delta_cells]
        for c in CELLS:
            if c[1] > N_TRAIN:
                raise ValueError(f"cell {c}: n beyond the train container")
            if c[0] == 3 and c[1] != len(T_PULSES):
                raise ValueError(f"cell {c}: the interleaved arm runs the feedback's {len(T_PULSES)} pulses")
        vals = np.concatenate([np.full(int(c[3]), float(i)) for i, c in enumerate(CELLS)])
        self.p.cell_idx = 0.
        self.xvar('cell_idx', vals)
        self.p.N_repeats = 1
        self.data.apd_far_before = self.data.add_data_container(N_FAR)
        self.data.apd_train = self.data.add_data_container(N_TRAIN)
        self.data.apd_far_after = self.data.add_data_container(N_FAR)
        self.data.apd_far_late = self.data.add_data_container(N_FAR)     # |1,-1> cells only; 0 elsewhere
        self.data.far_block_delay = self.data.add_data_container(2)      # us after the train's last step: [after, late (-1: not run)]
        self.data.apd_lightref = self.data.add_data_container(N_LIGHTREF)
        self.data.apd_far_fastref = self.data.add_data_container(N_FAR)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.cell_applied = self.data.add_data_container(6)   # [cell, state, n, arm, Raman delta Hz, v_servo V]
        self.data.train_slack = self.data.add_data_container(2)    # min RTIO slack before a step (us): [train, light reference]
        # servo record (the set point itself is data.imaging_servo_setpoint, written by the servo)
        self.data.imaging_servo_frac_err = self.data.add_data_container(1)
        self.data.servo_n_iter = self.data.add_data_container(1)
        self.data.servo_t_integration = self.data.add_data_container(1)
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
    def read_train(self, container, n, step_mu, dark, interleaved) -> TFloat:
        """n blocking 5 us reads (the feedback read: the imaging switch on for t_img_pulse, integrated, sampled), one per step.
        dark = 1: the identical timeline with the imaging switch left off. interleaved = 1: a Raman pulse from the feedback's
        list starts each step and its read follows at once; the step is then 41.216 us + t_k. Returns the minimum RTIO slack
        before a step (us); -1 when n = 0."""
        t = now_mu()
        slack_min = 1.e3
        for i in range(n):
            at_mu(t)
            s = self.core.mu_to_seconds(now_mu() - self.core.get_rtio_counter_mu())
            if s < slack_min:
                slack_min = s
            step = step_mu
            if interleaved == 1:
                self.raman.pulse(self.t_pulse_list[i])
                step = self.t_step_list_mu[i]
            v = self.imaging._integrated_pulse_v(self.p.t_img_pulse, dark == 1)
            container.put_data(v, i)
            t += step
        if n == 0:
            return -1.
        at_mu(t)
        return slack_min * 1.e6

    @kernel
    def to_far(self, margin):
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, margin)

    @kernel
    def scan_kernel(self):
        cell = int(self.p.cell_idx + 0.5)
        state = self.state_cells[cell]
        n = self.n_cells[cell]
        dark = self.dark_cells[cell]
        interleaved = self.interleaved_cells[cell]
        delta = self.delta_cells[cell]
        f_op = self.f_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(state), 1)
        self.data.cell_applied.put_data(float(n), 2)
        self.data.cell_applied.put_data(float(dark), 3)
        self.data.cell_applied.put_data(delta, 4)

        self.integrator.init()
        # 1. the feedback's servo (base_expt_feedback.py): midpoint detuning, 0.5 ms settle, servo, no atoms
        self.core.break_realtime()
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        delay(0.5e-3)
        self.core.break_realtime()                       # the servo's sampler reads block the CPU
        n_iter, frac_err, t_int = self.imaging.stabilize_lightshift(self.p.imaging_lightshift_servo_hz)
        self.core.break_realtime()
        v_servo = self.imaging.dac_pid.v                 # the set point the servo left; to_far overwrites it with 2.0 V
        self.data.cell_applied.put_data(v_servo, 5)
        self.data.imaging_servo_frac_err.put_data(frac_err)
        self.data.servo_n_iter.put_data(float(n_iter))
        self.data.servo_t_integration.put_data(t_int)
        self.core.break_realtime()

        # 2. far point, SLM, atoms
        self.to_far(1.e-3)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.prepare_hf_tweezers()
        self.hold_post_evap()
        # parked (>= 1 MHz from the line), before the reads (96969)
        self.prep_raman(frequency_transition=self.p.frequency_per_read_loss_park)
        vb = self.far_reads(self.data.apd_far_before)         # all |1,-1>
        delay(self.p.t_slack_before_switch)
        delay(self.p.t_pre_set)
        self.raman.set(frequency_transition=f_op)             # one write: f0, or f0 + 2.96 kHz (interleaved dark twin)

        # 3. the feedback read's set point and detuning, atoms still in |1,-1>; the state pulse
        self.imaging.set_power(v_servo)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint, self.margin_mid)
        delay(2.e-6)
        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)       # to |1,0>
        elif state == 2:
            self.raman.pulse(self.p.t_raman_half_applied)     # to the equal superposition
        delay(2.e-6)

        # 4. the train
        slack_a = self.read_train(self.data.apd_train, n, self.t_read_step_mu, dark, interleaved)
        t_train_end = now_mu()                                # the train's last step ends here (n = 0: where it would start)
        delay(2.e-6)
        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)       # back to |1,-1>
        self.ttl.raman_shutter.off()

        # 5. far read after (starts ~0.44 ms after the train: settle of the 1.5 GHz step + margin)
        self.to_far(self.margin_mid)
        d_after = self.core.mu_to_seconds(now_mu() - t_train_end) * 1.e6
        va = self.far_reads(self.data.apd_far_after)
        delay(self.p.t_slack_before_switch)

        # 5b. |1,-1> cells only: the late far block (~3.0 ms after the train); Raman re-parked >= 1 MHz off the line for the wait
        d_late = -1.
        vl = 0.
        if state == 0:
            delay(self.p.t_pre_set)
            self.raman.set(frequency_transition=self.p.frequency_per_read_loss_park)
            delay(self.p.t_late_wait_per_read_loss)
            d_late = self.core.mu_to_seconds(now_mu() - t_train_end) * 1.e6
            vl = self.far_reads(self.data.apd_far_late)
            delay(self.p.t_slack_before_switch)

        # 6. blast, then the light-reference train (no atoms; E, the light-only midpoint level), then the fast reference
        self.imaging.set_power(self.p.amp_imaging_hf_far)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_f1m1, 25.e-6)
        self.imaging.pulse(self.p.t_blast)
        delay(10.e-6)
        self.imaging.set_power(v_servo)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint, self.margin_mid)
        slack_b = self.read_train(self.data.apd_lightref, N_LIGHTREF, self.t_lightref_step_mu, 0, 0)
        delay(self.p.t_slack_before_switch)
        self.to_far(self.margin_mid)
        vr = self.far_reads(self.data.apd_far_fastref)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)
        delay(50.e-6)
        self.tweezer.off()
        self.imaging.off()
        delay(10.e-3)
        self.data.train_slack.put_data(slack_a, 0)
        self.data.train_slack.put_data(slack_b, 1)
        self.data.far_block_delay.put_data(d_after, 0)
        self.data.far_block_delay.put_data(d_late, 1)
        # containers persist between shots: clear what this shot did not write (CPU only, after the last RTIO event)
        for i in range(n, N_TRAIN):
            self.data.apd_train.put_data(0., i)
        if state != 0:
            for i in range(self.p.N_far):
                self.data.apd_far_late.put_data(0., i)
        aprint("SLACK_TRAIN", cell, state, n, dark, slack_a)
        aprint("SLACK_TRAIN_LIGHTREF", cell, slack_b)
        aprint("SERVO", cell, v_servo, frac_err, self.p.frac_err_threshold_imaging_pid)
        aprint("BLOCKS", cell, state, d_after, d_late, va, vl, vr)
        aprint("PSHOT", cell, state, n, dark, (vr - vb) * 1.e3, (vr - va) * 1.e3)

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
