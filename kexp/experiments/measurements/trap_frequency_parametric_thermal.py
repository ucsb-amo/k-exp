from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base, img_types, cameras
import numpy as np
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2
from kexp.calibrations.imaging import high_field_imaging_detuning
from artiq.coredevice.sampler import Sampler
from artiq.language import now_mu

class trap_frequency(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION)
        
        self.p.t_tof = 1500.e-6

        # self.p.v_pd_hf_tweezer_squeeze_power = 3.94

        # self.xvar('t_tweezer_mod',np.linspace(1.,5.,10)*1.e-3)
        self.p.t_tweezer_mod = 100.e-3

        # self.p.v_pd_tweezer_1064_ramp_end = 4.

        # self.xvar('v_pd_tweezer_1064_ramp_end',np.linspace(2.,8.7,8))
        # self.p.v_pd_hf_tweezer_squeeze_power = 0.444
        # self.xvar('v_pd_hf_tweezer_squeeze_power',np.linspace(0.22,0.45,5))
        self.xvar('f_tweezer_mod',np.linspace(0.59,0.85,7)*1.e3) # use awg to position modulate second aod
        # self.p.f_tweezer_mod = 500.
        # self.p.f_tweezer_mod = 3.6e3

        # self.p.x_tweezer_mod_amp = .1e-6 # ~51kHz mod depth on AOD tone (2025-05-15)
        self.p.x_tweezer_mod_amp = .1e-6 * (1.380 / 1.620) # 85.2 nm, same tone excursion as before the new map (X_PER_F 1.620e-11 -> 1.380e-11, #101333-101338), 2026-12-01
        # self.trap = self.tweezer.add_tweezer(frequency=75.e6, amplitude=0.18)
        self.p.amp_imaging = .2
        self.p.N_repeats = 1
        self.p.t_mot_load = 1.

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        self.tweezer.linear_amplitude_ramp(t_mod=self.p.t_tweezer_mod,
                            x_mod=self.p.x_tweezer_mod_amp,
                            f_mod=self.p.f_tweezer_mod,
                            tweezer_idx=0,
                            trigger=False)
        delay(100.e-3)
        
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.imaging.set_power(self.p.amp_imaging)

        # don't quite evap to BEC
        self.prepare_hf_tweezers(do_tweezer_evap_2=False,
                                squeeze=False,
                                ramp_down_painting=False)

        self.tweezer.trigger()
        delay(self.p.t_tweezer_mod)
        self.tweezer.off()
        # delay()

        delay(self.p.t_tof)
        self.abs_image()

        self.outer_coil.off()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)