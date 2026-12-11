from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base
import numpy as np
from kexp.calibrations import high_field_imaging_detuning
from kexp import Base, img_types, cameras, Adjust
from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2

from artiq.coredevice.shuttler import DCBias, DDS, Relay, Trigger, Config, shuttler_volt_to_mu

T32 = 1<<32

class mag_trap(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION, warmup_shots=0,
                      diagnostic_images=True,
                      mot_preload=True)


        # Adjust.__init__(self)
        
        # self.p.do_cubic_tweezer_ramp = 1
        # self.xvar('do_cubic_tweezer_ramp',[0,1])
        # self.p.t_imaging_pulse = 500.e-6
        # self.camera_params.exposure_time = self.p.t_imaging_pulse
        # self.camera_params.amp_imaging = 2.5

        self.p.t_tof = 13.e-6
        
        # self.xvar('beans',np.linspace(1,30.,30))

        self.xvar('t_tof',np.linspace(150.,1000.,7)*1.e-6)
        self.p.t_pulse = 1.e-6
        # self.p.t_pulse = 

        # self.xvar('dumy',[0]*3)

        self.p.t_tweezer_hold = 1.e-3



        # self.xvar('i_hf_lightsheet_evap1_current',np.linspace(192.,195.,9))
        # self.p.i_hf_lightsheet_evap1_current = 194.
        # self.p.t_hf_lightsheet_rampdown = 0.025
        # self.xvar('v_pd_hf_lightsheet_rampdown_end',np.linspace(0.4,1.4,10))

        # self.p.v_pd_hf_lightsheet_rampdown_end=0.25
        # self.p.i_magtrap_init = 95.
        # self.p.v_hf_tweezer_paint_amp_max = -4.95

        # self.p.hf_imaging_detuning = -617.e6 # 193.2
        self.p.imaging_state = 2.

        # self.xvar('v_pd_lightsheet_rampup_end', np.linspace(7.,9.9,9))

        # self.xvar('ramp_down_lightsheet',[0,1])
        self.p.ramp_down_lightsheet = 1
        # self.adjust('ramp_down_lightsheet',0,1,1,dtype=int)

        # self.p.v_pd_hf_tweezer_1064_ramp_end = 8.6

        # self.p.v_pd_hf_lightsheet_rampdown_end = 1.

        # self.xvar('t_tof',np.linspace(100.,700.,6)*1.e-6)

        # self.xvar('do_exponential_ramp',[0,1])

        # self.xvar('t_hf_lightsheet_rampdown', np.linspace(0.5, 1.1, 7))
        # self.p.t_hf_lightsheet_rampdown = 0.6
        # self.xvar('t_hf_tweezer_1064_ramp', np.linspace(0.05,0.15, 5))
        # self.p.t_hf_tweezer_1064_ramp = 0.125

        # self.xvar('i_hf_tweezer_load_current',np.linspace(190.,193.,21))
        # self.p.i_hf_tweezer_load_current = 192.7

        # self.xvar('v_hf_tweezer_paint_amp_max', np.linspace(-3., 4.99, 11))

        # self.adjust('v_hf_tweezer_paint_amp_max',-5.,5.)
        # self.adjust('t_tweezer_hold',0.,20.e-3,5.e-3)

        # self.xvar('t_lightsheet_rampdown3',np.linspace(0.,175.,11)*1.e-3)
        
        # self.adjust('t_tweezer_hold',0.,100.e-3)
        self.p.N_repeats = 1
        # self.xvar('beans',np.linspace(1,10,10))
        # self.p.t_mot_load = 1.
            
        # self.p.v_lightsheet_dump = 0.
        # self.adjust('v_lightsheet_dump',min_val=0.,max_val=1.)

        # self.p.t_lightsheet_dump = 0.
        # self.adjust('t_lightsheet_dump',min_val=0.,max_val=100.e-3)

        # self.p.v_pd_hf_lightsheet_rampdown2_end = 0.4
        # self.p.t_tweezer_hold = 300.e-3
        # self.p.v_hf_tweezer_paint_amp_max = 4.9
        # self.p.t_lightsheet_dump = 100.e-3

        Adjust.__init__(self)
        self.adjust('ramp_down_lightsheet',0,1,1,dtype=int)
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        # self.set_imaging_detuning(frequency_detuned=self.p.hf_imaging_detuning)
        self.set_high_field_imaging(i_outer=self.p.i_hf_tweezer_load_current)
        self.imaging.set_power(self.camera_params.amp_imaging)

        self.ry_980.set_power(2.)

        # self.switch_d2_2d(1)
        self.mot(self.p.t_mot_load)
        self.dds.push.off()
        self.cmot_d1(self.p.t_d1cmot)
        
        self.gm(self.p.t_gm)
        self.gm_ramp(self.p.t_gmramp)

        self.magtrap_and_load_lightsheet(do_magtrap_rampup=False)

        self.dac.yshim_current_control.linear_ramp(self.p.t_yshim_rampdown,self.p.v_yshim_current_magtrap,0.,n=500)

        self.outer_coil.on()
        self.outer_coil.set_voltage()
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_rampup,
                             i_start=0.,
                             i_end=self.p.i_hf_lightsheet_evap1_current)
        
        self.set_shims(0.,0.,0.)
        
        # lightsheet evap 1
        self.lightsheet.exponential_ramp(t=self.p.t_hf_lightsheet_rampdown,
                            v_start=self.p.v_pd_lightsheet_rampup_end,
                            v_end=self.p.v_pd_hf_lightsheet_rampdown_end)

        self.ry_980.on()
        
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                             i_start=self.p.i_hf_lightsheet_evap1_current,
                             i_end=self.p.i_hf_tweezer_load_current)
    
        self.tweezer.on()
            
        self.tweezer.exponential_ramp(t=self.p.t_hf_tweezer_1064_ramp,
                            v_start=0.,
                            v_end=self.p.v_pd_hf_tweezer_1064_ramp_end,
                            paint=True,keep_trap_frequency_constant=False,
                            tau=-self.p.t_hf_tweezer_1064_ramp/3)
        # self.diag.img_tweezer_load_x.trigger()      # diagnostic frames (no-op when off)
        # self.diag.img_tweezer_pickoff.trigger()

        # lightsheet ramp down (to off)
        self.ttl.pd_scope_trig.pulse(1.e-6)

        # if self.p.t_lightsheet_rampdown3 > 10.e-3:
        if (self.p.ramp_down_lightsheet == 1) and (self.p.t_lightsheet_rampdown3 > 10.e-3):
            self.lightsheet.exponential_ramp(t=self.p.t_lightsheet_rampdown3,
                                             v_end=self.p.v_pd_hf_lightsheet_rampdown2_end
            )

        self.diag.img_tweezer_load_x.trigger()

        # self.tweezer.ramp(t=self.p.t_hf_tweezer_1064_ramp,
        #                     v_start=self.p.v_pd_hf_tweezer_1064_ramp_end,
        #                     v_end=self.p.v_pd_hf_tweezer_1064_rampdown_end,
        #                     paint=True,keep_trap_frequency_constant=False,
        #                     cubic_ramp=False)
        

        # self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
        #                     #  i_start=self.p.i_hf_tweezer_evap1_current,
        #                         i_end=self.p.i_hf_tweezer_evap2_current)
        
        
        # self.tweezer.ramp(t=self.p.t_hf_tweezer_1064_rampdown2,
        #                 v_start=self.p.v_pd_hf_tweezer_1064_rampdown_end,
        #                 v_end=self.p.v_pd_hf_tweezer_1064_rampdown2_end,
        #                 paint=True,keep_trap_frequency_constant=True)

        # self.tweezer.ramp(t=self.p.t_hf_tweezer_1064_rampdown3,
        #                     v_start=tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_rampdown2_end),
        #                     v_end=self.p.v_pd_hf_tweezer_1064_rampdown3_end,jave
        #                     paint=True,keep_trap_frequency_constant=True,low_power=True)
        delay(self.p.t_tweezer_hold)
        self.lightsheet.off()


        

        # self.init_raman_beams_nf(frequency_transition=self.p.frequency_raman_transition_nf_1m1_20 - 10.e6,
        #                          fraction_power=1.0)
        # delay(1.e-3)
        # self.raman_nf.pulse(self.p.t_raman_pulse)
        # self.ry_405.pulse(self.p.t_pulse)
        # delay(1.e-3)
        
        self.tweezer.off()
        delay(10.e-3)
        self.ry_980.off()

        delay(self.p.t_tof)
        
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel(setup_slm=False)
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()
        self.mot_observe()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
