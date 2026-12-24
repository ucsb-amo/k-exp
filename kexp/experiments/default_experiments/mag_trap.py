from artiq.experiment import *
from artiq.experiment import delay
from kexp import Base, img_types, cameras, aprint, Adjust
import numpy as np
from kexp.calibrations import high_field_imaging_detuning

from artiq.coredevice.shuttler import DCBias, DDS, Relay, Trigger, Config, shuttler_volt_to_mu

# T32 = 1<<32

class mag_trap(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
        camera_select=cameras.xy_basler,
        save_data=True,imaging_type=img_types.ABSORPTION,
        diagnostic_images=True)

        self.p.t_tof = 10.e-3
        # self.xvar('t_tof',np.linspace(5.,10.,10)*1.e-3)
    

        # self.xvar('i_magtrap_init',np.linspace(40.,100.,20))
        # self.p.i_magtrap_init = 45.
        
        # self.xvar('t_cooler_flash_imaging', np.linspace(0.,50.,8)*1.e-6)

        self.xvar('v_xshim_current_magtrap',np.linspace(0.5,2.5,8))
        # rent_magtrap',np.linspace(0.,4.,8))
        # self.xvar('v_yshim_current_magtrap',np.linspace(0.,4.,8))
        

        # self.p.t_magtrap_hold = 0.15 
        # self.p.t_magtrap_hold = 1.9
        self.p.t_magtrap_hold = 1.

        self.p.N_repeats = 2
        # self.p.t_mot_load = 0.5

        self.p.imaging_state = 2.

        Adjust.__init__(self)
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):

        self.imaging.set_power(self.camera_params.amp_imaging)

        self.mot(self.p.t_mot_load)
        self.dds.push.off()
        self.cmot_d1(self.p.t_d1cmot * s)
        
        self.ttl.pd_scope_trig.pulse(1.e-8)
        self.gm(self.p.t_gm * s)
        self.gm_ramp(self.p.t_gmramp)
        # self.ttl.pd_scope_trig.pulse(1.e-6)
        self.magtrap_and_load_lightsheet(do_lightsheet_ramp=False,
                                        do_magtrap_rampup=False,
                                        do_magtrap_hold=False,
                                        do_magtrap_rampdown=False)
        delay(self.p.t_magtrap_hold)
        # self.ttl.pd_scope_trig.pulse(1.e-6)
        self.inner_coil.snap_off()
        
        delay(self.p.t_tof)
        self.flash_repump()
        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel(setup_awg=False)
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        self.scan()
        self.mot_observe()

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
