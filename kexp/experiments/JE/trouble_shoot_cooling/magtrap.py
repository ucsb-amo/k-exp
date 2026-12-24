from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base
import numpy as np
from kexp.calibrations import high_field_imaging_detuning
from kexp import Base, img_types, cameras
from artiq.coredevice.shuttler import DCBias, DDS, Relay, Trigger, Config, shuttler_volt_to_mu

T32 = 1<<32

class mag_trap(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,
                      camera_select=cameras.xy_basler,
                      save_data=True)

        self.p.N_repeats = 3
        # self.p.N_repeats = 3000

        self.p.t_tof = 10000.e-6
        self.xvar('t_tof',np.linspace(8,15.,10)*1.e-3)
        # self.xvar('v_zshim_current_magtrap', np.linspace(0.0,.5,10))
        
        # self.xvar('jeremy',np.linspace(1.,50.,100))
        # self.xvar('dumy',np.linspace(1.,100.,1000))

        # self.xvar('t_pump_to_F1',np.linspace(5.,100.,10)*1.e-6)
        # self.p.t_pump_to_F1 = 50.e-6

        # self.xvar('detune_push',np.linspace(-8.,2.,20))
        # self.p.detune_push = -3.
        # self.p.amp_push = 0.188

        # self.xvar('v_2d_mot_current',np.linspace(1.,4.,20)) 
        # self.p.v_2d_mot_current = 2.4

        # self.xvar('detune_d2v_c_2dmot',np.linspace(-4.,0.,8))
        # self.xvar('detune_d2h_c_2dmot',np.linspace(-4.,0.,8))
        # self.xvar('detune_d2v_r_2dmot',np.linspace(-7.,-2.,8))
        # self.xvar('detune_d2h_r_2dmot',np.linspace(-9.,-3.,8))
        # self.p.detune_d2v_c_2dmot = -2.28
        # self.p.detune_d2v_r_2dmot = -2.71
        # self.p.detune_d2h_c_2dmot = -1.71
        # self.p.detune_d2h_r_2dmot = -5.

        # self.xvar('detune_d2_c_mot',np.linspace(-5.,-2.,8))
        
        # self.xvar('detune_d2_c_mot',np.linspace(-6.,-2.,8))
        # self.xvar('detune_d2_r_mot',np.linspace(-4.,-1.,13))
        # self.p.detune_d2_r_mot = -3.5
        # self.p.detune_d2_c_mot = -5.8
        
        # self.xvar('i_mot',np.linspace(13.,30.,20))
        # self.p.i_mot = 20.

        # self.xvar('v_zshim_current',np.linspace(0.1,0.4,9))
        # self.xvar('v_xshim_current',np.linspace(0.,5.,8))
        # self.xvar('v_yshim_current',np.linspace(0.0,4.5,8))
        # self.p.v_zshim_current = .25
        # self.p.v_xshim_current = 1.4
        # self.p.v_yshim_current = 1.3

        # self.xvar('detune_d2_r_d1cmot',np.linspace(-7.,-1.,15))
        # self.xvar('amp_d2_r_d1cmot',np.linspace(.01,.08,8))

        # self.xvar('detune_d1_c_d1cmot',np.linspace(0.,12.,8))
        # self.p.detune_d1_c_d1cmot = 9.
        # self.xvar('pfrac_d1_c_d1cmot',np.linspace(.6,.99,15))
        # self.p.pfrac_d1_c_d1cmot = .99

        # self.xvar('v_zshim_current_gm',np.linspace(0.7,0.9,8))
        # self.xvar('v_xshim_current_gm',np.linspace(0.1,0.6,8))
        # self.xvar('v_yshim_current_gm',np.linspace(0.8,1.5,10))
        self.p.v_xshim_current_gm = 0.4
        self.p.v_yshim_current_gm = 1.38
        # self.p.v_zshim_current_gm = 0.8

        # self.xvar('detune_gm', np.linspace(3.,13.,15))
        # self.p.detune_gm = 8.

        # self.xvar('pfrac_d1_c_gm',np.linspace(.7,.99,10))
        # self.xvar('pfrac_d1_r_gm',np.linspace(0.7,.99,8))
        self.p.pfrac_d1_c_gm = .75
        # self.p.pfrac_d1_r_gm = .99

        # self.p.pfrac_c_gmramp_end = 0.28
        # self.p.pfrac_r_gmramp_end = 0.33

        # self.xvar('v_zshim_current_magtrap',np.linspace(0.,1.,6))

        # self.xvar('t_gmramp',np.linspace(2.,15.,15)*1.e-3)

        # self.xvar('pfrac_c_gmramp_end',np.linspace(0.0,.3,8))
        # self.xvar('pfrac_r_gmramp_end',np.linspace(0.0,.8,8))
        self.p.pfrac_c_gmramp_end = 0.05
        self.p.pfrac_r_gmramp_end = 0.8
        
        # self.xvar('i_magtrap_init',np.linspace(65.,110.,8))
        self.p.i_magtrap_init = 91.

        # self.xvar('i_magtrap_ramp_end',np.linspace(50.,130.,15))
        self.p.i_magtrap_ramp_end = 80.

        # self.xvar('t_magtrap_ramp',np.linspace(0.02,0.4,8))
        self.p.t_magtrap_ramp = .2

        # self.xvar('v_zshim_current_magtrap',np.linspace(0.0,3.0,8))
        # self.xvar('v_xshim_current_magtrap',np.linspace(0.1,3.0,10))
        # self.xvar('v_yshim_current_magtrap',np.linspace(0.1,0.9,8))
        self.p.v_zshim_current_magtrap = 0.0
        self.p.v_xshim_current_magtrap = 0.74
        self.p.v_yshim_current_magtrap = 0.67

        # self.xvar('t_magtrap_delay',np.linspace(.5,2.,15)*1.e-3)
        # self.p.t_magtrap_delay = 5.e-3
        # self.p.t_shim_delay = .5e-3

        # self.xvar('t_magtrap_hold',np.linspace(1.,80.,8)*1.e-3)
        self.p.t_magtrap_hold = .15

        
        # self.p.t_mot_load = .5

        # self.xvar('amp_imaging',np.linspace(.05,1.75,15))
        # self.p.amp_imaging = .7
        self.p.imaging_state = 2.

        # self.camera_params.exposure_time = 50.e-6
        # self.p.t_imaging_pulse = self.camera_params.exposure_time

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        
        # self.imaging.set_power(power_control_parameter=self.p.amp_imaging)

        # self.load_2D_mot(self.p.t_2D_mot_load_delay)

        self.mot(self.p.t_mot_load)
        self.dds.push.off()
        self.cmot_d1(self.p.t_d1cmot * s)

        self.ttl.pd_scope_trig.pulse(1.e-6)

        self.gm(self.p.t_gm *s)
        self.gm_ramp(self.p.t_gmramp)

        self.magtrap_and_load_lightsheet(do_lightsheet_ramp=False,
                                        do_magtrap_rampup=False,
                                        do_magtrap_hold=False,
                                        do_magtrap_rampdown=False)
        delay(self.p.t_magtrap_hold)
        self.inner_coil.snap_off()

        delay(self.p.t_tof)
        self.flash_repump()
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel(init_shuttler=False,setup_awg=False)
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()
        self.mot_observe()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
