from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
import numpy as np

# The two imaging PID set points (V). AMP_LOW: the servo's set point in 96802 (0.257 +/- 0.005 V, 30 kHz LS
# target), standing in for the midpoint read power. AMP_HIGH: the far-detuned total-N read power, user 2026-11-23
# after run 96808 (light 0.668 V per 5 us read, no resolved loss over 10 reads).
AMP_LOW = 0.257
AMP_HIGH = 2.0
DF_FAR = -1.e9          # Hz from p.frequency_detuned_hf_midpoint, as apd_total_n_far_detuned


class imaging_pid_step_response(EnvExperiment, Base):
    """Response time of the imaging power lock (PID) to a set-point change,
    read on the APD with integrated pulses, no atoms (2026-11-23, user request;
    to run after apd_total_n_far_detuned).

    Why: the planned total-N + spin read steps the PID set point (and the beat
    lock) between the far-detuned total-N reads and the midpoint spin reads.
    The beat lock settle is calibrated (18 us + 213 us/GHz); the PID's is not:
    the servo code assumes t_apd_pid_settle = 1 ms, never measured.

    Per shot (APD stage in, SLM not set up, no atoms):
      1. start state: set point A (reset_pid), detuning D_A; hold t_pid_hold_before
      2. v_from: one t_win read at A (settled)
      3. light_on arm only: imaging on 20 us before the step and left on
      4. t0: [with_detuning arm: set_imaging_detuning(D_B), no wait] set_power(B), no PID reset
      5. v_step: one t_win read starting at t0 + t_after_step (light-off arm: a
         normal pulsed read; light-on arm: an integration window on the light
         that is already on, then the light off)
      6. v_to: one t_win read at t0 + t_late (settled B), then v_dark
    Response: (v_step - v_from) / (v_to - v_from) vs t_after_step.

    xvars:
      t_after_step   2 us .. 5 ms (the read window starts there)
      pid_step_dir   0: AMP_HIGH -> AMP_LOW (far -> midpoint, the planned order); 1: AMP_LOW -> AMP_HIGH
      pid_step_with_detuning  0: power only, detuning at the midpoint throughout;
                              1: detuning steps with the power (far <-> midpoint, far paired with AMP_HIGH)
      pid_step_light_on       0: light off across the step (as the planned sequence); 1: light on (does the loop
                                 need light to move?)
    Recorded per shot: the actual t_after_step (a read due before the set
    writes end goes right after them) and the power write's offset from t0.

    End state: imaging off in the kernel and in cleanup; no coils, no tweezer.
    """

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=3)

        self.p.amp_pid_low = AMP_LOW
        self.p.amp_pid_high = AMP_HIGH
        self.p.frequency_detuned_apd_far = self.p.frequency_detuned_hf_midpoint + DF_FAR
        self.check_beatlock_reachable(self.p.frequency_detuned_apd_far)
        self.check_beatlock_reachable(self.p.frequency_detuned_hf_midpoint)

        self.p.t_win_pid_step = 10.e-6          # read window
        self.p.t_pid_hold_before = 20.e-3       # settle at A (apd_v_per_t_vs_amp's t_pid_settle)
        self.p.t_late_pid_step = 20.e-3         # t0 -> settled-B read

        self.p.t_after_step = 2.e-6
        self.p.pid_step_dir = 0
        self.p.pid_step_with_detuning = 0
        self.p.pid_step_light_on = 0
        t_after = np.array([2., 5., 10., 20., 50., 100., 200., 500., 1000., 2000., 5000.]) * 1.e-6
        if np.max(t_after) + self.p.t_win_pid_step + 100.e-6 > self.p.t_late_pid_step:
            raise ValueError("t_after_step must end well before t_late_pid_step")
        self.xvar('t_after_step', t_after)
        self.xvar('pid_step_dir', np.array([0, 1]))
        self.xvar('pid_step_with_detuning', np.array([0, 1]))
        self.xvar('pid_step_light_on', np.array([0, 1]))
        self.p.N_repeats = 4

        self.data.v_from = self.data.add_data_container(1)
        self.data.v_step = self.data.add_data_container(1)
        self.data.v_to = self.data.add_data_container(1)
        self.data.v_dark = self.data.add_data_container(1)
        self.data.t_after_step_actual = self.data.add_data_container(1)
        self.data.t_power_write_offset = self.data.add_data_container(1)

        self.finish_prepare(shuffle=True)

    def check_beatlock_reachable(self, det):
        N = self.imaging._N_beatref_mult
        f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
        print(f"[pid step] detuning {det / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.4f} GHz")
        if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
            raise ValueError(f"detuning {det / 1e6:.1f} MHz gives a beat offset of "
                             f"{f_off / 1e9:.3f} GHz (outside the lock's minimum / the "
                             f"400 MHz reference)")

    @kernel
    def scan_kernel(self):
        self.integrator.init()
        self.core.break_realtime()

        amp_from = self.p.amp_pid_high
        amp_to = self.p.amp_pid_low
        det_from = self.p.frequency_detuned_apd_far
        det_to = self.p.frequency_detuned_hf_midpoint
        if self.p.pid_step_dir == 1:
            amp_from = self.p.amp_pid_low
            amp_to = self.p.amp_pid_high
            det_from = self.p.frequency_detuned_hf_midpoint
            det_to = self.p.frequency_detuned_apd_far
        if self.p.pid_step_with_detuning == 0:
            det_from = self.p.frequency_detuned_hf_midpoint
            det_to = self.p.frequency_detuned_hf_midpoint

        # start state, settled
        self.set_imaging_detuning(frequency_detuned=det_from)
        self.imaging.set_power(amp_from, reset_pid=True)
        delay(self.p.t_pid_hold_before)
        self.data.v_from.put_data(self.imaging.measure_integrated_v(self.p.t_win_pid_step, False))
        delay(1.e-3)

        if self.p.pid_step_light_on == 1:
            self.imaging.on()
            delay(20.e-6)

        # the step
        t0 = now_mu()
        if self.p.pid_step_with_detuning == 1:
            self.imaging.set_imaging_detuning(det_to)
        t_pw = now_mu()
        self.imaging.set_power(amp_to)
        self.data.t_power_write_offset.put_data(self.core.mu_to_seconds(t_pw - t0))

        t_read = t0 + self.core.seconds_to_mu(self.p.t_after_step)
        if t_read < now_mu():
            t_read = now_mu()
        at_mu(t_read)
        self.data.t_after_step_actual.put_data(self.core.mu_to_seconds(t_read - t0))
        if self.p.pid_step_light_on == 1:
            v = self.imaging.measure_integrated_v(self.p.t_win_pid_step, True)
            self.imaging.off()
        else:
            v = self.imaging.measure_integrated_v(self.p.t_win_pid_step, False)
        self.data.v_step.put_data(v)

        t_late = t0 + self.core.seconds_to_mu(self.p.t_late_pid_step)
        if t_late < now_mu():
            t_late = now_mu()
        at_mu(t_late)
        self.data.v_to.put_data(self.imaging.measure_integrated_v(self.p.t_win_pid_step, False))
        self.data.v_dark.put_data(self.imaging.measure_integrated_v(self.p.t_win_pid_step, True))
        delay(1.e-3)

    @kernel
    def run(self):
        self.init_kernel(setup_awg=False, setup_slm=False)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.imaging.off()
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
