# HF tweezer BEC with the 980 light on: tweezer-trapped and 980-trapped atoms in the same shot, to align the 980 to the tweezer.
# 405 never on. The 980 comes up in 50 ms with the tweezer still on, is held 1 ms, and both are released together (as run 104874).
# Misaligned: two clouds. Aligned: one cloud at the tweezer. 980 at 0 V = tweezer cloud only.
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras, Adjust


class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=False,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                    #   diagnostic_images=True,
                      warmup_shots=0,
                      mot_preload=True)

        # self.p.t_mot_load = 1.0
        # self.p.v_pd_hf_tweezer_1064_rampdown2_end
        # self.p.t_tweezer_hold = 100.e-3
        # self.p.t_tweezer_hold = 900.e-3 #87461 (20 ms gave +20-40 % vs 100 ms), 2026-10-20
        # self.p.t_tof = 50.e-6
        self.p.t_tof = 0.2e-3
        # self.xvar('t_tof',np.linspace(1500.,4000.,7)*1.e-6)

        # 980 intensity set point: 0 V = off, otherwise only 0.15 to 2.2 V
        # self.p.v_ry_980_ramp_end = 1.5
        self.p.v_ry_980_ramp_end = 1.1
        # self.xvar('v_ry_980_ramp_end',np.array([0.,1.1,1.5,2.0]))
        # self.p.t_ry_980_ramp = 50.e-3
        self.p.t_ry_980_ramp = 500.e-3 # moves nearly all atoms into the 980 trap #104881
        self.p.n_ry_980_ramp_steps = 1000
        self.p.t_980_hold = 1.e-3

        # self.xvar('v_hf_tweezer_paint_amp_max',np.linspace(-2.,4.99,6))
        # self.xvar('v_pd_hf_tweezer_1064_rampdown2_end',np.linspace(0.2,2.0,6))
        # self.xvar('i_hf_lightsheet_evap2_current', np.linspace(192.7, 193.8, 7))
        # self.xvar('i_hf_tweezer_evap2_current', np.linspace(193.9, 195.8, 5))
        # self.p.t_hf_lightsheet_rampdown = 300.e-3
        # self.p.v_pd_hf_tweezer_1064_rampdown_end = 0.16
    
        # self.xvar('t_hf_tweezer_1064_rampdown2',np.linspace(0.1,0.7,10))
        # self.p.t_hf_tweezer_1064_rampdown2=0.3 
        # self.p.v_pd_hf_tweezer_1064_rampdown2_end = 0.9
        # self.p.v_hf_tweezer_paint_amp_max = 4.9

        # self.p.amp_imaging = self.camera_params.amp_imaging
        # self.p.amp_imaging = 1.5
        # self.camera_params.gain = 300.

        # self.p.t_tof = 2.e-3
        # self.p.t_tof = 5.e-6

        # self.p.t_imaging_pulse = 200.e-6
        # self.diag.img_apd_plane.exposure_time = self.p.t_imaging_pulse

        # self.data.apd = self.data.add_data_container(1)
        # self.xvar('t_tweezer_hold',np.linspace(0.,0.8,6))
        # self.p.N_repeats = 1
        self.p.N_repeats = 100
        # self.p.N_repeats = 5
        # self.xvar('beans',np.linspace(1,10,10))

        # self.p.amp_tweezer_list = [0.5]

        # self.p.t_tof = 3.e-3

        self.scanning()

        # self.adjust('phase_slm_mask',0.,3.*np.pi,0.1*np.pi)
        # self.adjust('amp_imaging',0.,3.,0.1)
        # self.adjust('t_imaging_pulse',10.e-6,500.e-6,10.e-6)
        # self.adjust('t_tof',5.e-6,2000.e-6,100.e-6)

        v = np.atleast_1d(self.p.v_ry_980_ramp_end)
        assert np.all((v == 0.) | ((v >= 0.15) & (v <= 2.2))), "980 set point must be 0 or 0.15 to 2.2 V"

        self.adjust('v_ry_980_ramp_end',min_val=0.,max_val=2.2,step=0.1)

        Adjust.__init__(self)
        self.finish_prepare(shuffle=False)


    def scanning(self):

        # self.p.v_hf_tweezer_paint_amp_max = 2.
        # self.p.v_pd_hf_tweezer_1064_rampdown2_end = 4.

        # self.xvar('v_pd_hf_tweezer_1064_rampdown2_end',np.linspace(0.3,2.,7))

        # self.xvar('v_hf_tweezer_paint_amp_max',np.linspace(2.0,4.9,7))
        # self.p.v_hf_tweezer_paint_amp_max = 3.25


        # self.xvar('t_tof',np.linspace(10.e-6,2000.e-6,5))
        # self.p.i_hf_tweezer_evap1_current= 193.75
        # self.xvar('i_hf_tweezer_evap1_current',np.linspace(192.,194.,9))
        

        # self.p.i_hf_lightsheet_evap1_current = 194.3
        # self.p.t_hf_lightsheet_rampdown = 1.3

        # self.xvar('v_pd_hf_tweezer_1064_rampdown_end',np.linspace(0.16,0.5,5))

        # self.xvar('do_compression',[0,1])
        # self.p.do_compression = 0
        pass

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        # self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask)
        # self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_midpoint)
        # self.imaging.set_power(self.p.amp_imaging)

        self.prepare_hf_tweezers(do_tweezer_evap_2=True)
        # self.prepare_hf_tweezers()
         
        delay(self.p.t_tweezer_hold)

        # 980 on at 0 V (integrator cleared just before), then ramped up with the tweezer still on
        if self.p.v_ry_980_ramp_end >= 0.15:
            self.ry_980.set_power(0.)
            self.ry_980.on(v_pd=0.)
            self.ry_980.ramp(t=self.p.t_ry_980_ramp,
                             v_start=0.,
                             v_end=self.p.v_ry_980_ramp_end,
                             n_steps=self.p.n_ry_980_ramp_steps,
                             cubic_ramp=True)
        else:
            delay(self.p.t_ry_980_ramp)
        delay(self.p.t_980_hold)

        self.tweezer.off()
        self.ry_980.off()

        delay(self.p.t_tof)

        self.ttl.pd_scope_trig3.pulse(1.e-6)

        # self.diag.img_apd_plane.trigger()
        self.ttl.apd_plane_camera.pulse(1.e-6)
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath, restart_monitor=False)

