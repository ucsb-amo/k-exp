# Imaging light shift measured on the atoms by Ramsey, read out on the APD (dispersive, HF midpoint), with the imaging
# power set by the APD light-shift servo in every shot (wiki: Calibrations, "Light shift on the APD").
#
# Use it to check what light shift the servo's target actually gives at the atoms.
#   - Servo: imaging.stabilize_lightshift(p.frequency_lightshift_target) at the start of each shot, before the atoms
#     are prepared (no atoms there). The imaging power is not changed again in the shot: the 5 us pulse in the Ramsey
#     gap and the APD reads use the servo's power. In this DISPERSIVE run the conversion includes
#     factor_imaging_lightshift_dispersive_spot (Base; stored here as p.lightshift_slope_factor_applied).
#   - Atoms: HF tweezer BEC, then 2 ms, the 45 ms painting ramp-off and a plain hold to T_HOLD in total (300 ms
#     against the APD fold), then Raman pi/2, 5 us imaging pulse (or none), pi/2 with relative_phase 0 -> 2.5 pi.
#   - Readout: N_reads integrated APD reads at the HF midpoint right after the second pi/2 (first read 0.1 us after
#     it, reads 30.672 us apart), then no-atom and dark reads once the tweezer is off. Uncalibrated: the analysis
#     fits each fringe's high and low APD voltages.
#   - MEASURE_REFERENCE = True interleaves the no-light arm (with_imaging 0/1), so the light shift is measured
#     within the run. False: lit fringe only; the analysis takes the no-light fringe phase from an earlier run with
#     the same Raman settings (--ref-run), which assumes the Raman resonance has not moved since (about 0.1 rad,
#     i.e. 3 kHz, per kHz of resonance shift).
# Analysis: python -m kexp.analysis.calibrations.lightshift_apd.ramsey_apd RUN [--ref-run REF] --out <folder>
# Runs: 96802 (2026-11-23, with reference, before the spot factor): 39.6 +/- 2.1 kHz at a 30 kHz target.
# Uses t_raman_pi_pulse and frequency_raman_transition from ExptParams: keep them current.
from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
import numpy as np
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams

MEASURE_REFERENCE = False   # True: no-light arm in the same run (doubles the shots per phase)
T_HOLD = 0.300              # s after evaporation, painting ramp-off included (the 2 ms before it is not counted)
F_LS_TARGET = 30.e3         # Hz, the servo's target


class lightshift_ramsey_apd_servo(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self, camera_select=cameras.apd,
                      save_data=True,
                      imaging_type=img_types.DISPERSIVE,
                      expt_params=ExptParams(),
                      warmup_shots=20)

        # servo
        self.p.frequency_lightshift_target = F_LS_TARGET
        self.p.frac_err_threshold_imaging_pid = 0.02   # 2 %: 0.5 % is below the APD noise (run 96793)
        self.p.lightshift_slope_factor_applied = self.imaging.lightshift_slope_factor   # record of what Base set

        # hold
        self.p.t_hold_post_evap = T_HOLD
        self.p.t_hold_plain = T_HOLD - self.p.t_tweezer_paint_rampdown1
        if self.p.t_hold_plain < 0.:
            raise ValueError("hold shorter than the painting ramp")

        # Ramsey
        self.p.with_imaging = 1
        self.xvar('relative_phase', np.linspace(0., 2.5*np.pi, 21))
        if MEASURE_REFERENCE:
            self.xvar('with_imaging', np.array([0, 1]))
            self.p.N_repeats = 3
        else:
            self.p.N_repeats = 6
        self.p.t_ramsey = 5.e-6
        self.p.t_raman_pulse = self.p.t_raman_pi_pulse / 2

        # APD reads
        self.p.N_reads = 5
        self.p.t_pci_pulse = 5.e-6
        self.p.t_between_pulses_mu = 30672   # start to start, as the 30.7 us APD maps (8 ns grid)
        self.p.t_tweezer_hold = 20.e-3
        self.p.t_atoms_gone = 8.e-3
        self.p.t_tof = 20.e-6

        self.p.t_mot_load = 1.

        self.data.apd = self.data.add_data_container(self.p.N_reads)
        self.data.apd_empty = self.data.add_data_container(self.p.N_reads)
        self.data.apd_dark = self.data.add_data_container(1)
        # servo record (the set point itself is data.imaging_servo_setpoint, written by the servo)
        self.data.servo_n_iter = self.data.add_data_container(1)
        self.data.servo_frac_err = self.data.add_data_container(1)
        self.data.servo_t_integration = self.data.add_data_container(1)
        self.data.servo_v_readback = self.data.add_data_container(1)   # light - dark at the servo window, V
        self.data.servo_f_readback = self.data.add_data_container(1)   # the same through the slope and factor, Hz

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.integrator.init()

        # detuning first, waited out, then the servo (no atoms yet)
        self.core.break_realtime()
        self.imaging.step_detuning(self.p.frequency_detuned_hf_midpoint, 1.e-3)
        self.core.break_realtime()
        n_iter, frac_err, t_int = self.imaging.stabilize_lightshift(self.p.frequency_lightshift_target)
        self.core.break_realtime()
        v_dark = self.imaging.measure_integrated_v(t_int, True)
        v_sig = self.imaging.measure_integrated_v(t_int, False) - v_dark
        self.data.servo_n_iter.put_data(float(n_iter))
        self.data.servo_frac_err.put_data(frac_err)
        self.data.servo_t_integration.put_data(t_int)
        self.data.servo_v_readback.put_data(v_sig)
        self.data.servo_f_readback.put_data(self.imaging.v_to_lightshift(v_sig, t_int))
        self.core.break_realtime()

        # SLM phase spot every shot (all APD experiments); after the servo so its light is not the mask's first use
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask, dimension=self.p.dimension_slm_mask)

        self.prepare_hf_tweezers()
        delay(2.e-3)
        self.ramp_down_painting()          # 45 ms
        delay(self.p.t_hold_plain)         # plain hold, total T_HOLD
        self.warmup_imaging()
        self.prep_raman()

        self.raman.set(t_phase_origin_mu=now_mu())
        self.raman.pulse(self.p.t_raman_pulse)

        if self.p.with_imaging:
            self.imaging.on()
            delay(self.p.t_ramsey)
            self.imaging.off()
        else:
            delay(self.p.t_ramsey)

        self.raman.set(relative_phase=self.p.relative_phase)
        self.raman.pulse(self.p.t_raman_pulse)

        delay(1.e-7)
        t = now_mu()
        for i in range(self.p.N_reads):
            self.integrated_imaging_pulse(self.data.apd, t=self.p.t_pci_pulse, idx=i)
            t += self.p.t_between_pulses_mu
            at_mu(t)

        self.ttl.raman_shutter.off()
        delay(self.p.t_tweezer_hold)
        self.tweezer.off()
        delay(self.p.t_atoms_gone)

        t = now_mu()
        for i in range(self.p.N_reads):
            self.integrated_imaging_pulse(self.data.apd_empty, t=self.p.t_pci_pulse, idx=i)
            t += self.p.t_between_pulses_mu
            at_mu(t)
        delay(10.e-6)
        self.integrated_imaging_pulse(self.data.apd_dark, t=self.p.t_pci_pulse, idx=0, dark=True)

        delay(10.e-3)
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
