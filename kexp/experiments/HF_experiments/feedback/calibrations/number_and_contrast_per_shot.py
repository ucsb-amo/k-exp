from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.util.artiq.async_print import aprint
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2
import numpy as np
from numpy import int64

N_SHOTS = 80            # repeats of the one setting (~4.6 s/shot: ~6-7 min + 3 warm-ups)
T_HOLD = 0.300          # s after evaporation, painting ramp-off included (as lightshift_ramsey_apd_servo.py)
N_FAR = 5               # far-detuned number reads per shot
N_TRAIN = 20            # resonant Raman pulses in the contrast train, one midpoint read after each
FRAC_PI_TRAIN = 1.0     # pulse area per train step, in units of pi (the model's coherent area; see below)
BG_TRAP_ON = 1          # 1: tweezer back on at the evaporation end point for the background reads; 0: off


class number_and_contrast_per_shot(EnvExperiment, Base):
    """Per shot: a far-detuned APD atom-number read, then a train of resonant
    Raman pulses with one midpoint APD read after each (to fit the APD contrast
    of that shot), then the same reads with no atoms for background
    subtraction (user request 2026-11-23).

    Per shot, in order:
      1. no atoms: detuning to the HF midpoint (1 ms wait), then the imaging
         servo at p.imaging_lightshift_servo_hz (a set point, not a light
         shift), as the feedback runs. Its set point -> data.imaging_servo_setpoint
         (written by the servo) and is kept for step 5.
      2. detuning to p.frequency_detuned_imaging_hf_far (midpoint - 1.5 GHz), PID
         set point p.amp_imaging_hf_far; both set seconds before the reads.
      3. SLM phase spot, prepare_hf_tweezers(), 2 ms, painting ramp-off (45 ms),
         plain hold to T_HOLD, warmup_imaging(), prep_raman().
      4. N_FAR reads of 5 us, 25 us start to start -> data.apd_far.
      5. set point back to the servo's value, then step_detuning to the
         midpoint (calibrated beat lock settle + 25 us margin); the time
         waited -> data.t_wait_to_mid[0].
      6. N_TRAIN steps 30.672 us start to start: Raman pulse, 0.1 us, 5 us
         midpoint read -> data.apd_train.
      7. tweezer off, t_atoms_gone, (BG_TRAP_ON) tweezer back on at the
         evaporation end point, then the same reads with no atoms:
         far -> data.apd_far_empty, midpoint train (Raman pulses included)
         -> data.apd_train_empty, one dark read -> data.apd_dark; tweezer off.

    Analysis: C:/lab/skynet_log/outputs/2026-11-23_22-02_apd_total_n/contrast_per_shot.py <run id>.

    End state: tweezer, imaging and Raman RF off in the kernel; cleanup_scan_kernel
    (after every shot and after an RTIOUnderflow) closes the Raman shutter, resets
    the coils, turns the 1064 and the imaging and Raman RF off. Any other exception:
    cleanup_abort_kernel (Base's safe state plus imaging and Raman RF off), then
    run()'s handler resets the coils and turns the tweezer, imaging, Raman RF and
    the Raman shutter off before re-raising.
    """
    # Audit notes (2026-11-23, written offline; never run when this was written):
    #  Templates: apd_total_n_far_detuned.py (96808: far read loop, run() handler, beat lock check),
    #  calibration/lightshift_apd/lightshift_ramsey_apd_servo.py (servo call pattern, hold, warmup_imaging,
    #  prep_raman), the organizer's APD maps apd_map30_hold300_tpi.py / apd_repeat_reads21_hold400.py
    #  (read 0.1 us after the Raman pulse end, reads 30.672 us start to start, integrator settle 2 us from
    #  the feedback params, 8 ms t_atoms_gone, dark read).
    #  Hardware: imaging DDS + PID set point + beat ref DDS + beat lock feed-forward DAC; Raman DDS pair and
    #  shutter; tweezer AWG / PID1 / PID2 / painting DAC (library evaporation, then a short re-enable to the
    #  evaporation end point with no atoms, PID1 0.16 V and PID2 0.85 V, the same levels as every shot);
    #  coils as prepare_hf_tweezers; SLM phase spot; APD stage IN (cameras.apd); no camera frames.
    #
    #  Pulse area (FRAC_PI_TRAIN = 1): chosen with the feedback read model (kexp.base.feedback
    #  generate_posterior: Raman rotation by -Omega * (t - t_raman_pulse_offset) about x, then a read z
    #  rotation by read_alpha_lightshift - read_twist_per_sz * S_z, then S_x, S_y x back_action_coherence),
    #  at the feedback params (t_pi 9.247 us, alpha 0.738 rad, twist 0.78, C 0.8445). From |1,-1> (S_z = +1):
    #    pi/4: S_z only spans -0.34 .. +0.71 within 16-21 reads; the fitted contrast moves -26 % if C is
    #          0.75 instead of 0.8445, -8 % for alpha +10 %, -27 % with the twist off;
    #    pi/2: -0.62 .. +0.54; C 0.75 -> -29 %, alpha +10 % -> -4 %;
    #    3pi/4: -0.71 .. +0.63; C 0.75 -> -23 %, area +3 % -> -10 %;
    #    pi:   S_z = -1, +1, -1, ... exactly (a pi rotation maps z to -z; the read z rotation and the
    #          transverse loss act on a zero transverse part), so the contrast fit does not depend on alpha,
    #          the twist, C, the read light shift at the servo power, or the midpoint fraction (the remap
    #          term vanishes at S_z = +/-1); area +3 % -> -2 %. Also 4x the spread of model levels (SD of
    #          the photon fraction 0.50 vs 0.12 at pi/4).
    #  Below pi the read rotation (0.74-1.24 rad a read, the 30 kHz servo set point gave 39.6 kHz in 96802)
    #  keeps the Bloch vector near the z axis, and the fringe is never sampled in full. So pi it is; the pulse
    #  length is a param (parked xvar below) for a person who wants the partial-area trains.
    #  The programmed pulse is FRAC_PI_TRAIN * t_raman_pi_pulse + t_raman_pulse_offset (127 ns turn-on), so
    #  the coherent area is FRAC_PI_TRAIN * pi in the feedback model's convention.
    #
    #  Far read and the train: the far reads come with all atoms in |1,-1>, before any Raman pulse, so their
    #  light shift does not enter the train; their scattering can heat or lose atoms (96808 at -1 GHz: no
    #  loss resolved over 10 reads; here 5 reads at -1.5 GHz).
    #  Raman phase: prep_raman() (phase_mode 1) ends with raman.set_phase(t_phase_origin_mu=now_mu());
    #  raman.pulse() only switches the RF switch DDS, and nothing writes the Raman DDS pair between the
    #  pulses, so the train is phase continuous (on resonance the drive phase in the atom frame is constant).
    #  The empty train keeps the Raman pulses: no atoms, so the Raman light should not reach the APD, but the
    #  timing, the RF switching and any pickup into the integrator window (which opens ~0.6 us before the
    #  read, i.e. during the pulse end, as in the feedback runs and the maps) are then the same as the atom
    #  train and are subtracted with it.
    #  Set point at the switch: set_power is issued just before step_detuning (the same Zotino bus as the
    #  feed-forward DAC; going back on the timeline into step_detuning's writes could collide). The PID
    #  settles in ~20 us (96810); the beat lock wait (~0.36 ms for 1.5 GHz) dominates. data.t_switch_total
    #  records the time from the set point change to the first Raman pulse.

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      save_on_underflow=True,
                      warmup_shots=3)

        # servo (expt_params_feedback: imaging_lightshift_servo_hz 30 kHz, frac_err_threshold_imaging_pid 0.02)
        if not (self.p.imaging_lightshift_servo_hz > 0.):
            raise ValueError("imaging_lightshift_servo_hz must be > 0: this run uses the servo's set point")
        self.p.lightshift_slope_factor_applied = self.imaging.lightshift_slope_factor   # record of what Base set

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

        # hold
        self.p.t_hold_post_evap = T_HOLD
        self.p.t_hold_plain = T_HOLD - self.p.t_tweezer_paint_rampdown1
        if self.p.t_hold_plain < 0.:
            raise ValueError("hold shorter than the painting ramp")

        # Raman train
        self.p.frac_pi_train = FRAC_PI_TRAIN
        self.p.t_raman_train_pulse = FRAC_PI_TRAIN * self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        # step start -> the read's sample (blocking): pulse, 0.1 us, read, gate delay + extra, settle; then
        # >= 10 us of CPU time to the next step's first event (the maps had ~22 us, the fastest loop less)
        t_to_sample = (self.p.t_raman_train_pulse + self.p.t_read_after_raman + self.p.t_pci_pulse
                       + self.p.t_integrator_gate_delay + self.p.t_integrator_gate_extra + self.p.t_integrator_settle)
        if t_to_sample + 10.e-6 > self.p.t_step_train_mu * 1.e-9:
            raise ValueError(f"train pulse {self.p.t_raman_train_pulse * 1e6:.2f} us + read leaves under 10 us "
                             f"of slack in a {self.p.t_step_train_mu / 1e3:.3f} us step")
        # self.xvar('t_raman_train_pulse', self.p.t_raman_pi_pulse * np.array([0.25, 0.5, 0.75, 1.]) + self.p.t_raman_pulse_offset)

        # background: tweezer back on at the evaporation end point
        self.p.bg_trap_on = BG_TRAP_ON
        self.p.t_bg_pid1_ramp = 20.e-3                       # 0 -> PID1 evap-1 end (0.16 V)
        self.p.t_bg_pid2_ramp = 20.e-3                       # PID2 from the library's evap-2 start to its end
        self.p.v_pd2_bg_trap_start = float(tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_rampdown_end)
                                           * self.p.fraction_hf_tweezer_evap2_start)
        self.p.t_bg_trap_window = self.p.t_bg_pid1_ramp + self.p.t_bg_pid2_ramp + 50.e-3   # fixed, both settings
        if self.p.t_bg_trap_window < self.p.t_bg_pid1_ramp + self.p.t_bg_pid2_ramp + 1.e-3:
            raise ValueError("background trap window shorter than the re-enable sequence")

        # scan: one setting, N_SHOTS shots in time order (nothing physical is scanned)
        self.xvar('shot_index', np.arange(N_SHOTS, dtype=float))
        self.p.N_repeats = 1

        for det in (self.p.frequency_detuned_imaging_hf_far, self.p.frequency_detuned_hf_midpoint):
            self.check_beatlock_reachable(det)

        # data
        self.data.apd_far = self.data.add_data_container(self.p.N_far)
        self.data.apd_train = self.data.add_data_container(self.p.N_train)
        self.data.apd_far_empty = self.data.add_data_container(self.p.N_far)
        self.data.apd_train_empty = self.data.add_data_container(self.p.N_train)
        self.data.apd_dark = self.data.add_data_container(1)
        # step_detuning waits (s): [0] atoms far -> midpoint, [1] background far -> midpoint
        self.data.t_wait_to_mid = self.data.add_data_container(2)
        self.data.t_wait_to_far_bg = self.data.add_data_container(1)      # background midpoint -> far
        self.data.t_switch_total = self.data.add_data_container(2)        # set point change -> first train pulse
        # servo record (the set point itself is data.imaging_servo_setpoint, written by the servo)
        self.data.imaging_servo_frac_err = self.data.add_data_container(1)
        self.data.servo_n_iter = self.data.add_data_container(1)
        self.data.servo_t_integration = self.data.add_data_container(1)
        # tweezer state: painting DAC at the atom reads; (PID1 PD, PID2 PD) at the atom and background reads
        self.data.paint_v_at_reads = self.data.add_data_container(1)
        self.data.pd_tweezer_atoms = self.data.add_data_container(2)
        self.data.pd_tweezer_bg = self.data.add_data_container(2)

        self.finish_prepare(shuffle=False)

    def check_beatlock_reachable(self, det):
        """Refuse a detuning the beat lock cannot be set to, before a run id is
        used (as apd_total_n_far_detuned.py)."""
        N = self.imaging._N_beatref_mult
        f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
        print(f"[number+contrast] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")
        if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
            raise ValueError(f"detuning {det / 1e6:.1f} MHz gives a beat offset of "
                             f"{f_off / 1e9:.3f} GHz (outside the lock's minimum / the "
                             f"400 MHz reference)")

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
        """Set point back to the servo's value, then the detuning to the
        midpoint with the calibrated settle + margin; records the waits."""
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

        # 1. servo at the midpoint, no atoms (as lightshift_ramsey_apd_servo.py)
        self.core.break_realtime()
        self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint, 1.e-3)
        self.core.break_realtime()
        n_iter, frac_err, t_int = self.imaging.stabilize_lightshift(self.p.imaging_lightshift_servo_hz)
        self.core.break_realtime()
        v_servo = self.imaging.dac_pid.v          # the set point the servo left (= data.imaging_servo_setpoint)
        self.data.imaging_servo_frac_err.put_data(frac_err)
        self.data.servo_n_iter.put_data(float(n_iter))
        self.data.servo_t_integration.put_data(t_int)
        self.core.break_realtime()

        # 2. far detuning and set point, seconds before the reads
        self.imaging.step_detuning(self.p.frequency_detuned_imaging_hf_far, 1.e-3)
        self.imaging.set_power(self.p.amp_imaging_hf_far)

        # 3. atoms (SLM after the servo, so its light is not the mask's first use)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)
        self.prepare_hf_tweezers()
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
            aprint("[number+contrast] cleanup_abort_kernel: switching the Raman / imaging RF off failed")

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
