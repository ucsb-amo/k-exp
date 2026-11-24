from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.util.artiq.async_print import aprint
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2
import numpy as np
from numpy import int64

# Tweezer dump dial (2026-10-30, outputs/2026-10-30_15-08_tweezer_dump, PLAN.md A7 / Q3_state): after
# prepare_hf_tweezers (i.e. at 182 A, after start_pid and its 30 ms settle) the PID2 set point goes
# from v0 down to v_dump in T_DOWN, waits T_BOTTOM, and returns to v0 in T_UP (constant adiabaticity
# ramps, tweezer.adiabatic_ramp with V_OFFSET), so every arm, the control included, gets the same
# 200 ms. The dump settings are fractions of v0 = p.v_pd_hf_tweezer_1064_rampdown2_end (0.85 V now).
# PROVISIONAL: 10-30 measured at v0 = 0.9 V (the PID2 map was replaced 11-20, #96059): there the 182 A
# dial gave APD OD ratios ~0.74 / 0.67 / 0.55 at 0.42 / 0.39 / 0.37 V (fractions 0.47 / 0.43 / 0.41),
# N fell in steps below ~0.40 V (fraction ~0.44) and the half-N set point drifted with coil water.
# F, read every shot, measures N, so the dial only has to spread N, not hit a fraction.
DUMP_FRACS = [1.0, 0.55, 0.49, 0.45, 0.42]   # arm 0 = control (v0 -> v0, same timeline)
V_MIN = 0.30                                  # refuse a dump set point below this (V)
V_OFFSET = 0.008                              # adiabatic_ramp: set point at zero optical power (10-30 value)
T_DOWN = 50.e-3
T_BOTTOM = 100.e-3
T_UP = 50.e-3
T_STEP = 250.e-6                              # adiabatic_ramp step (10-30 value)
N_REP = 15              # shots per dump setting (written into the xvar values, N_repeats = 1)
T_HOLD = 0.300          # s after the dump, painting ramp-off included
N_FAR = 20              # far-detuned number reads per read block
N_TRAIN = 20            # resonant Raman pulses in the contrast train, one midpoint read after each
FRAC_PI_TRAIN = 1.0     # pulse area per train step, in units of pi (as number_and_contrast_per_shot.py)
BG_TRAP_ON = 1          # 1: tweezer back on at the evaporation end point for the background reads; 0: off


class number_dumpdial_contrast(EnvExperiment, Base):
    """Per-shot APD contrast C (20-step pi train) against the per-shot far number read F (20 reads),
    with N varied by the 10-30 tweezer dump dial at a fixed 300 ms hold (user request 2026-11-24).

    The sequence is number_and_contrast_per_shot.py (step numbers there) with two changes:
      * N_FAR = 20 far reads (was 5);
      * a dump cycle right after prepare_hf_tweezers() (see DUMP_FRACS above): the existing dial of
        outputs/2026-10-30_15-08_tweezer_dump, "where = 1" (at 182 A, after start_pid), re-implemented
        here as a call after the library routine, so the library body is not copied or overridden.
        The 300 ms hold (2 ms, painting ramp-off, plain hold) starts after the dump returns.
    Pulse convention of the train: programmed length = FRAC_PI_TRAIN * t_raman_pi_pulse +
    t_raman_pulse_offset (the coherent area is FRAC_PI_TRAIN * pi).

    xvar dump_arm in 0..4 (arm 0 = control, no dump), 15 repeats each (written into the values,
    N_repeats = 1), shuffled: 75 shots + 3 warm-ups (warm-ups run arm 0), ~4.8 s each, ~6.5 min.
    The kernel's record of each shot's setting: data.dump_applied = [arm, v_dump (V), v0 (V)].

    Analysis: C:/lab/skynet_log/outputs/2026-11-23_22-02_apd_total_n/number_norm.py e3 <run id>.

    End state: as number_and_contrast_per_shot.py. The dump only moves the PID2 set point between
    DUMP_FRACS * v0 and v0, below the evaporation-2 start, with the painting held; it ends back at v0.
    Normal finish: tweezer, imaging and Raman RF off in the kernel; cleanup_scan_kernel (after every
    shot and after an RTIOUnderflow) closes the Raman shutter, resets the coils, turns the 1064 and the
    imaging and Raman RF off. Any other exception: cleanup_abort_kernel (Base's safe state plus
    imaging and Raman RF off), then run()'s handler resets the coils and turns the tweezer, imaging,
    Raman RF and the Raman shutter off before re-raising.
    """
    # Audit notes (written offline; never run when this was written): hardware as
    # number_and_contrast_per_shot.py plus the dump's tweezer PID2 set point ramps (tweezer.adiabatic_ramp
    # as 10-30 Q3_state.py). Pulse area, read model and background: see that file's notes.

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      save_on_underflow=True,
                      warmup_shots=3)

        if not (self.p.imaging_lightshift_servo_hz > 0.):
            raise ValueError("imaging_lightshift_servo_hz must be > 0: this run uses the servo's set point")
        self.p.lightshift_slope_factor_applied = self.imaging.lightshift_slope_factor   # record of what Base set

        # dump arms (lists on the experiment, indexed in the kernel by the arm)
        v0 = float(self.p.v_pd_hf_tweezer_1064_rampdown2_end)
        self.v0 = v0
        self.a_v = [float(f * v0) for f in DUMP_FRACS]
        if DUMP_FRACS[0] != 1.0:
            raise ValueError("dump arm 0 must be the control (fraction 1.0)")
        for v in self.a_v:
            if not (V_MIN <= v <= v0) or v <= V_OFFSET:
                raise ValueError(f"dump set point {v:.3f} V outside [{V_MIN}, {v0}] V: refused")
        self.a_n_down = max(8, int(round(T_DOWN / T_STEP)))
        self.a_n_up = max(8, int(round(T_UP / T_STEP)))
        self.p.t_dump_down = T_DOWN
        self.p.t_dump_bottom = T_BOTTOM
        self.p.t_dump_up = T_UP
        self.p.dump_v0 = v0
        self.p.dump_v_offset = V_OFFSET
        print(f"[dumpdial] v0 {v0:.3f} V, dump set points {[round(v, 3) for v in self.a_v]} V, "
              f"{T_DOWN * 1e3:.0f}/{T_BOTTOM * 1e3:.0f}/{T_UP * 1e3:.0f} ms")

        # reads
        self.p.t_pci_pulse = 5.e-6
        self.p.t_read_gap = 20.e-6                  # far reads: end of one to the start of the next (25 us)
        self.p.N_far = N_FAR
        self.p.N_train = N_TRAIN
        self.p.t_step_train_mu = int64(30672)       # train step, start to start (fastest-loop read spacing, 8 ns grid)
        self.p.t_read_after_raman = 0.1e-6          # Raman pulse end -> read (the maps' 0.1 us)
        self.p.t_detuning_switch_margin = 25.e-6    # on top of the calibrated beat lock settle (user)
        self.p.t_bg_far_switch_margin = 1.e-3       # background: midpoint -> far, no atoms, settled fully
        self.p.t_slack_before_switch = 30.e-6       # RTIO slack after a blocking read, before the DAC/DDS writes
        self.p.t_atoms_gone = 8.e-3

        # hold (after the dump)
        self.p.t_hold_post_evap = T_HOLD
        self.p.t_hold_plain = T_HOLD - self.p.t_tweezer_paint_rampdown1
        if self.p.t_hold_plain < 0.:
            raise ValueError("hold shorter than the painting ramp")

        # Raman train
        self.p.frac_pi_train = FRAC_PI_TRAIN
        self.p.t_raman_train_pulse = FRAC_PI_TRAIN * self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        t_to_sample = (self.p.t_raman_train_pulse + self.p.t_read_after_raman + self.p.t_pci_pulse
                       + self.p.t_integrator_gate_delay + self.p.t_integrator_gate_extra + self.p.t_integrator_settle)
        if t_to_sample + 10.e-6 > self.p.t_step_train_mu * 1.e-9:
            raise ValueError(f"train pulse {self.p.t_raman_train_pulse * 1e6:.2f} us + read leaves under 10 us "
                             f"of slack in a {self.p.t_step_train_mu / 1e3:.3f} us step")

        # background: tweezer back on at the evaporation end point
        self.p.bg_trap_on = BG_TRAP_ON
        self.p.t_bg_pid1_ramp = 20.e-3                       # 0 -> PID1 evap-1 end (0.16 V)
        self.p.t_bg_pid2_ramp = 20.e-3                       # PID2 from the library's evap-2 start to its end
        self.p.v_pd2_bg_trap_start = float(tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_rampdown_end)
                                           * self.p.fraction_hf_tweezer_evap2_start)
        self.p.t_bg_trap_window = self.p.t_bg_pid1_ramp + self.p.t_bg_pid2_ramp + 50.e-3   # fixed, both settings

        # scan: the dump arm; repeats written into the values (N_repeats = 1)
        self.arm_i = 0
        self.p.dump_arm = 0.
        self.xvar('dump_arm', np.repeat(np.arange(len(DUMP_FRACS), dtype=float), N_REP))
        self.p.N_repeats = 1

        for det in (self.p.frequency_detuned_imaging_hf_far, self.p.frequency_detuned_hf_midpoint):
            self.check_beatlock_reachable(det)

        # data
        self.data.apd_far = self.data.add_data_container(self.p.N_far)
        self.data.apd_train = self.data.add_data_container(self.p.N_train)
        self.data.apd_far_empty = self.data.add_data_container(self.p.N_far)
        self.data.apd_train_empty = self.data.add_data_container(self.p.N_train)
        self.data.apd_dark = self.data.add_data_container(1)
        self.data.dump_applied = self.data.add_data_container(3)          # [arm, v_dump, v0]
        self.data.t_wait_to_mid = self.data.add_data_container(2)
        self.data.t_wait_to_far_bg = self.data.add_data_container(1)
        self.data.t_switch_total = self.data.add_data_container(2)
        self.data.imaging_servo_frac_err = self.data.add_data_container(1)
        self.data.servo_n_iter = self.data.add_data_container(1)
        self.data.servo_t_integration = self.data.add_data_container(1)
        self.data.paint_v_at_reads = self.data.add_data_container(1)
        self.data.pd_tweezer_atoms = self.data.add_data_container(2)
        self.data.pd_tweezer_bg = self.data.add_data_container(2)

        self.finish_prepare(shuffle=True)

    def check_beatlock_reachable(self, det):
        """Refuse a detuning the beat lock cannot be set to, before a run id is
        used (as apd_total_n_far_detuned.py)."""
        N = self.imaging._N_beatref_mult
        f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
        print(f"[dumpdial] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")
        if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
            raise ValueError(f"detuning {det / 1e6:.1f} MHz gives a beat offset of "
                             f"{f_off / 1e9:.3f} GHz (outside the lock's minimum / the "
                             f"400 MHz reference)")

    @kernel
    def dump_ramp(self, t, v_a, v_b, n):
        self.tweezer.adiabatic_ramp(t=t, v_start=v_a, v_end=v_b, n_steps=n, paint=True,
                                    v_awg_am_max=self.tweezer.paint_amp_dac.v,
                                    keep_trap_frequency_constant=False, low_power=True, v_offset=V_OFFSET)

    @kernel
    def dump_cycle(self):
        """v0 -> v_dump, bottom, back to v0 (arm 0: v0 -> v0 on the same timeline)."""
        v = self.a_v[self.arm_i]
        self.dump_ramp(self.p.t_dump_down, self.v0, v, self.a_n_down)
        delay(self.p.t_dump_bottom)
        self.dump_ramp(self.p.t_dump_up, v, self.v0, self.a_n_up)

    @kernel
    def far_reads(self, container):
        step = self.core.seconds_to_mu(self.p.t_pci_pulse + self.p.t_read_gap)
        t = now_mu()
        for i in range(self.p.N_far):
            self.integrated_imaging_pulse(container, t=self.p.t_pci_pulse, idx=i)
            t += step
            at_mu(t)

    @kernel
    def train_reads(self, container):
        t = now_mu()
        for k in range(self.p.N_train):
            at_mu(t)
            self.raman.pulse(self.p.t_raman_train_pulse)
            delay(self.p.t_read_after_raman)
            self.integrated_imaging_pulse(container, t=self.p.t_pci_pulse, idx=k)
            t += self.p.t_step_train_mu
        at_mu(t)

    @kernel
    def switch_to_mid(self, v_servo, idx):
        delay(self.p.t_slack_before_switch)
        t0 = now_mu()
        self.imaging.set_power(v_servo)
        t_wait = self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint,
                                            self.p.t_detuning_switch_margin)
        self.data.t_wait_to_mid.put_data(t_wait, idx)
        self.data.t_switch_total.put_data(self.core.mu_to_seconds(now_mu() - t0), idx)

    @kernel
    def record_tweezer_pds(self, container):
        pd1, pd2 = self.tweezer.read_pds()
        delay(50.e-6)
        container.put_data(pd1, 0)
        container.put_data(pd2, 1)

    @kernel
    def scan_kernel(self):
        self.integrator.init()
        i = int(self.p.dump_arm)
        self.arm_i = i
        self.data.dump_applied.put_data(float(i), 0)
        self.data.dump_applied.put_data(self.a_v[i], 1)
        self.data.dump_applied.put_data(self.v0, 2)

        # 1. servo at the midpoint, no atoms
        self.core.break_realtime()
        self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint, 1.e-3)
        self.core.break_realtime()
        n_iter, frac_err, t_int = self.imaging.stabilize_lightshift(self.p.imaging_lightshift_servo_hz)
        self.core.break_realtime()
        v_servo = self.imaging.dac_pid.v
        self.data.imaging_servo_frac_err.put_data(frac_err)
        self.data.servo_n_iter.put_data(float(n_iter))
        self.data.servo_t_integration.put_data(t_int)
        self.core.break_realtime()

        # 2. far detuning and set point, seconds before the reads
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 1.e-3)
        self.imaging.set_power(self.p.amp_imaging_hf_far)

        # 3. atoms, the dump, then the hold
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.prepare_hf_tweezers()
        self.dump_cycle()
        delay(2.e-3)
        self.ramp_down_painting()                 # 45 ms
        delay(self.p.t_hold_plain)                # plain hold, total T_HOLD
        self.warmup_imaging()
        self.prep_raman()
        v_paint = self.tweezer.paint_amp_dac.v
        self.record_tweezer_pds(self.data.pd_tweezer_atoms)

        # 4. number read (all atoms in |1,-1>)
        self.far_reads(self.data.apd_far)

        # 5. back to the midpoint and the servo's set point
        self.switch_to_mid(v_servo, 0)

        # 6. contrast train
        self.train_reads(self.data.apd_train)

        # 7. background: same reads, no atoms
        delay(50.e-6)
        self.tweezer.off()
        delay(self.p.t_atoms_gone)
        t0 = now_mu()
        if self.p.bg_trap_on:
            self.tweezer.on(paint=True, v_awg_am=v_paint)
            self.tweezer.ramp(t=self.p.t_bg_pid1_ramp, v_start=0.,
                              v_end=self.p.v_pd_hf_tweezer_1064_rampdown_end,
                              paint=True, keep_trap_frequency_constant=False, v_awg_am_max=v_paint)
            self.tweezer.ramp(t=self.p.t_bg_pid2_ramp, v_start=self.p.v_pd2_bg_trap_start,
                              v_end=self.p.v_pd_hf_tweezer_1064_rampdown2_end,
                              paint=True, keep_trap_frequency_constant=False, v_awg_am_max=v_paint,
                              low_power=True)
        at_mu(t0 + self.core.seconds_to_mu(self.p.t_bg_trap_window))
        self.record_tweezer_pds(self.data.pd_tweezer_bg)

        self.imaging.set_power(self.p.amp_imaging_hf_far)
        t_wait_far = self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far,
                                                self.p.t_bg_far_switch_margin)
        self.data.t_wait_to_far_bg.put_data(t_wait_far)
        self.far_reads(self.data.apd_far_empty)
        self.switch_to_mid(v_servo, 1)
        self.train_reads(self.data.apd_train_empty)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)

        delay(50.e-6)
        self.ttl.raman_shutter.off()
        self.tweezer.off()
        self.imaging.off()
        self.raman.off()
        self.data.paint_v_at_reads.put_data(v_paint)
        delay(10.e-3)

    @kernel
    def cleanup_abort_kernel(self):
        """Base's safe state, then the imaging and Raman RF off (as FeedbackExpt)."""
        Base.cleanup_abort_kernel(self)
        try:
            self.core.break_realtime()
            self.raman.off()
            self.imaging.off()
        except:
            aprint("[dumpdial] cleanup_abort_kernel: switching the Raman / imaging RF off failed")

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
            self.imaging.off()
            self.raman.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
