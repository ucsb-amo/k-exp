"""FINE SCAN (USER 15:3x: "fine scan up to 3.5 MHz away from the main peak (on the higher eo side) to identify finer structure;
don't change the 405 EO or the field"). Window 401.5-405.5 MHz: from 0.5 MHz below the wide-test minimum (402, known
to ~1 MHz on its 2 MHz grid) to 3.5 MHz above it. Rule for "structure" (before data): any point or contiguous group
whose run-mean on/off differs from a 5-point running median by >= 3 SE (over runs) at >= 2 adjacent points; reported
with the number of points tested.
Organizer 2026-12-03 (USER 13:3x: 980 realigned; "keep searching until either you find it (then continue with
your original plan) or human intervention"). Switch-style search file written by make_sw_scan.py; code as
hf_bec_rydberg_scan.py's switches: xvar frequency_eo_980 = arange(401.5, 405.5, 0.05) MHz (outer) x xvar do_980_pulse in {0, 1}
(inner, so each EO point's on/off shots are adjacent in time),
the EO swept to that (real) frequency on every shot, the 405 on in every shot (amp 0.1, PD 0.4 V), 980 PD 2.8 V,
pulse (t_tweezer_hold) 500 ms, Andor absorption, 1 shot per (switch, EO) per run, shuffled.
PRE-REGISTERED (written before data): primary axis = EO setting. A13 count (4x4-binned clipped OD, 28 px box at BOX.json
minus 49 x per-shot annulus floor). Per run: 980-on shots / median of that run's 980-off (405 only) shots.
Line rule (980-on points, mean over runs): lowest EO point >= 5 robust units below the median of the 980-on points
outside +-0.3 MHz AND >= 2 of its 4 nearest EO points >= 2 units low. Broad 980 effect: mean(980 on)/mean(980 off),
SE over runs, >= 3 SE. Secondary (labelled): paired per-EO ratio on/off. Looks: blocks of 6 runs after runs 3 and 6;
blocks of 4 runs after runs 3 and 4; a null is declared only at a block's last run, with its measured sensitivity
(expected: no dip deeper than ~40 % of the 405-only N at 6 runs; shallower or narrower lines not excluded).
FAMILY: this is one block of a multi-block search; any flag is reported with the number of blocks searched so far and
is a search result only; it stops the queue and must be confirmed on new runs (+-0.6 MHz, paired on/off >= 3 SE)
before anything is called a finding. A pooled dip absent in either half of the runs is flagged as such.
Only lock-verified runs (wavemeter unlock detector; a missing read is fine, an off-target read is not) are pooled;
any unlock print stops the queue. A no-light arm is taken at least hourly and with every 405 recal; 405-only/no-light
is reported per block. Lines narrower than the (unmeasured) laser scatter are not excluded. Data before the 12-03 13:3x
980 realignment is a different alignment: not pooled with this.
"""
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel
from kexp import Base, img_types, cameras


class hf_bec(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,setup_camera=True,save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      warmup_shots=1)

        self.p.t_tof = 2300.e-6

        self.p.amp_dds_405 = 0.1
        self.p.do_405_pulse = 1
        self.p.do_980_pulse = 1

        # EO is the OUTER xvar and the 980 switch the inner one, so the on and off shots of each EO point are
        # adjacent in time (12-03 14:2x: with the switch outer, the shuffle left on/off in two time blocks).
        self.p.frequency_eo_980 = 403.5e6
        self.xvar('frequency_eo_980', np.arange(401.5, 405.5, 0.05)*1.e6)
        self.xvar('do_980_pulse', [0, 1])

        self.p.t_tweezer_hold = 500e-3

        self.p.v_pd_ry_405 = 0.4
        self.p.v_pd_ry_980 = 2.8

        self.p.N_repeats = 1
        self.finish_prepare(shuffle='axis')

    @kernel
    def scan_kernel(self):

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)

        self.ry_405.set_power(self.p.v_pd_ry_405)
        self.ry_980.set_power(self.p.v_pd_ry_980)
        self.ttl.ry_intensity_pid_clear.pulse(10.e-6)

        self.ry_980.sweep_to(self.p.frequency_eo_980)

        self.prepare_hf_tweezers(squeeze=False, do_tweezer_evap_2=True)

        if self.p.do_405_pulse == 1:
            self.ry_405.reboot()
            self.ry_405.dds_sw.set_dds(amplitude=self.p.amp_dds_405)
            self.ry_405.on()
        if self.p.do_980_pulse == 1:
            self.ry_980.on()

        delay(self.p.t_tweezer_hold)

        self.ry_405.off()
        self.ry_980.off()
        self.ry_405.ttl_shutter.off()

        delay(40e-3)

        self.tweezer.off()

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
