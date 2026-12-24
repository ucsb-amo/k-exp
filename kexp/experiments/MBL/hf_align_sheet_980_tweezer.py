# Live loop to align the lightsheet, the 980 and the tweezer: successive shots show the atoms in
#   1 the lightsheet only (after its evaporation), 2 the 980 only, 3 the tweezer only (BEC), then 1 again.
# The terminal prints which trap each shot shows. Nothing is saved. The 405 is never on.
# Adjust panel:
#   show_trap         0 = step through 1, 2, 3; 1 / 2 / 3 = stay on that trap
#   load_980_direct   0 = tweezer BEC moved into the 980 by the slow ramp (as run 104905); 1 = lightsheet straight into the 980 (new, default)
#   t_tof             time of flight for all three traps, 20 us to 3 ms
#   v_ry_980_hold     980 set point, 0.15 to 2.2 V only
#   x_tweezer_offset  sideways tweezer move from 75.0 MHz, + = right on the Andor, 14.84 um/MHz (17.25 px/MHz); this run only
# All trap light goes off t_tof before the picture. Any exception: tweezer and 980 off, then re-raised.
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras
from kexp.calibrations.tweezer import X_PER_F_NCE

F_TONE_0 = 75.e6
X_MIN, X_MAX = -15.e-6, 6.e-6
NAMES = ('', 'LIGHTSHEET', '980', 'TWEEZER')


class hf_align_sheet_980_tweezer(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      save_data=False,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=0,
                      mot_preload=True)

        self.p.t_tof = 0.2e-3

        self.p.show_trap = 0
        self.p.load_980_direct = 1
        self.p.v_ry_980_hold = 2.0
        self.p.x_tweezer_offset = 0.
        self.p.frequency_tweezer_list = [F_TONE_0]

        self.p.t_ry_980_ramp = 500.e-3 # moves nearly all atoms into the 980 trap #104881, #104905
        self.p.n_ry_980_ramp_steps = 1000
        self.p.t_980_hold = 1.e-3
        self.p.t_980_direct_ramp = 0.19
        self.p.t_980_direct_hold = 50.e-3
        self.p.t_sheet_hold = 20.e-3

        self.p.trap = 1
        self.p.step_trap = 1
        self.xvar('step_trap', np.tile([1, 2, 3], 300))
        self.p.N_repeats = 1

        self.adjust('show_trap', 0, 3, 1, dtype=int)
        self.adjust('t_tof', min_val=20.e-6, max_val=3.e-3, step=50.e-6)
        self.adjust('load_980_direct', 0, 1, 1, dtype=int)
        self.adjust('v_ry_980_hold', min_val=0.15, max_val=2.2, step=0.1)
        self.adjust('x_tweezer_offset', min_val=X_MIN, max_val=X_MAX, step=1.e-6, unit='um')

        self._announce = False
        self.p.t_magtrap = 0.71916  # hold in the trap; the 1.52 s BEC has none (2026-12-24)
        self.finish_prepare(shuffle=False)
        self._announce = True

    def compute_new_derived(self):
        """Host, before every shot: which trap this shot shows, and the tweezer tone."""
        if not (0.15 <= float(self.p.v_ry_980_hold) <= 2.2):
            raise ValueError("980 set point must be 0.15 to 2.2 V")
        x = float(self.p.x_tweezer_offset)
        if not (X_MIN - 1.e-9 <= x <= X_MAX + 1.e-9):
            raise ValueError(f"x_tweezer_offset {x*1.e6:.1f} um is out of range")

        if np.ndim(self.p.step_trap) == 0:
            self.p.trap = int(self.p.show_trap) if int(self.p.show_trap) > 0 else int(self.p.step_trap)

        f = F_TONE_0 + x / X_PER_F_NCE
        if f != self.p.frequency_tweezer_list[0]:
            # as reset_trap_list_rpc for a scanned frequency_tweezer_list; reset_tweezers writes it to the AWG before the shot
            self.p.frequency_tweezer_list = [f]
            if self.tweezer.traps:
                self.tweezer.traps = []
                self.p.idx_tweezer = 0
                self.tweezer.add_tweezer_list()
                self.tweezer.save_trap_list()

        if self._announce:
            extra = f", 980 at {float(self.p.v_ry_980_hold):.2f} V" if self.p.trap == 2 else ''
            print(f"[align] this shot: {NAMES[self.p.trap]}{extra}; tweezer offset {x*1.e6:+.1f} um ({f/1.e6:.3f} MHz)")

    @kernel
    def prepare_lightsheet(self):
        """prepare_hf_tweezers up to the end of the lightsheet evaporation, at the tweezer-load field."""
        self.mot(self.p.t_mot_load)
        self.dds.push.off()
        self.cmot_d1(self.p.t_d1cmot * s)

        self.gm(self.p.t_gm * s)
        self.gm_ramp(self.p.t_gmramp)

        self.magtrap_and_load_lightsheet(do_magtrap_rampup=False)

        self.outer_coil.on()
        self.outer_coil.set_voltage()
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_rampup,
                             i_start=0.,
                             i_end=self.p.i_hf_lightsheet_evap1_current)

        self.set_shims(0.,0.,0.)

        self.lightsheet.exponential_ramp(t=self.p.t_hf_lightsheet_rampdown,
                             v_start=self.p.v_pd_lightsheet_rampup_end,
                             v_end=self.p.v_pd_hf_lightsheet_rampdown_end)

        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                             i_end=self.p.i_hf_tweezer_load_current)

    @kernel
    def ramp_980_up(self, t):
        # on at 0 V (integrator cleared just before), then ramped up
        self.ry_980.set_power(0.)
        self.ry_980.on(v_pd=0.)
        self.ry_980.ramp(t=t,
                         v_start=0.,
                         v_end=self.p.v_ry_980_hold,
                         n_steps=self.p.n_ry_980_ramp_steps,
                         cubic_ramp=True)

    @kernel
    def scan_kernel(self):
        if self.p.trap == 1:
            self.set_high_field_imaging(i_outer=self.p.i_hf_tweezer_load_current)
            self.imaging.set_power(self.camera_params.amp_imaging)
            self.prepare_lightsheet()
            delay(self.p.t_sheet_hold)

        elif self.p.trap == 2 and self.p.load_980_direct == 1:
            self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
            self.prepare_lightsheet()
            self.ramp_980_up(self.p.t_980_direct_ramp)
            self.lightsheet.exponential_ramp(t=self.p.t_lightsheet_rampdown3,
                                    v_start=self.p.v_pd_hf_lightsheet_rampdown_end,
                                    v_end=self.p.v_pd_lightsheet_rampdown3_end)
            self.lightsheet.off()
            self.dac.supply_current_2dmot.set(v=0.)
            self.outer_coil.ramp_supply(t=20.e-3,
                                 i_end=self.p.i_hf_raman)
            self.outer_coil.start_pid()
            delay(self.p.t_980_direct_hold)

        else:
            self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
            self.prepare_hf_tweezers(do_tweezer_evap_2=True)
            delay(self.p.t_tweezer_hold)
            if self.p.trap == 2:
                self.ramp_980_up(self.p.t_ry_980_ramp)
                delay(self.p.t_980_hold)

        self.lightsheet.off()
        self.tweezer.off()
        self.ry_980.off()

        delay(self.p.t_tof)

        self.abs_image()

    @kernel
    def run(self):
        self.init_kernel()
        self.load_2D_mot(self.p.t_2D_mot_load_delay)
        try:
            self.scan()
        except:
            self.core.break_realtime()
            self.tweezer.off()
            self.ry_980.off()
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath, restart_monitor=False)
