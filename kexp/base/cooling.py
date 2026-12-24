from artiq.experiment import *
from artiq.experiment import delay, delay_mu, parallel, sequential
from artiq.language.core import now_mu, at_mu

from waxx.control.raman_beams import RamanBeamPair
from waxx.control.artiq.ramp_math import exponential_coeffs
from waxx.control.painted_beam import DAC_PRIMARY, DAC_SECONDARY

from kexp.config.dds_id import dds_frame
from kexp.config.ttl_id import ttl_frame
from kexp.config.dac_id import dac_frame
from kexp.config.expt_params import ExptParams
from kexp.control.big_coil import igbt_magnet, hbridge_magnet
from kexp.calibrations.magnets import compute_pid_overhead
from kexp.control.awg_tweezer import tweezer
from kexp.control.painted_lightsheet import lightsheet

import numpy as np

from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2, tweezer_vpd2_to_vpd1, tweezer_vpd2_to_vpd1_squeezer

dv = 100.
dvlist = np.linspace(1.,1.,5)

DT_OVERLAP = 0.5e-3  # step of Cooling.lightsheet_evap_and_tweezer_load

# Soft outer coil ramp (fast_bec = 1 or soft_outer_ramp = 1): 0 -> 165 A in 45 ms, 15 ms flat, then to
# i_hf_lightsheet_evap1_current in 15 ms. Peaks at most 199.3 A (105151, 105153, 105156); the 50 ms ramp peaked up to 214.6 A (105142, limit 210 A).
# Not parameters on purpose: do not change them without measuring the current.
I_OUTER_SOFT = 165.
T_OUTER_SOFT_1 = 45.e-3
T_OUTER_SOFT_FLAT = 15.e-3
T_OUTER_SOFT_2 = 15.e-3
T_OUTER_SOFT_SERIAL = 50.e-3    # the rest runs inside the lightsheet evaporation loop

from kexp.util.artiq.async_print import aprint

# Type-checking-only import so the IDE can resolve self.diag.<image> below
# (Pylance autocompletion / highlighting). Never executed at runtime: the
# object itself is made by Base.__init__.
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from kexp.config.camera_id import diagnostic_frame

class Cooling():
    # just to get syntax highlighting; set by Base.__init__
    if TYPE_CHECKING:
        diag: "diagnostic_frame"

    # MOT pre-load state (Base(mot_preload=...); Base.__init__ sets them on
    # the instance too). Class defaults so that any object mixing Cooling in
    # (the monitor's composite ops call mot()) compiles mot()'s bookkeeping.
    mot_preload = False
    _mot_preloaded = False
    _t_mot_preload_on_mu = np.int64(0)

    def __init__(self):
        # just to get syntax highlighting
        self.dds = dds_frame()
        self.ttl = ttl_frame()
        self.dac = dac_frame()
        self.inner_coil = hbridge_magnet()
        self.outer_coil = igbt_magnet()
        self.tweezer = tweezer()
        self.lightsheet = lightsheet()
        self.params = ExptParams()
        self.raman = RamanBeamPair()
        self.p = self.params
        # Base.__init__ sets these: diagnostic_images (bool, read in the
        # kernels below) and self.diag (kexp.config.camera_id.diagnostic_frame)
        self.diagnostic_images = True

    ## meta stages
    @kernel
    def warmup_kernel(self):
        """One imaging-free preparation, run N times before the first real
        shot when Base.__init__(warmup_shots=N) is given (see Base.pre_scan).

        Default is the hf tweezer BEC sequence, which is where the first-shot
        atom-number deficit was measured. Experiments whose sequence differs
        should override this with their own preparation (no imaging, no
        DataVault writes); Base.cleanup_warmup_kernel turns the beams and
        coils off afterwards.
        """
        self.prepare_hf_tweezers()
        delay(self.p.t_tweezer_hold)
        self.tweezer.off()
        self.lightsheet.off()
        delay(self.p.t_tof)

    @kernel
    def prepare_hf_tweezers(self,
                            do_tweezer_evap_2=True,
                            ramp_down_painting = False,
                            squeeze=False,
                            cubic_ramp_squeeze=True,
                            magnet_PID=True, do_paint_squeeze=True
                            ):
        """prepares hf evap tweezers at i_outer = ExptParams.i_non_inter with
        PID enabled.

        p.fast_bec = 1: soft outer coil ramp, two-step hand-over from the lightsheet to
        the tweezer, 2D MOT coil off before evap 1, coil PID and the walk to i_hf_raman inside evap 2.
        p.fast_bec = 0: the sequence before that; with p.soft_outer_ramp = 1 its outer coil ramp is the soft one too.
        The soft ramp does not use t_feshbach_field_rampup, the fast sequence uses t_hf_raman_field_ramp only when the
        walk is not inside evap 2.
        """
        fast = self.p.fast_bec == 1
        soft = fast or self.p.soft_outer_ramp == 1
        # the walk inside evap 2 needs the PID, evap 2 itself (long enough) and its usual painting law
        walk_in_evap2 = fast and magnet_PID and do_tweezer_evap_2 \
            and self.p.do_hold_painting_hf_tweezer_evap2 != 1. \
            and self.p.t_hf_tweezer_1064_rampdown2 >= self.p.t_hf_servo_before_evap2_end

        if squeeze:
            ramp_down_painting = True


        # self.switch_d2_2d(1)
        self.mot(self.p.t_mot_load)
        self.dds.push.off()
        self.cmot_d1(self.p.t_d1cmot * s)
        
        self.gm(self.p.t_gm * s)
        self.gm_ramp(self.p.t_gmramp)

        # delay(200.e-3)

        self.magtrap_and_load_lightsheet(do_magtrap_rampup=False)
        
        self.outer_coil.on()
        self.outer_coil.set_voltage()
        if soft:
            self.outer_coil.ramp_supply(t=T_OUTER_SOFT_1, i_start=0., i_end=I_OUTER_SOFT, t_analog_delay=0.)
            delay(T_OUTER_SOFT_SERIAL - T_OUTER_SOFT_1)
        else:
            self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_rampup,
                                 i_start=0.,
                                 i_end=self.p.i_hf_lightsheet_evap1_current)
        
        self.set_shims(0.,0.,0.) 

        # lightsheet evap 1, then the tweezer load (with the end of the soft coil ramp)
        if soft or self.p.t_hf_tweezer_sheet_overlap > 0.:
            self.lightsheet_evap_and_tweezer_load()
        else:
            self.lightsheet.exponential_ramp(t=self.p.t_hf_lightsheet_rampdown,
                                 v_start=self.p.v_pd_lightsheet_rampup_end,
                                 v_end=self.p.v_pd_hf_lightsheet_rampdown_end)
        
            self.outer_coil.ramp_supply(t=self.p.t_hf_tweezer_field_ramp,
                                #  i_start=self.p.i_hf_lightsheet_evap1_current,
                                 i_end=self.p.i_hf_tweezer_load_current)
        
            self.tweezer.on()
            self.tweezer.exponential_ramp(t=self.p.t_hf_tweezer_1064_ramp,
                              v_start=0.,
                              v_end=self.p.v_pd_hf_tweezer_1064_ramp_end,
                              paint=True,keep_trap_frequency_constant=False,
                              tau=-self.p.t_hf_tweezer_1064_ramp/3)

        # needed for img_tweezer_evap_x too: without it the first two shots of a run got this frame's camera settings (105289; 105294 with it)
        self.diag.img_tweezer_load_x.trigger()      # diagnostic frames (no-op when off)
        # self.diag.img_tweezer_pickoff.trigger()
                          
        # lightsheet ramp down (to off)
        if fast and self.p.v_pd_lightsheet_rampdown3_end == 0.:
            self.lightsheet_hand_over()
        else:
            self.lightsheet.exponential_ramp(t=self.p.t_lightsheet_rampdown3,
                                    v_start=self.p.v_pd_hf_lightsheet_rampdown_end,
                                    v_end=self.p.v_pd_lightsheet_rampdown3_end)

            if self.p.v_pd_lightsheet_rampdown3_end == 0.:
                self.lightsheet.off()

        # (fast: no step and no 30 ms supply wait when the two currents are the same)
        if not fast or self.p.i_hf_tweezer_evap1_current != self.p.i_hf_tweezer_load_current:
            self.outer_coil.ramp_supply(t=self.p.t_hf_tweezer_field_ramp,
                                 i_end=self.p.i_hf_tweezer_evap1_current)

        if fast:
            self.dac.supply_current_2dmot.set(v=0.)

        # tweezer evap 1; painting law (P/P_max)**paint_amp_exponent_hf_tweezer
        self.tweezer.exponential_ramp(t=self.p.t_hf_tweezer_1064_rampdown,
                          v_start=self.p.v_pd_hf_tweezer_1064_ramp_end,
                          v_end=self.p.v_pd_hf_tweezer_1064_rampdown_end,
                          paint=True,keep_trap_frequency_constant=True,
                          paint_exponent=self.p.paint_amp_exponent_hf_tweezer,
                          tau=self.p.t_hf_tweezer_1064_rampdown * self.p.fraction_tau_hf_tweezer_evap1)

        if do_tweezer_evap_2:
            # PID2 start biased low: integral2 is preloaded to 4 V (AO2's efficiency peak) at enable
            v_start2 = tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_rampdown_end) \
                * self.p.fraction_hf_tweezer_evap2_start
            self.ttl.pd_scope_trig.pulse(1.e-6)
            if walk_in_evap2:
                self.tweezer_evap_2_with_field_walk(v_start2)
            elif self.p.do_hold_painting_hf_tweezer_evap2 == 1.:
                # painting held at its evap-1 end value (keep_trap_frequency_constant=False
                # writes v_awg_am_max every step)
                self.tweezer.exponential_ramp(t=self.p.t_hf_tweezer_1064_rampdown2,
                                v_start=v_start2,
                                v_end=self.p.v_pd_hf_tweezer_1064_rampdown2_end,
                                paint=True,keep_trap_frequency_constant=False,
                                v_awg_am_max=self.tweezer.paint_amp_dac.v,
                                low_power=True)
            else:
                self.tweezer.exponential_ramp(t=self.p.t_hf_tweezer_1064_rampdown2,
                                v_start=v_start2,
                                v_end=self.p.v_pd_hf_tweezer_1064_rampdown2_end,
                                paint=True,keep_trap_frequency_constant=True,low_power=True,
                                paint_exponent=self.p.paint_amp_exponent_hf_tweezer)

        self.diag.img_tweezer_evap_x.trigger()      # diagnostic frame after the last evap ramp

        self.dac.supply_current_2dmot.set(v=0.)
        # self.ttl.pd_scope_trig.pulse(1.e-6)

        if magnet_PID and not walk_in_evap2:
            self.outer_coil.ramp_supply(t=self.p.t_hf_raman_field_ramp,
                                i_end=self.p.i_hf_raman)
            # delay(100.e-3)
            # self.outer_coil.ttl_blanking.off()
            # delay(100.e-3)
            
            self.outer_coil.start_pid()
        
        delay(self.p.t_hf_raman_field_settle)
        
        
        if squeeze or ramp_down_painting:
            self.ramp_down_painting()

        if squeeze and ramp_down_painting and do_tweezer_evap_2:
            # UNTESTED since 2026-10-21: the squeeze now starts from the new evap-2 end (PID2 0.20 V, was 4.0 V)
            # and hands back to PID1 through the old _squeezer calibration (tweezer.py, "needs recalibration").
            # Validate with a no-atom PD run (like pid2_handoff.py) before trusting squeeze data.
            self.ttl.pd_scope_trig.pulse(1.e-6)
            self.tweezer_squeeze(cubic_ramp_squeeze)

    @kernel(flags={"fast-math"})
    def lightsheet_evap_and_tweezer_load(self):
        """hf lightsheet evap 1 and the tweezer load ramp in one loop (one latch per 0.5 ms step): the tweezer
        ramp starts t_hf_tweezer_sheet_overlap before the lightsheet ramp ends. Same curves as the two
        exponential_ramp calls in prepare_hf_tweezers (105033, 105040). Then the field steps to the load current.
        The soft outer coil ramp (T_OUTER_SOFT_*) ends in here."""
        soft = self.p.fast_bec == 1 or self.p.soft_outer_ramp == 1
        i_hi = self.p.i_hf_lightsheet_evap1_current
        j0 = int((T_OUTER_SOFT_1 + T_OUTER_SOFT_FLAT - T_OUTER_SOFT_SERIAL) / DT_OVERLAP + .5)
        j1 = j0 + int(T_OUTER_SOFT_2 / DT_OVERLAP + .5)
        ts = self.p.t_hf_lightsheet_rampdown
        tw = self.p.t_hf_tweezer_1064_ramp
        ns = int(ts / DT_OVERLAP + .5)
        nw = int(tw / DT_OVERLAP + .5)
        n0 = ns - int(self.p.t_hf_tweezer_sheet_overlap / DT_OVERLAP + .5)
        if n0 < 0:
            n0 = 0
        ve_s = self.p.v_pd_hf_lightsheet_rampdown_end
        ve_t = self.p.v_pd_hf_tweezer_1064_ramp_end
        a_s, k_s, E_s = exponential_coeffs(ts, self.p.v_pd_lightsheet_rampup_end, ve_s, ns,
                                           ts / self.p.n_lightsheet_evap1_decay_coeff)
        a_t, k_t, E_t = exponential_coeffs(tw, 0., ve_t, nw, -tw / 3.)
        e_s = 1.
        e_t = 1.
        n = n0 + nw
        if n < ns:
            n = ns
        if soft and n < j1:
            n = j1      # the coil ramp always finishes
        self.lightsheet.painting_off()
        self.lightsheet.pid_dac.set(v=self.p.v_pd_lightsheet_rampup_end)
        self.tweezer.on()
        self.tweezer._ramp_begin(0., True, DAC_PRIMARY, np.int64(0))
        dt_mu = self.core.seconds_to_mu(DT_OVERLAP)
        t_mu = now_mu()
        for i in range(n):
            at_mu(t_mu)
            if i < ns:
                self.lightsheet._set_pd(ve_s + a_s * (e_s - E_s), DAC_PRIMARY)
                e_s *= k_s
            if i >= n0 and i < n0 + nw:
                self.tweezer._write_step(ve_t + a_t * (e_t - E_t), True, ve_t,
                                         self.p.v_hf_tweezer_paint_amp_max, False, DAC_PRIMARY)
                e_t *= k_t
            else:
                self.lightsheet._load_pd(DAC_PRIMARY)
            if soft and i >= j0 and i < j1:
                at_mu(t_mu + dt_mu // 2)
                self.outer_coil.set_supply(I_OUTER_SOFT + (i_hi - I_OUTER_SOFT) * (i + 1. - j0) / (j1 - j0))
            t_mu += dt_mu
        at_mu(t_mu)
        self.lightsheet._ramp_end(ve_s, DAC_PRIMARY)
        self.tweezer._ramp_end(ve_t, DAC_PRIMARY)
        self.outer_coil.ramp_supply(t=self.p.t_hf_tweezer_field_ramp,
                             i_end=self.p.i_hf_tweezer_load_current)

    @kernel(flags={"fast-math"})
    def lightsheet_hand_over(self):
        """fast_bec: lightsheet off in two steps with the tweezer at full power: exponentially to
        v_pd_hf_sheet_handover_knee in t_hf_sheet_handover_knee, then linearly to 0. Total t_hf_sheet_hold +
        t_lightsheet_rampdown3 (105141: more atoms than holding the sheet and then ramping it off)."""
        n = int(self.p.t_hf_sheet_hold / DT_OVERLAP + .5) + int(self.p.t_lightsheet_rampdown3 / DT_OVERLAP + .5)
        if n < 6:
            n = 6
        nk = int(self.p.t_hf_sheet_handover_knee / DT_OVERLAP + .5)
        if nk > n - 4:
            nk = n - 4
        if nk < 1:
            nk = 1
        v = self.p.v_pd_hf_lightsheet_rampdown_end
        vk = self.p.v_pd_hf_sheet_handover_knee
        if vk > v:
            vk = v      # never back up
        r = (vk / v)**(1. / nk)
        dt_mu = self.core.seconds_to_mu(DT_OVERLAP)
        t_mu = now_mu()
        for i in range(n):
            at_mu(t_mu)
            if i < nk:
                v *= r
            else:
                v = vk * (n - 1. - i) / (n - nk)
            self.lightsheet._set_pd(v, DAC_PRIMARY)
            self.lightsheet._load_pd(DAC_PRIMARY)
            t_mu += dt_mu
        at_mu(t_mu)
        self.lightsheet._ramp_end(0., DAC_PRIMARY)
        self.lightsheet.off()

    @kernel(flags={"fast-math"})
    def tweezer_evap_2_with_field_walk(self, v_start):
        """fast_bec: tweezer evap 2 as tweezer.exponential_ramp makes it (same steps, tau = t/3, low power), with the
        coil PID switched on t_hf_servo_before_evap2_end before its end and set point and supply walked to i_hf_raman
        in t_hf_servo_walk (105132, 105135). Ends with the PID on and the overhead of start_pid."""
        t = self.p.t_hf_tweezer_1064_rampdown2
        n = self.p.n_tweezer_ramp_steps
        dt = t / n
        v_end = self.p.v_pd_hf_tweezer_1064_rampdown2_end
        v_max = tweezer_vpd1_to_vpd2(self.p.v_pd_hf_tweezer_1064_ramp_end)
        self.tweezer.paint_amp_exponent = self.p.paint_amp_exponent_hf_tweezer
        a, k, e_end = exponential_coeffs(t, v_start, v_end, n, t / 3.)
        e = 1.
        i0 = n - int(self.p.t_hf_servo_before_evap2_end / dt + .5)
        if i0 < 0:
            i0 = 0
        nw = int(self.p.t_hf_servo_walk / dt + .5)
        if nw < 1:
            nw = 1
        if nw > n - 1 - i0:
            nw = n - 1 - i0
        ia = self.outer_coil.i_supply
        ib = self.p.i_hf_raman
        ib_supply = ib + compute_pid_overhead(ib)
        dt_mu = self.core.seconds_to_mu(dt)
        self.tweezer._ramp_begin(v_start, True, DAC_SECONDARY, dt_mu)
        t_mu = now_mu()
        for i in range(n):
            at_mu(t_mu)
            self.tweezer._write_step(v_end + a * (e - e_end), True, v_max,
                                     self.p.v_hf_tweezer_paint_amp_max, True, DAC_SECONDARY)
            e *= k
            if i == i0:
                at_mu(t_mu + dt_mu // 2)
                self.outer_coil.set_pid(ia)
                self.outer_coil.pid_ttl.on()
                self.outer_coil.pid_on = True
            elif i > i0 and i <= i0 + nw:
                at_mu(t_mu + dt_mu // 2)
                x = (i - i0) / float(nw)
                self.outer_coil.set_pid(ia + (ib - ia) * x)
                self.outer_coil.set_supply(ia + (ib_supply - ia) * x)
            t_mu += dt_mu
        at_mu(t_mu)
        self.tweezer._ramp_end(v_end, DAC_SECONDARY)

    @kernel
    def ramp_down_painting(self):
        if self.p.t_tweezer_paint_rampdown1 == 0:
            self.tweezer.painting_off()
        else:
            v0 = self.tweezer.paint_amp_dac.v
            self.tweezer.paint_amp_dac.linear_ramp(t=self.p.t_tweezer_paint_rampdown1,
                                                  v_start=v0,
                                                  v_end=self.p.v_tweezer_paint_rampdown_end1,
                                                  n=1000)
            # self.tweezer.paint_amp_dac.cubic_ramp(t=self.p.t_tweezer_paint_rampdown2,
            #                                                   v_start=self.p.v_tweezer_paint_rampdown_end1,
            #                                                   v_end=self.p.v_tweezer_paint_rampdown_end2,
            #                                                   n=100)

    @kernel
    def tweezer_squeeze(self, cubic_ramp=False, do_paint=True):
        self.tweezer.ramp(t=self.p.t_tweezer_squeezer_ramp_1,
                          v_start=self.p.v_pd_hf_tweezer_1064_rampdown2_end,
                          v_end=self.p.v_pd_tweezer_squeeze_rampup_handoff_lp,
                          low_power=True, paint=do_paint, v_awg_am_max=self.p.v_tweezer_paint_rampdown_end1,
                          keep_trap_frequency_constant=False,
                          cubic_ramp=cubic_ramp)
        
        self.tweezer.ramp(t=self.p.t_tweezer_squeezer_ramp_2,
                          v_start=tweezer_vpd2_to_vpd1_squeezer(self.p.v_pd_tweezer_squeeze_rampup_handoff_lp),
                          v_end=self.p.v_pd_hf_tweezer_squeeze_power,
                          paint=do_paint, v_awg_am_max=self.p.v_tweezer_paint_rampdown_end1,
                          keep_trap_frequency_constant=False,
                          cubic_ramp=cubic_ramp)

    @kernel
    def prepare_lf_tweezers(self):
        """prepares lf evap tweezers at i_outer = ExptParams.i_spin_mixture with
        PID enabled.
        """        

        self.switch_d2_2d(1)
        self.mot(self.p.t_mot_load)
        self.dds.push.off()
        self.cmot_d1(self.p.t_d1cmot * s)
        
        self.gm(self.p.t_gm * s)
        self.gm_ramp(self.p.t_gmramp)

        # delay(100.e-3)

        self.magtrap_and_load_lightsheet(do_magtrap_rampup=False)

        self.set_shims(0.,0.,0.)

        # feshbach field on, ramp up to field 1  
        self.outer_coil.on()
        # delay(1.e-3)
        self.outer_coil.set_voltage()
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_rampup,
                             i_start=0.,
                             i_end=self.p.i_lf_lightsheet_evap1_current)

        # lightsheet evap 1
        self.lightsheet.ramp(t=self.p.t_lf_lightsheet_rampdown,
                             v_start=self.p.v_pd_lightsheet_rampup_end,
                             v_end=self.p.v_pd_lf_lightsheet_rampdown_end)
        
        # feshbach field ramp to field 2
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                             i_start=self.p.i_lf_lightsheet_evap1_current,
                             i_end=self.p.i_lf_tweezer_load_current)
        
        self.tweezer.on(paint=True)
        self.tweezer.ramp(t=self.p.t_lf_tweezer_1064_ramp,
                          v_start=0.,
                          v_end=self.p.v_pd_lf_tweezer_1064_ramp_end,
                          paint=True,keep_trap_frequency_constant=False,
                          v_awg_am_max=self.p.v_lf_tweezer_paint_amp_max)
        self.diag.img_tweezer_load_x.trigger()      # diagnostic frames (no-op when off)
        # self.diag.img_tweezer_pickoff.trigger()   # pickoff basler parked in camera_id, 2026-11-14

        # lightsheet ramp down (to off)
        self.lightsheet.ramp(t=self.p.t_lf_lightsheet_rampdown2,
                             v_start=self.p.v_pd_lf_lightsheet_rampdown_end,
                             v_end=self.p.v_pd_lightsheet_rampdown3_end)
        
        # delay(self.p.t_lightsheet_hold)
        self.lightsheet.off()

        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                             i_start=self.p.i_lf_tweezer_load_current,
                             i_end=self.p.i_lf_tweezer_evap1_current)
        
        # # tweezer evap 1 with constant trap frequency
        self.tweezer.ramp(t=self.p.t_lf_tweezer_1064_rampdown,
                          v_start=self.p.v_pd_lf_tweezer_1064_ramp_end,
                          v_end=self.p.v_pd_lf_tweezer_1064_rampdown_end,
                          paint=True,keep_trap_frequency_constant=True,
                          v_awg_am_max=self.p.v_lf_tweezer_paint_amp_max)
        
        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                             i_start=self.p.i_lf_tweezer_evap1_current,
                             i_end=self.p.i_lf_tweezer_evap2_current)
        
        # tweezer evap 2 with constant trap frequency
        self.tweezer.ramp(t=self.p.t_lf_tweezer_1064_rampdown2,
                          v_start=self.p.v_pd_lf_tweezer_1064_rampdown_end,
                          v_end=self.p.v_pd_lf_tweezer_1064_rampdown2_end,
                          paint=True,keep_trap_frequency_constant=True,
                          v_awg_am_max=self.p.v_lf_tweezer_paint_amp_max)

        self.diag.img_tweezer_evap_x.trigger()      # diagnostic frame after the last evap ramp

        self.dac.supply_current_2dmot.set(v=0.)

        # self.outer_coil.ramp_supply(t=20.e-3,
        #                      i_start=self.p.i_lf_tweezer_evap2_current,
        #                      i_end=self.p.i_spin_mixture)
        
        # self.dac.tweezer_paint_amp.linear_ramp(t=self.p.t_ramp_down_painting_amp,
        #                                        v_start=self.dac.tweezer_paint_amp.v,
        #                                        v_end=self.p.v_paint_amp_end,
        #                                        n=1000)
        
        
        # self.outer_coil.start_pid()

        # delay(80.e-3)

    ## cooling stages

    @kernel
    def flash_repump(self,t=dv,detune=dv,amp=dv):
        if t == dv:
            t = self.params.t_repump_flash_imaging
        if detune == dv:
            detune = self.params.detune_d2_r_imaging
        if amp == dv:
            amp = self.params.amp_d2_r_imaging

        self.dds.d2_3d_r.set_dds_gamma(delta=detune,amplitude=amp)
        self.dds.d2_3d_r.on()
        delay(t)
        self.dds.d2_3d_r.off()

    @kernel
    def pump_to_F1(self,t=dv,
                   v_zshim_current = dv,
                   v_yshim_current = dv,
                   v_xshim_current = dv):

        if t == dv:
            t = self.params.t_pump_to_F1
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current_magtrap
        if v_yshim_current == dv:
            v_yshim_current = self.params.v_yshim_current_magtrap
        if v_xshim_current == dv:
            v_xshim_current = self.params.v_xshim_current_magtrap

        self.set_shims(v_zshim_current=self.params.v_zshim_current_magtrap,
                        v_yshim_current=self.params.v_yshim_current_magtrap,
                        v_xshim_current=self.params.v_xshim_current_magtrap)
        delay(2.e-3)
        self.dds.optical_pumping.set_dds()
        self.dds.optical_pumping.on()
        delay(t)
        self.dds.optical_pumping.off()
        self.flash_cooler()

    @kernel
    def flash_cooler(self,t=dv,detune=dv,amp=dv):
        if t == dv:
            t = self.params.t_cooler_flash_imaging
        if detune == dv:
            detune = self.params.detune_d2_c_imaging
        if amp == dv:
            amp = self.params.amp_d2_c_imaging


        self.dds.d2_3d_c.set_dds_gamma(delta=detune,amplitude=amp)
        self.dds.d2_3d_c.on()
        delay(t)
        self.dds.d2_3d_c.off()

    @kernel
    def kill_mot(self,t):
        with parallel:
            self.dds.push.off()
            self.switch_d2_3d(0)
            self.inner_coil.off()
        delay(t)

    @kernel
    def load_2D_mot(self, t,
                     detune_d2_vc = dv,
                     amp_d2_vc = dv,
                     detune_d2_vr = dv,
                     amp_d2_vr = dv,
                     detune_d2_hc = dv,
                     amp_d2_hc = dv,
                     detune_d2_hr = dv,
                     amp_d2_hr = dv,
                     detune_push = dv,
                     amp_push = dv,
                     v_analog_supply = dv,
                     with_push = True):
        
        ### Start Defaults ###
        if detune_d2_vc == dv:
            detune_d2_vc = self.params.detune_d2v_c_2dmot
        if amp_d2_vc == dv:
            amp_d2_vc = self.params.amp_d2v_c_2dmot
        if detune_d2_vr == dv:
            detune_d2_vr = self.params.detune_d2v_r_2dmot
        if amp_d2_vr == dv:
            amp_d2_vr = self.params.amp_d2v_r_2dmot
        if detune_d2_hc == dv:
            detune_d2_hc = self.params.detune_d2h_c_2dmot
        if amp_d2_hc == dv:
            amp_d2_hc = self.params.amp_d2h_c_2dmot
        if detune_d2_hr == dv:
            detune_d2_hr = self.params.detune_d2h_r_2dmot
        if amp_d2_hr == dv:
            amp_d2_hr = self.params.amp_d2h_r_2dmot
        if detune_push == dv:
            detune_push = self.params.detune_push
        if amp_push == dv:
            amp_push = self.params.amp_push
        if v_analog_supply == dv:
            v_analog_supply = self.params.v_2d_mot_current
        ### End Defaults ###

        self.dds.d2_2dh_c.set_dds_gamma(delta=detune_d2_hc,
                                 amplitude=amp_d2_hc)
        self.dds.d2_2dh_r.set_dds_gamma(delta=detune_d2_hr,
                                 amplitude=amp_d2_hr)
        self.dds.d2_2dv_c.set_dds_gamma(delta=detune_d2_vc,
                                 amplitude=amp_d2_vc)
        self.dds.d2_2dv_r.set_dds_gamma(delta=detune_d2_vr,
                                 amplitude=amp_d2_vr)
        delay(self.params.t_rtio)
        if with_push:
            self.dds.push.set_dds_gamma(delta=detune_push,
                                    amplitude=amp_push)
        else:
            self.dds.push.off()
        
        self.dac.supply_current_2dmot.set(v=v_analog_supply)

        with parallel:
            self.switch_d2_2d(1)
        delay(t)

    @kernel
    def mot(self,t,
            detune_d2_c = dv,
            amp_d2_c = dv,
            detune_d2_r = dv,
            amp_d2_r = dv,
            detune_push = dv,
            amp_push = dv,
            i_supply = dv,
            v_zshim_current = dv,
            v_yshim_current = dv,
            v_xshim_current = dv):
        
        ### Start Defaults ###
        if detune_d2_c == dv:
            detune_d2_c = self.params.detune_d2_c_mot
        if amp_d2_c == dv:
            amp_d2_c = self.params.amp_d2_c_mot
        if detune_d2_r == dv:
            detune_d2_r = self.params.detune_d2_r_mot
        if amp_d2_r == dv:
            amp_d2_r = self.params.amp_d2_r_mot
        if detune_push == dv:
            detune_push = self.params.detune_push
        if amp_push == dv:
            amp_push = self.params.amp_push
        if i_supply == dv:
            i_supply = self.params.i_mot
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current
        if v_yshim_current == dv:
            v_yshim_current = self.params.v_yshim_current
        if v_xshim_current == dv:
            v_xshim_current = self.params.v_xshim_current
        ### End Defaults ###

        if self.diagnostic_images:
            # 2D-MOT-only window (push off; the 2D beams are on) for the 2D
            # MOT diagnostic frames, which lead the push coming on below (the
            # two 1 ms delays follow). With a MOT pre-loaded at the end of
            # the last shot, the 3D MOT is already there (and holds) in this
            # window.
            self.dds.push.off()
            delay(self.p.t_2dmot_prephase - 2.e-3)
            self.diag.img_2dmot.trigger()

        delay(1.e-3)

        delay(1.e-3)

        self._mot_on(detune_d2_c, amp_d2_c, detune_d2_r, amp_d2_r,
                     detune_push, amp_push, i_supply,
                     v_xshim_current, v_yshim_current, v_zshim_current)
        # diagnostic frames (no-ops with diagnostics off; the cursor stays).
        # After a pre-load these frames show the MOT's fluorescence as well.
        self.diag.img_mot_beams_xy.trigger()
        self.diag.img_mot_beams_z.trigger()

        # MOT pre-load bookkeeping (Base(mot_preload=True)): how long the
        # MOT has been on since the end of the last shot, and the in-shot
        # load -- t, or with p.t_mot_load_total > 0 what the total still
        # needs (never below p.t_mot_load_min).
        t_pre = 0.
        if self._mot_preloaded:
            t_pre = self.core.mu_to_seconds(now_mu() - self._t_mot_preload_on_mu)
            self._mot_preloaded = False
            if self.p.t_mot_load_total > 0.:
                t_loaded = t_pre
                if self.p.fast_bec == 1 and self.diagnostic_images:
                    t_loaded -= self.p.t_2dmot_prephase   # push off in that window: the MOT does not load
                t = max(self.p.t_mot_load_min, self.p.t_mot_load_total - t_loaded)
        self.data.mot_preload.put_data(t_pre, 0)
        self.data.mot_preload.put_data(t, 1)

        delay(t)
        self.diag.img_mot.trigger()

    @kernel
    def _mot_on(self, detune_d2_c, amp_d2_c, detune_d2_r, amp_d2_r,
                detune_push, amp_push, i_supply,
                v_xshim_current, v_yshim_current, v_zshim_current):
        """The 3D MOT switched on (no wait, no diagnostic frame): inner coil
        at i_supply (20 V compliance), cooler / repump / push set and on,
        z-shim H-bridge unflipped, shims set. Shared by mot() and the
        end-of-shot pre-load (mot_preload_on), so both make the same MOT.
        Moves the cursor by 2 x t_rtio plus the DAC / DDS writes' own time."""
        self.inner_coil.set_supply(i_supply)
        self.inner_coil.set_voltage(20.)
        self.inner_coil.on()

        self.dds.d2_3d_c.set_dds_gamma(delta=detune_d2_c,
                                 amplitude=amp_d2_c)
        delay(self.params.t_rtio)
        self.dds.d2_3d_r.set_dds_gamma(delta=detune_d2_r,
                                 amplitude=amp_d2_r)
        delay(self.params.t_rtio)
        self.dds.push.set_dds_gamma(delta=detune_push,
                                 amplitude=amp_push)

        self.ttl.zshim_hbridge_flip.off()

        self.set_shims(v_xshim_current,v_yshim_current,v_zshim_current)
        with parallel:
            self.switch_d2_3d(1)
            self.dds.push.on()

    @kernel
    def mot_preload_on(self):
        """MOT pre-load (Base(mot_preload=True)): the 2D MOT (beams, push
        set, 2D coil current) and the 3D MOT exactly as mot() makes them with
        the default parameters, switched on now and left on. Called at the end
        of a shot (Base.cleanup_scan_kernel, after the coils are reset, the
        background field is read and the shot is recorded) and after each
        warm-up, so the MOT loads through the gap to the next shot's mot(),
        which records the pre-load time (data.mot_preload[0]). Starts with a
        break_realtime + 2 ms (it follows host RPCs).

        The inner coil's supply needs ~0.1 s to pass 15 A and ~0.2-0.25 s to
        reach i_mot after the switch-on (Keysight readback, 2026-10-23), so a
        ~0.16 s pre-load holds the MOT at a reduced, rising gradient."""
        self.core.break_realtime()
        delay(2.e-3)
        self.load_2D_mot(0.)
        delay(1.e-3)
        self._mot_on(self.params.detune_d2_c_mot, self.params.amp_d2_c_mot,
                     self.params.detune_d2_r_mot, self.params.amp_d2_r_mot,
                     self.params.detune_push, self.params.amp_push,
                     self.params.i_mot,
                     self.params.v_xshim_current, self.params.v_yshim_current,
                     self.params.v_zshim_current)
        self._t_mot_preload_on_mu = now_mu()
        self._mot_preloaded = True

    @kernel
    def mot_preload_off(self):
        """Undo a pre-load's light and 2D coil current: 3D, 2D beams and
        push off, 2D MOT current to 0 V. The inner coil is not touched here
        (reset_coils / background_field turn it off and discharge it)."""
        self.switch_d2_3d(0)
        self.switch_d2_2d(0)
        self.dds.push.off()
        self.dac.supply_current_2dmot.set(v=0.)
        self._mot_preloaded = False

    @kernel
    def mot_reload(self,t,
            detune_d2_c = dv,
            amp_d2_c = dv,
            detune_d2_r = dv,
            amp_d2_r = dv,
            i_supply = dv,
            v_zshim_current = dv):
        
        ### Start Defaults ###
        if detune_d2_c == dv:
            detune_d2_c = self.params.detune_d2_c_mot
        if amp_d2_c == dv:
            amp_d2_c = self.params.amp_d2_c_mot
        if detune_d2_r == dv:
            detune_d2_r = self.params.detune_d2_r_mot
        if amp_d2_r == dv:
            amp_d2_r = self.params.amp_d2_r_mot
        if i_supply == dv:
            i_supply = self.params.i_mot
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current
        ### End Defaults ###
            
        self.inner_coil.set_supply(i_supply)
        self.inner_coil.set_voltage(i_supply)
        self.inner_coil.on()
        
        self.dds.d2_3d_c.set_dds_gamma(delta=detune_d2_c,
                                 amplitude=amp_d2_c)
        delay(self.params.t_rtio)
        self.dds.d2_3d_r.set_dds_gamma(delta=detune_d2_r,
                                 amplitude=amp_d2_r)
        self.set_shims()
        self.switch_d2_3d(1)
        delay(t)

    @kernel
    def hybrid_mot(self,t,
            detune_d2_c = dv,
            amp_d2_c = dv,
            detune_d2_r = dv,
            amp_d2_r = dv,
            detune_d1_c = dv,
            v_pd_d1_c = dv,
            detune_d1_r = dv,
            v_pd_d1_r = dv,
            i_supply = dv,
            v_zshim_current = dv):
        
        ### Start Defaults ###
        if detune_d2_c == dv:
            detune_d2_c = self.params.detune_d2_c_hmot
        if amp_d2_c == dv:
            amp_d2_c = self.params.amp_d2_c_mot
        if detune_d2_r == dv:
            detune_d2_r = self.params.detune_d2_r_hmot
        if amp_d2_r == dv:
            amp_d2_r = self.params.amp_d2_r_mot
        ### End Defaults ###

        if detune_d1_c == dv:
            detune_d1_c = self.params.detune_d1_c_mot
        if v_pd_d1_c == dv:
            v_pd_d1_c = self.params.v_pd_d1_c_mot
        if detune_d1_r == dv:
            detune_d1_r = self.params.detune_d1_r_mot
        if v_pd_d1_r == dv:
            v_pd_d1_r = self.params.v_pd_d1_r_mot

        if i_supply == dv:
            i_supply = self.params.i_mot
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current

        self.inner_coil.set_supply(i_supply)
        self.inner_coil.set_voltage(i_supply)
        self.inner_coil.on()

        self.dds.d2_3d_c.set_dds_gamma(delta=detune_d2_c,
                                 amplitude=amp_d2_c)
        delay(self.params.t_rtio)
        self.dds.d2_3d_r.set_dds_gamma(delta=detune_d2_r,
                                 amplitude=amp_d2_r)
        delay(self.params.t_rtio)
        self.dds.d1_3d_c.set_dds_gamma(delta=detune_d1_c,
                                 v_pd=v_pd_d1_c)
        delay(self.params.t_rtio)
        self.dds.d1_3d_r.set_dds_gamma(delta=detune_d1_r,
                                 v_pd=v_pd_d1_r)
        self.set_shims()
        with parallel:
            self.switch_d2_3d(1)
            self.dds.push.on()
        self.switch_d1_3d(1)
        delay(t)

    #compress MOT by changing D2 detunings and raising B field
    @kernel
    def cmot_d2(self,t,
            detune_d2_c = dv,
            amp_d2_c = dv,
            detune_d2_r = dv,
            amp_d2_r = dv,
            i_supply = dv):
        
        ### Start Defaults ###
        if detune_d2_c == dv:
            detune_d2_c = self.params.detune_d2_c_d2cmot
        if amp_d2_c == dv:
            amp_d2_c = self.params.amp_d2_c_d2cmot
        if detune_d2_r == dv:
            detune_d2_r = self.params.detune_d2_r_d2cmot
        if amp_d2_r == dv:
            amp_d2_r = self.params.amp_d2_r_d2cmot
        if i_supply == dv:
            i_supply = self.params.i_cmot
        ### End Defaults ###
            
        self.inner_coil.set_supply(i_supply)
        self.inner_coil.set_voltage(i_supply)
        self.inner_coil.on()

        self.dds.d2_3d_c.set_dds_gamma(delta=detune_d2_c,
                                       amplitude=amp_d2_c)
        self.dds.d2_3d_r.set_dds_gamma(delta=detune_d2_r,
                                       amplitude=amp_d2_r)
        self.switch_d2_3d(1)
        delay(t)

    #hybrid compressed MOT with only D2 repump and D1 cooler, setting B field to lower value
    @kernel
    def cmot_d1(self,t,
            detune_d1_c = dv,
            v_pd_d1_c = dv,
            amp_d1_c = dv,
            detune_d2_r = dv,
            amp_d2_r = dv,
            i_supply = dv):
        """Compressed MOT with D2 repump and D1 cooler.

        The arguments amp_d1_c and i_supply are ignored: the D1 cooler is set
        by v_pd_d1_c, and the inner coil supply is set to
        params.i_magtrap_init.
        """
        
        ### Start Defaults ###
        if detune_d1_c == dv:
            detune_d1_c = self.params.detune_d1_c_d1cmot
        if v_pd_d1_c == dv:
            v_pd_d1_c = self.params.v_pd_d1_c_d1cmot
        if amp_d1_c == dv:
            amp_d1_c = self.params.amp_d1_3d_c
        if detune_d2_r == dv:
            detune_d2_r = self.params.detune_d2_r_d1cmot
        if amp_d2_r == dv:
            amp_d2_r = self.params.amp_d2_r_d1cmot
        if i_supply == dv:
            i_supply = self.params.i_cmot
        ### End Defaults ###
            
        # self.inner_coil.set_supply(i_supply)
        self.inner_coil.set_supply(self.params.i_magtrap_init)
        # self.inner_coil.set_voltage(i_supply)
        # self.inner_coil.on()

        self.dds.d1_3d_c.set_dds_gamma(delta=detune_d1_c,
                                       v_pd=v_pd_d1_c)
        delay(self.params.t_rtio)
        self.dds.d2_3d_r.set_dds_gamma(delta=detune_d2_r,
                                       amplitude=amp_d2_r)

        # with parallel:
        self.dds.d2_3d_r.on()
        self.dds.d1_3d_c.on()
        delay(self.params.t_rtio)
        self.dds.d2_3d_c.off()
        self.dds.d1_3d_r.off()
        
        delay(t)
        self.diag.img_gm.trigger()      # diagnostic frame: GM starts here (no-op when off)

    @kernel
    def cmot_d1_sweep(self,t,
            v_pd_d1_c = dv,
            amp_d1_c = dv,
            amp_d2_r = dv,
            i_supply = dv):
        """Compressed MOT with the D1 cooler and D2 repump detunings swept.

        The arguments amp_d1_c and i_supply are ignored: the D1 cooler is set
        by v_pd_d1_c, and the inner coil supply is set to
        params.i_magtrap_init.
        """
        
        ### Start Defaults ###
        if v_pd_d1_c == dv:
            v_pd_d1_c = self.params.v_pd_d1_c_d1cmot
        if amp_d1_c == dv:
            amp_d1_c = self.params.amp_d1_3d_c
        if amp_d2_r == dv:
            amp_d2_r = self.params.amp_d2_r_d1cmot
        if i_supply == dv:
            i_supply = self.params.i_cmot
        ### End Defaults ###

        # self.inner_coil.set_supply(i_supply)
        self.inner_coil.set_supply(self.params.i_magtrap_init)
        # self.inner_coil.set_voltage(i_supply)
        # self.inner_coil.on()

        n = self.params.n_d1cmot_detuning_sweep_steps
        dt = t / n

        delta_d1_c_0 = self.params.detune_d1_c_sweep_d1cmot_start
        delta_d1_c_f = self.params.detune_d1_c_sweep_d1cmot_end
        df_c = (delta_d1_c_f - delta_d1_c_0)/(n-1)

        delta_d2_r_0 = self.params.detune_d2_r_sweep_d1cmot_start
        delta_d2_r_f = self.params.detune_d2_r_sweep_d1cmot_end
        df_r = (delta_d2_r_f - delta_d2_r_0)/(n-1)

        self.dds.d1_3d_c.set_dds_gamma(delta=delta_d1_c_0,
                                       v_pd=v_pd_d1_c)
        self.dds.d2_3d_r.set_dds_gamma(delta=delta_d2_r_0,
                                       amplitude=amp_d2_r)

        # with parallel:
        self.dds.d2_3d_r.on()
        self.dds.d1_3d_c.on()

        for i in range(n):
            self.dds.d1_3d_c.set_dds_gamma(delta= delta_d1_c_0 + i*df_c)
            self.dds.d2_3d_r.set_dds_gamma(delta= delta_d2_r_0 + i*df_r)
            delay(dt)

        self.dds.d2_3d_c.off()
        self.dds.d1_3d_r.off()

    #GM with only D1, turning B field off
    @kernel
    def gm(self,t,
            detune_d1_c = dv,
            v_pd_d1_c = dv,
            amp_d1_c = dv,
            detune_d1_r = dv,
            v_pd_d1_r = dv,
            amp_d1_r = dv,
            detune_d1 = dv,
            t_shim_change_pretrigger = dv,
            t_magnet_off_pretrigger = dv,
            v_zshim_current=dv,
            v_yshim_current=dv,
            v_xshim_current=dv):
        """Gray molasses on D1, with the inner coil switched off.

        The argument t_shim_change_pretrigger is ignored: the shims are set
        t_magnet_off_pretrigger before the cursor.
        """
        
        ### Start Defaults ###
        if detune_d1 != dv:
            detune_d1_c = detune_d1
            detune_d1_r = detune_d1
        else:
            if detune_d1_c == dv:
                detune_d1_c = self.params.detune_d1_c_gm
            if detune_d1_r == dv:
                detune_d1_r = self.params.detune_d1_r_gm
        
        if v_pd_d1_c == dv:
            v_pd_d1_c = self.params.v_pd_d1_c_gm
        if amp_d1_c == dv:
            amp_d1_c = self.params.amp_d1_3d_c
        if v_pd_d1_r == dv:
            v_pd_d1_r = self.params.v_pd_d1_r_gm
        if amp_d1_r == dv:
            amp_d1_r = self.params.amp_d1_3d_r
        if t_shim_change_pretrigger == dv:
            t_shim_change_pretrigger = self.params.t_shim_change_pretrigger
        if t_magnet_off_pretrigger == dv:
            t_magnet_off_pretrigger = self.params.t_magnet_off_pretrigger
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current_gm
        if v_yshim_current == dv:
            v_yshim_current = self.params.v_yshim_current_gm
        if v_xshim_current == dv:
            v_xshim_current = self.params.v_xshim_current_gm
        
        # ### End Defaults ###

        delay(-t_magnet_off_pretrigger)
        self.set_shims(v_zshim_current=v_zshim_current,
                        v_yshim_current=v_yshim_current,
                          v_xshim_current=v_xshim_current)
        delay(t_magnet_off_pretrigger)
       
        delay(-t_magnet_off_pretrigger)
        self.inner_coil.igbt_ttl.off()
        delay(t_magnet_off_pretrigger)

        self.dds.d1_3d_c.set_dds_gamma(delta=detune_d1_c, 
                                       amplitude=amp_d1_c,
                                       v_pd=v_pd_d1_c)
        delay(self.params.t_rtio)
        self.dds.d1_3d_r.set_dds_gamma(delta=detune_d1_r, 
                                       amplitude=amp_d1_r,
                                       v_pd=v_pd_d1_r)
        with parallel:
            self.switch_d1_3d(1)
            self.switch_d2_3d(0)
        self.diag.img_gm_beams_xy.trigger()     # diagnostic frames (no-op when off)
        self.diag.img_gm_beams_z.trigger()
        delay(t)

    @kernel
    def gm_ramp(self, t_gmramp = dv,
            detune_d1_c = dv,
            v_pd_d1_c_list = dvlist,
            amp_d1_c = dv,
            detune_d1_r = dv,
            v_pd_d1_r_list = dvlist,
            amp_d1_r = dv,
            detune_d1 = dv):
        
        ### Start Defaults ###
        if detune_d1 != dv:
            detune_d1_c = detune_d1
            detune_d1_r = detune_d1
        else:
            if detune_d1_c == dv:
                detune_d1_c = self.params.detune_d1_c_gm
            if detune_d1_r == dv:
                detune_d1_r = self.params.detune_d1_r_gm

        if amp_d1_c == dv:
            amp_d1_c = self.params.amp_d1_3d_c
        if amp_d1_r == dv:
            amp_d1_r = self.params.amp_d1_3d_r
        
        if v_pd_d1_c_list == dvlist:
            v_pd_d1_c_list = self.params.v_pd_c_gmramp_list
        if v_pd_d1_r_list == dvlist:
            v_pd_d1_r_list = self.params.v_pd_r_gmramp_list

        # check for list length agreement
        N_elem = len(v_pd_d1_c_list)
        if N_elem != len(v_pd_d1_r_list):
            try: self.camera.Close()
            except: pass
            raise ValueError("GM ramp v_pd lists must be of the same length.")
        
        if t_gmramp == dv:
            t_gmramp = self.params.t_gmramp
            dt_gmramp = self.params.dt_gmramp
        else:
            dt_gmramp = t_gmramp / N_elem

        ### End Defaults ###

        self.dds.d1_3d_c.set_dds_gamma(delta=detune_d1_c,
                                       amplitude=amp_d1_c)
        delay(self.params.t_rtio)
        self.dds.d1_3d_r.set_dds_gamma(delta=detune_d1_r,
                                       amplitude=amp_d1_r)

        # Both VVAs are written without a load, then one LDAC moves them
        # together. update_dac_setpoint keeps dds.v_pd and the DAC_CH's v on
        # the last written value, so the device state is right at the end (or
        # at an abort mid-ramp).
        self.switch_d1_3d(1)

        for n in range(N_elem):
            self.dds.d1_3d_c.update_dac_setpoint(v_pd_d1_c_list[n], dac_load=False)
            self.dds.d1_3d_r.update_dac_setpoint(v_pd_d1_r_list[n], dac_load=False)
            self.dac.load()
            delay(dt_gmramp)

    @kernel
    def optical_pumping(self, t,
                        t_bias_rampup=dv,
                        detune_optical_pumping=dv,
                        amp_optical_pumping=dv,
                        v_zshim_current=dv,
                        v_yshim_current=dv,
                        v_xshim_current=dv,
                        detune_optical_pumping_r=dv,
                        amp_optical_pumping_r=dv):
        
        if t_bias_rampup == dv:
            t_bias_rampup = self.params.t_optical_pumping_bias_rampup
        if detune_optical_pumping == dv:
            detune_optical_pumping = self.params.detune_optical_pumping_op
        if amp_optical_pumping == dv:
            amp_optical_pumping = self.params.amp_optical_pumping_op
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current_gm
        if v_yshim_current == dv:
            v_yshim_current = self.params.v_yshim_current_op
        if v_xshim_current == dv:
            v_xshim_current = self.params.v_xshim_current_op
        if detune_optical_pumping_r == dv:
            detune_optical_pumping_r = self.params.detune_optical_pumping_r_op
        if amp_optical_pumping_r == dv:
            amp_optical_pumping_r = self.params.amp_optical_pumping_r_op

        if t_bias_rampup:
            # delay(-t_bias_rampup)
            self.set_shims(v_zshim_current=v_zshim_current,
                           v_yshim_current=v_yshim_current,
                           v_xshim_current=v_xshim_current)
            delay(t_bias_rampup)
        self.dds.optical_pumping.set_dds_gamma(delta=detune_optical_pumping,
                                       amplitude=amp_optical_pumping)
        # 2026-09-26: the separate repump DDS (dds.op_r) is gone from dds_id;
        # its calls were removed here.  detune/amp_optical_pumping_r are still
        # accepted so existing callers compile, and are unused.

        if t:
            self.dds.optical_pumping.on()
            delay(t)
            self.dds.optical_pumping.off()

    @kernel
    def start_magtrap(self,v_zshim_current=dv,
                        v_yshim_current=dv,
                        v_xshim_current=dv,
                        t_delay=dv):
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current_magtrap
        if v_yshim_current == dv:
            v_yshim_current = self.params.v_yshim_current_magtrap
        if v_xshim_current == dv:
            v_xshim_current = self.params.v_xshim_current_magtrap
        if t_delay == dv:
            t_delay = self.params.t_magtrap_delay
        
        self.switch_d2_3d(0)
        self.switch_d1_3d(0)

        self.pump_to_F1(v_xshim_current=v_xshim_current,
                        v_yshim_current=v_yshim_current,
                        v_zshim_current=v_zshim_current)

        self.power_down_cooling()
        # self.ttl.pd_scope_trig.pulse(1.e-6)

        delay(t_delay)
             
        # magtrap start
        self.inner_coil.on()

    @kernel
    def magtrap_and_load_lightsheet(self,
                                    do_lightsheet_ramp=True,
                                    do_magtrap_rampup=True,
                                    do_magtrap_hold=True,
                                    do_magtrap_rampdown=True,
                                    paint_lightsheet=False,
                                    t_lightsheet_ramp=dv,
                                    t_magtrap_ramp=dv,
                                    t_magtrap_rampdown=dv,
                                    v_pd_lightsheet_ramp_start=dv,
                                    v_pd_lightsheet_ramp_end=dv,
                                    v_awg_paint_amp_lightsheet=dv,
                                    i_magtrap_init=dv,
                                    i_magtrap_ramp_end=dv,
                                    v_zshim_current=dv,
                                    v_yshim_current=dv,
                                    v_xshim_current=dv):
        if t_lightsheet_ramp == dv:
            t_lightsheet_ramp = self.params.t_lightsheet_rampup
        if t_magtrap_ramp == dv:
            t_magtrap_ramp = self.params.t_magtrap_ramp
        if t_magtrap_rampdown == dv:
            t_magtrap_rampdown = self.params.t_magtrap_rampdown
        if v_pd_lightsheet_ramp_start == dv:
            v_pd_lightsheet_ramp_start = self.params.v_pd_lightsheet_rampup_start
        if v_pd_lightsheet_ramp_end == dv:
            v_pd_lightsheet_ramp_end = self.params.v_pd_lightsheet_rampup_end
        if v_awg_paint_amp_lightsheet == dv:
            v_awg_paint_amp_lightsheet = self.params.v_lightsheet_paint_amp_max
        if i_magtrap_init == dv:
            i_magtrap_init = self.params.i_magtrap_init
        if i_magtrap_ramp_end == dv:
            i_magtrap_ramp_end = self.params.i_magtrap_ramp_end
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current_magtrap
        if v_yshim_current == dv:
            v_yshim_current = self.params.v_yshim_current_magtrap
        if v_xshim_current == dv:
            v_xshim_current = self.params.v_xshim_current_magtrap

        self.start_magtrap(v_zshim_current=v_zshim_current,
                           v_yshim_current=v_yshim_current,
                           v_xshim_current=v_xshim_current)

        # self.ttl.pd_scope_trig.pulse(1.e-6)
        delay(self.params.t_pre_lightsheet_rampup_delay)

        # ramp up lightsheet over magtrap
        if do_lightsheet_ramp:
            # self.lightsheet.exponential_ramp(t_lightsheet_ramp,
            #                     v_pd_lightsheet_ramp_start,
            #                     v_pd_lightsheet_ramp_end,
            #                     tau=-t_lightsheet_ramp/self.p.n_lightsheet_rampup_tau_fraction,
            #                     paint=paint_lightsheet,
            #                     v_awg_am_max=v_awg_paint_amp_lightsheet,
            #                     keep_trap_frequency_constant=False)
            self.lightsheet.ramp(t_lightsheet_ramp,
                            v_pd_lightsheet_ramp_start,
                            v_pd_lightsheet_ramp_end,
                            paint=paint_lightsheet,
                            v_awg_am_max=v_awg_paint_amp_lightsheet,
                            keep_trap_frequency_constant=False)
        # else:
            # delay(t_lightsheet_ramp)

        if do_magtrap_rampup:
            self.inner_coil.ramp_supply(t=t_magtrap_ramp,
                                i_start=i_magtrap_init,
                                i_end=i_magtrap_ramp_end)
        # self.set_shims(v_zshim_current=0.)
        if do_magtrap_hold:
            delay(self.params.t_magtrap)

        if do_magtrap_rampdown:
            if do_magtrap_rampup:
                self.inner_coil.ramp_supply(t=t_magtrap_rampdown,
                                    i_start=i_magtrap_ramp_end,
                                    i_end=0.)
            else:
                self.inner_coil.ramp_supply(t=t_magtrap_rampdown,
                                    i_start=i_magtrap_init,
                                    i_end=0.)
            self.inner_coil.snap_off()

    @kernel
    def release(self):
        self.inner_coil.igbt_ttl.off()
        self.switch_d2_3d(0)
        self.switch_d1_3d(0)

    ## AOM group control

    @kernel
    def switch_d2_2d(self,state):
        if state == 1:
            with parallel:
                self.dds.d2_2dh_c.on()
                self.dds.d2_2dh_r.on()
                self.dds.d2_2dv_c.on()
                self.dds.d2_2dv_r.on()
        elif state == 0:
            with parallel:
                self.dds.d2_2dh_c.off()
                self.dds.d2_2dh_r.off()
                self.dds.d2_2dv_c.off()
                self.dds.d2_2dv_r.off()

    @kernel
    def switch_d2_3d(self,state):
        if state == 1:
            with parallel:
                self.dds.d2_3d_c.on()
                self.dds.d2_3d_r.on()
        elif state == 0:
            with parallel:
                self.dds.d2_3d_c.off()
                self.dds.d2_3d_r.off()

    @kernel
    def switch_d1_3d(self,state,load_dac=True):
        if state == 1:
            self.dds.d1_3d_c.on(dac_load=False)
            self.dds.d1_3d_r.on(dac_load=False)
        elif state == 0:
            self.dds.d1_3d_c.off(dac_load=False)
            self.dds.d1_3d_r.off(dac_load=False)
        if load_dac:
            self.dac.load()

    @kernel
    def set_zshim_magnet_current(self, v = dv, load_dac=True):
        if v == dv:
            v = self.params.v_zshim_current
        with sequential:
            self.dac.zshim_current_control.set(v, load_dac)

    ## Other
    
    @kernel
    def mot_observe(self,
            detune_d2_c = dv,
            amp_d2_c = dv,
            detune_d2_r = dv,
            amp_d2_r = dv,
            detune_push = dv,
            amp_push = dv,
            v_2d_mot_supply = dv,
            frequency_ry_405 = dv,
            amp_ry_405 = dv,
            frequency_ry_980 = dv,
            amp_ry_980 = dv,
            i_supply = dv,
            v_zshim_current = dv):
        
        ### Start Defaults ###
        if detune_d2_c == dv:
            detune_d2_c = self.params.detune_d2_c_mot
        if amp_d2_c == dv:
            amp_d2_c = self.params.amp_d2_c_mot
        if detune_d2_r == dv:
            detune_d2_r = self.params.detune_d2_r_mot
        if amp_d2_r == dv:
            amp_d2_r = self.params.amp_d2_r_mot
        if detune_push == dv:
            detune_push = self.params.detune_push
        if amp_push == dv:
            amp_push = self.params.amp_push
        if v_2d_mot_supply == dv:
            v_2d_mot_supply = self.params.v_2d_mot_current
        if detune_push == dv:
            detune_push = self.params.detune_push
        if amp_push == dv:
            amp_push = self.params.amp_push
        if frequency_ry_405 == dv:
            frequency_ry_405 = self.params.frequency_ao_ry_405_switch
        if amp_ry_405 == dv:
            amp_ry_405 = self.params.amp_ao_ry_405_switch
        if frequency_ry_980 == dv:
            frequency_ry_980 = self.params.frequency_ao_ry_980_switch
        if amp_ry_980 == dv:
            amp_ry_980 = self.params.amp_ao_ry_980_switch
        if i_supply == dv:
            i_supply = self.params.i_mot
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current
        ### End Defaults ###

        self.dds.d2_3d_c.set_dds_gamma(delta=detune_d2_c,
                                 amplitude=amp_d2_c)
        delay(self.params.t_rtio)
        self.dds.d2_3d_r.set_dds_gamma(delta=detune_d2_r,
                                 amplitude=amp_d2_r)
        delay(self.params.t_rtio)
        self.dds.push.set_dds_gamma(delta=detune_push,
                                 amplitude=amp_push)
        delay(self.params.t_rtio)
        # self.dds.ry_980_switch.set_dds(frequency=frequency_ry_405,
        #                         amplitude=amp_ry_405)
        # delay(self.params.t_rtio)
        # self.dds.ry_405_switch.set_dds(frequency=frequency_ry_980,
        #                         amplitude=amp_ry_980)        
        
        self.set_shims(v_zshim_current=v_zshim_current)

        delay(1*ms)

        # # return to mot load state
        self.dds.push.on()
        delay(1*ms)
        self.switch_d1_3d(0)
        delay(1*ms)
        self.switch_d2_3d(1)
        delay(1*ms)
        self.switch_d2_2d(1)

        self.dac.supply_current_2dmot.set(v=v_2d_mot_supply)

        # self.dds.ry_405_switch.on()
        # self.dds.ry_980_switch.on()

        self.dds.beatlock_ref.on()

        self.core.break_realtime()

        self.inner_coil.set_supply(i_supply)
        self.inner_coil.set_voltage(9.)
        self.inner_coil.on()

        self.outer_coil.off()

        self.dds.imaging.on()

    @kernel
    def set_shims(self,
                  v_xshim_current = dv,
                  v_yshim_current = dv,
                  v_zshim_current = dv):
        if v_xshim_current == dv:
            v_xshim_current = self.params.v_xshim_current
        if v_yshim_current == dv:
            v_yshim_current = self.params.v_yshim_current
        if v_zshim_current == dv:
            v_zshim_current = self.params.v_zshim_current

        self.dac.xshim_current_control.set(v = v_xshim_current)
        self.dac.yshim_current_control.set(v = v_yshim_current)
        self.dac.zshim_current_control.set(v = v_zshim_current)

    @kernel
    def power_down_cooling(self):
        """Turn off the near-resonant light for long hold times to avoid light
        leakage interacting with the atoms.
        """
        self.dds.d1_3d_r.set_dds(amplitude=0.)
        self.dds.d1_3d_c.set_dds(amplitude=0.)
        self.dds.d2_3d_c.set_dds(amplitude=0.)
        self.dds.d2_3d_r.set_dds(amplitude=0.)
        self.dds.d2_2dv_c.set_dds(amplitude=0.)
        self.dds.d2_2dv_r.set_dds(amplitude=0.)
        self.dds.d2_2dh_c.set_dds(amplitude=0.)
        self.dds.d2_2dh_r.set_dds(amplitude=0.)
        self.dds.push.set_dds(amplitude=0.)
        self.dds.mot_killer.set_dds(amplitude=0.)
        self.dds.optical_pumping.set_dds(amplitude=0.)
        # self.dds.raman_150_minus.set_dds(amplitude=0.)
        # self.dds.raman_150_plus.set_dds(amplitude=0.)
        # self.dds.raman_80_plus.set_dds(amplitude=0.)
        self.dds.raman_switch.set_dds(amplitude=0.)
        # self.dds.imaging.set_dds(amplitude=0.)
        self.dds.antenna_rf.set_dds(amplitude=0.)
        self.dds.ry_405_sw.set_dds(amplitude=0.)

        # to avoid sequence errors from all the TTLs being at once
        self.dds.d1_3d_r.off()
        self.dds.d1_3d_c.off()
        self.dds.d2_3d_c.off()
        self.dds.d2_3d_r.off()
        self.dds.d2_2dv_c.off()
        self.dds.d2_2dv_r.off()
        self.dds.d2_2dh_c.off()
        self.dds.d2_2dh_r.off()
        delay_mu(8)
        self.dds.push.off()
        self.dds.mot_killer.off()
        self.dds.optical_pumping.off()
        # self.dds.raman_150_minus.off()
        # self.dds.raman_150_plus.off()
        # self.dds.raman_80_plus.off()
        self.dds.raman_switch.off()
        # self.dds.imaging.off()
        self.dds.antenna_rf.off()
        self.dds.ry_405_sw.off()
        delay_mu(8)

    @kernel
    def init_cooling(self):
        """See 'power_down_cooling`. Reboots the DDS cores for the near-resonant
        light and sets them to their defaults.
        """
        self.dds.d1_3d_r.set_dds(init=True)
        self.dds.d1_3d_c.set_dds(init=True)
        self.dds.d2_3d_c.set_dds(init=True)
        self.dds.d2_3d_r.set_dds(init=True)
        self.dds.d2_2dh_c.set_dds(init=True)
        self.dds.d2_2dh_r.set_dds(init=True)
        self.dds.d2_2dv_c.set_dds(init=True)
        self.dds.d2_2dv_r.set_dds(init=True)
        self.dds.push.set_dds(init=True)
        self.dds.raman_switch.set_dds(init=True)
        self.dds.ry_405_sw.set_dds(init=True)