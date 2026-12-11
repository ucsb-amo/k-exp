"""BENCH, NOT DATA. E0 of the trap-frequency series (design trap_freq_design.md sec. 4, E0): AmL 11-25: the PAINTED library load + evap 1 stopped at 0.30 V, painting ramped off (= E1), FM and AM in one run,
24 shots (kind x [2 refs + 2 f_mod] x 3 repeats), save_data=True (a BENCH file: never data; saved only so the first
check is read by the reader's R1 rule on the reference shots). Prints, per shot: the RTIO slack at the named points
(after the arm, after the PD reads, before the trigger, before the image), the arm->trigger interval against the host wall
time of each AWG compute/write (class-level timers, this process only), the AWG minimum frequency slope against the peak FM
slope (design: < 1 %), and the reference/PD records print as the run proceeds. Run it with /test-experiment (params fenced).
FIRST CHECK: plan Amendments G/H/I (C3, read by trap_freq_read.bench_check). On a FAIL, AmJ 11-25: raise the measuring depth
one ladder step (0.30 -> 0.50 -> 1.00 V); NEVER change the load. Nothing here is data; no analysis.
"""
# trap_freq_BENCH.py (Sonnet, 2026-11-25) -- BENCH, NOT DATA.
# # AmL 11-25 (plan Amendment L): the LOAD AND EVAPORATION ARE THE LIBRARY'S, PAINTED (cooling.py prepare_hf_tweezers): painted
# load to v_pd_hf_tweezer_1064_ramp_end, painted evap 1 on the library curve stopped at the depth (PID1 points), then the
# library's 45 ms painting ramp-off (cooling.py ramp_down_painting) to -4.985 V; THE MEASURED TRAP IS UNPAINTED. PID2 points
# call prepare_hf_tweezers(do_tweezer_evap_2=True, ramp_down_painting=True) unchanged. Where older lines below say "UNPAINTED"
# or "painting DAC held at -4.985 V", read: the measured trap.
# HARDWARE TOUCHED: MOT/CMOT/GM beams, magtrap, lightsheet (library); outer coil (load 193.3 A, evap 193.0 A, then 182 A with PID;
# host guard <= 195.25 A); tweezer AO1/AO2, AOD rf, PID1 DAC (the LIBRARY load, 8.4 V today, AmJ 11-25; host guard <= 8.4 V), PID2 setpoint DAC + enable
# (PID2 points only; host guard <= 9.0 V); painting DAC as the library (painted load + evap; AmL: ramped off to -4.985 V before the measurement); AWG trap-0 tone program (modulation or
# zero-amplitude reference, armed at the shot start, started by the AWG trigger TTL); Sampler reads (power record); Andor
# (cameras.andor, absorption, f1m1 at 182 A) + the diagnostic Baslers. NO laser on/off, stage, picomotor, Precilaser/ALS change.
# AN ANDOR RUN MOVES THE APD PICKOFF STAGE OUT (the next APD run moves it back, ~13 s): never run during someone's APD batch.
# END STATE: tweezer.off() every shot (AO1 + rf off, PID2 disabled, AO2 idle-on, PID1 held at 0); cleanup_scan_kernel -> reset_coils,
# lightsheet off; a caught RTIOUnderflow -> cleanup + run()'s tweezer.off(); any other exception -> cleanup_abort_kernel + run()'s
# tweezer.off(); a FORCE KILL RUNS NO CLEANUP (tweezer may stay on at <= 8.4 V, the load; coil at 182 A). The AWG keeps its last tone until the
# next reset_tweezers; post_scan resets it. A bounded 5 s AWG close hang at run end is benign; "Card is already in use" = stop, find
# the holder, never open the card from here.
# PRE-REGISTERED RULES (design trap_freq_design.md sec. 5; the reader trap_freq_read.py implements them verbatim):
#  R0 only Andor frames with image_timestamps == 0 are excluded (counted). R1 reference N_box > 5x box noise, else INCONCLUSIVE.
#  R2 >= 2 adjacent f points each > 3 SE_diff below the pooled references. R3 Lorentzian dip: accept if depth > 5 SE, chi2r < 3,
#  >= 2 grid points each side of f0, gamma > 0.5 grid step; SE(f0) = cov SE x sqrt(max(1, chi2r)). R4 a null is reported with its
#  grid; ONE pre-planned retry (3x drive within the guards, or a 2x wider grid), no further tuning. Signal = clipped OD summed
#  in ONE fixed box per run, centred on the reference shots (never unclipped OD).
import numpy as np
from artiq.experiment import *
from artiq.language.core import delay, kernel, now_mu, at_mu
from kexp import Base, img_types, cameras
from waxx.control.artiq.ramp_math import exponential_coeffs
from waxx.control.painted_beam import DAC_SECONDARY
from kexp.util.artiq.async_print import aprint

I_TWEEZER_STAGE_MAX = 195.25   # A, outer coil, tweezer stage (as W2a)
V_PAINT_MIN = -4.985           # awg_tweezer.V_TWEEZER_PAINT_MIN: painting off
# V_PD1_MAX_HOST = 4.5           # PID1 setpoint guard of this file (library end is 8.4 V; this file never needs more than V_LOAD)
V_PD1_MAX_HOST = 8.4           # AmJ 11-25: the library load (8.4 V) must pass; nothing above the library value
V_PD2_MAX_HOST = 9.0           # PID2 setpoint guard (PD2 saturates at 9.86 V)
# X_MOD_MAX_UM = 0.15            # FM guard (0.28 um true lost every atom on 10-20)
X_MOD_MAX_UM = 0.15 * (1.380 / 1.620)   # 0.128 um; FM guard, same tone excursion as before the new map (X_PER_F 1.620e-11 -> 1.380e-11, #101333-101338), 2026-12-01; the 0.28 um above is on the 1.620 map
AM_DEPTH_MAX = 0.20            # AM guards
AM_PEAK_AMP_MAX = 0.6
N_AWG_STEPS_MAX = 20000        # validated AWG program length per shot
T_MOD_MAX = 0.5
# ======================= CONFIG (E0 bench) =======================
STAGE = 'pid1'          # 'pid1': unpainted load -> unpainted evap 1 to V_MEAS_PID1 ; 'pid2': evap 1 to V1_HANDOFF, then evap 2 (PID2) to V2_END
# V_LOAD = 1.0               # PID1 V, unpainted load ramp 0 -> V_LOAD (0.19 s)
# V_LOAD = 2.0               # #97114, 2026-11-25: the bench's pre-registered C3 check FAILED on its counted re-read (plan Amendment H) -> load 2.0 V and re-bench (plan E0 row)
V_LOAD = None               # AmJ 11-25: the LIBRARY load, read from ExptParams in prepare(); never set here (user rule)
# V_MEAS_PID1 = 0.15         # pid1: PID1 setpoint after evap 1 (>= V_LOAD: no evap 1)
# V_MEAS_PID1 = 0.30         # AmJ 11-25: E1 measuring depth = the library evap-1 curve stopped at 0.30 V (fallback ladder 0.50, then 1.00 V)
# V_MEAS_PID1 = 0.50         # AmK 11-25: bench 97122 (0.30 V) FAILED "no reference cloud found" -> pre-registered fallback, one ladder step up (next: 1.00 V); library curve stopped at 0.50 V (t_stop 0.2419 s)
V_MEAS_PID1 = 0.30         # AmL 11-25: Amendment L supersedes AmK's 0.50 V before any 0.50 V data; the painted library curve stopped at 0.30 V (t_stop 0.2719 s)
V1_HANDOFF = 0.16          # pid2: PID1 setpoint at the end of evap 1 (the library's rampdown end)
V2_END = 0.85              # pid2: PD2 setpoint at the end of evap 2 [V] (library end point)
# T_EVAP1 = 0.3              # s
T_EVAP1 = None             # AmJ 11-25: set in prepare() by _evap1_truncation (library curve stopped at the depth)
T_EVAP2 = 0.3              # s
T_HOLD = 0.05              # s, at 182 A before the modulation
T_TOF = 1.5e-3              # s
N_REFS = 2                 # zero-amplitude reference values (f_mod_abs = -1 ... -N_REFS), each repeated N_REPEATS times
N_REPEATS = 3
WARMUP_SHOTS = 5           # user 11-23
# X_MOD_UM = 0.03
X_MOD_UM = 0.03 * (1.380 / 1.620)   # um at the atoms, same tone excursion as before the new map (X_PER_F 1.620e-11 -> 1.380e-11, #101333-101338), 2026-12-01
T_MOD = 0.1               # FM
T_MOD_RAMP = 0.02
AM_DEPTH = 0.15           # E5 drive (design E0: AM at 0.4 s, dt 20 us)
AM_T_MOD = 0.4
AM_T_MOD_RAMP = 0.05
AM_DT = 20.e-6
BENCH_TIMERS = True       # class-level timing wrappers around the AWG RPCs; set False if the offline compile refuses them
# F_GRID_HZ = np.array([300., 2755.])   # Hz; both kinds (FM 2 + AM 2 + 2 refs each, 3 repeats = 24 shots); 300 Hz also tests the slope floor
# F_GRID_HZ = np.array([300., 4133.])   # Hz # AmJ 11-25: 4133 = the E1 f_pred at 0.30 V; 300 Hz tests the slope floor
# F_GRID_HZ = np.array([300., 5452.])   # Hz # AmK 11-25: 5452 = the E1 f_pred at 0.50 V; 300 Hz tests the slope floor
F_GRID_HZ = np.array([300., 4133.])   # Hz # AmL 11-25: the E1 f_pred at 0.30 V; 300 Hz tests the slope floor
GRID_INPUT_CONFIRMED = True
# ======================= end CONFIG =======================


class trap_freq_BENCH(EnvExperiment, Base):

    def prepare(self):
        Base.__init__(self,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      setup_camera=True,
                      save_data=True,     # physicist review 11-25: saved (labelled BENCH) so the FIRST CHECK is read by rule, not by eye
                      warmup_shots=WARMUP_SHOTS)

        if not GRID_INPUT_CONFIRMED:
            raise RuntimeError('GRID_INPUT_CONFIRMED is False: the grid centre in the config block is a PLACEHOLDER from the '
                               'design; set it from the earlier result named next to it, then set GRID_INPUT_CONFIRMED = True')

        # ---- unpainted base: painting DAC stays at -4.985 V (V_PAINT_MIN) the whole shot ----
        # self.p.v_hf_tweezer_paint_amp_max = V_PAINT_MIN
        # AmL 11-25: v_hf_tweezer_paint_amp_max is the LIBRARY value (painted load + evap); not set here
        self.p.img_f1m1 = 1.
        self.p.amp_imaging = 0.2
        self.p.t_mot_load = 1.0
        self.p.t_tof = T_TOF
        # self.p.t_hf_tweezer_1064_ramp = 0.19
        # AmJ 11-25: load ramp time = the library value (0.19 s today), not set here
        # self.p.i_hf_tweezer_evap1_current = 193.0
        # AmJ 11-25: evap-1 field = the library value (193.0 A today), not set here
        # self.p.v_pd_hf_tweezer_1064_ramp_end = V_LOAD
        global V_LOAD                # AmJ 11-25: the user's load rule -- the library load, read from params, never changed
        V_LOAD = float(self.p.v_pd_hf_tweezer_1064_ramp_end)
        self._lib_v2_end = float(self.p.v_pd_hf_tweezer_1064_rampdown2_end)   # AmL 11-25: library evap-2 end, before this file writes it
        self._lib_t2 = float(self.p.t_hf_tweezer_1064_rampdown2)               # AmL 11-25: library evap-2 time
        self._lib_vam = float(self.p.v_hf_tweezer_paint_amp_max)              # AmL 11-25: library painting amplitude
        self._evap1_truncation()     # library evap-1 curve, stopped at the depth (reads the library evap-1 params first)
        # self.p.t_hf_tweezer_1064_rampdown = T_EVAP1
        # AmJ 11-25: set by _evap1_truncation
        if STAGE == 'pid1':
            self.p.do_evap2 = 0.
            self.p.v_pd_hf_tweezer_1064_rampdown_end = min(V_MEAS_PID1, V_LOAD)
            self.p.skip_evap1 = 1. if V_MEAS_PID1 >= V_LOAD else 0.
            self.p.v_pd_hf_tweezer_1064_rampdown2_end = -1.
        else:
            self.p.do_evap2 = 1.
            self.p.v_pd_hf_tweezer_1064_rampdown_end = V1_HANDOFF
            self.p.skip_evap1 = 0.
            self.p.v_pd_hf_tweezer_1064_rampdown2_end = V2_END
        self.p.t_hf_tweezer_1064_rampdown2 = T_EVAP2
        # evap 2: W2a's own loop (the library's tweezer.ramp(low_power=True) cannot take run params). The handoff start is
        # the library's: map(PID1 held) x fraction_hf_tweezer_evap2_start. Painting held constant (W2a evap2_paint_mode = 0,
        # v_paint_evap2 = 100 = hold): mode 1 divides by (vam - vmin) = 0 here and is not implemented in this file.
        import kexp.calibrations.tweezer as tweezer_cal
        self.p.cal_slope = float(tweezer_cal.vpd2_per_vpd1_slope)
        self.p.cal_intercept = float(tweezer_cal.v_pd2_y_intercept)
        self.p.v_pd2_zero = 0.030          # PD2 dark level (87438 / 10-22)
        self.p.evap2_tau_frac = 1. / 3.
        self.p.evap2_paint_mode = 0.
        self.p.v_paint_evap2 = 100.
        self.N_handoff_reads = 10
        self.p.t_handoff_read_margin = 2.e-3
        self.p.t_tweezer_hold = T_HOLD
        self.p.t_tweezer_mod = T_MOD
        self.p.t_tweezer_mod_ramp = T_MOD_RAMP
        self.p.x_tweezer_pos_mod = X_MOD_UM * 1.e-6      # m (um at the atoms, X_PER_F 13.8 um/MHz)
        self.p.amp_tweezer_mod_depth = AM_DEPTH
        self.p.t_am_dt = float(self.p.t_tweezer_amp_ramp_dt) if AM_DT is None else float(AM_DT)   # explicit: the dt passed
        self.p.t_tweezer_mod_am = AM_T_MOD
        self.p.t_tweezer_mod_ramp_am = AM_T_MOD_RAMP
        self.p.mod_kind = 0.                # 0 = FM, 1 = AM (scanned)
        self.p.f_mod_abs = -1.             # <= 0: zero-amplitude reference (armed + triggered identically)

        # per-shot records. pd1/pd2_handoff = the servo PDs read just before the hold (10 reads) = the power the atoms see
        # during the modulation (W2a read them before the field ramp; moved after the 30 ms settle, see the header)
        self.data.pd1_handoff = self.data.add_data_container(1)
        self.data.pd2_handoff = self.data.add_data_container(1)
        self.data.pd1_handoff_std = self.data.add_data_container(1)
        self.data.pd2_handoff_std = self.data.add_data_container(1)
        self.data.v2_start = self.data.add_data_container(1)
        self.data.v2_end = self.data.add_data_container(1)
        self.data.evap2_done = self.data.add_data_container(1)
        self.data.f_mod_applied = self.data.add_data_container(1)     # Hz as programmed; 0 for a reference
        self.data.x_mod_applied = self.data.add_data_container(1)
        self.data.depth_applied = self.data.add_data_container(1)
        self._ho = np.zeros(4)
        self._ev = np.zeros(3)

        self.p.N_repeats = N_REPEATS
        self.xvar('f_mod_abs', np.concatenate([-np.arange(1., N_REFS + 1.), np.asarray(F_GRID_HZ, dtype=float)]))

        self.xvar('mod_kind', np.array([0., 1.]))
        self._check_limits()
        self._check_stage()
        self._check_mod()
        self.finish_prepare(shuffle=True)
        self._t_arm_mu = np.int64(0)
        self._t_trig_mu = np.int64(0)
        if BENCH_TIMERS:
            self._install_bench_timers()

    def _install_bench_timers(self):
        """BENCH ONLY: wrap the trap's AWG write / compute methods so each prints its host wall time (the async write RPC runs on
        the host while the kernel continues; compare it with the arm->trigger interval the kernel prints)."""
        import time, functools
        try:
            from waxx.control.tweezer.spectrum_DDS_tweezer import TweezerTrap
        except Exception as e:
            print('[bench] could not import TweezerTrap, no write timing:', e)
            return
        for name in ('write_move', 'write_amp_ramp', 'compute_sine_amplitude_modulation', 'compute_sinusoidal_modulation'):
            orig = getattr(TweezerTrap, name, None)
            if orig is None or getattr(orig, '_bench_wrapped', False):
                continue
            def make(orig, name):
                @functools.wraps(orig)
                def timed(trap, *a, **k):
                    t0 = time.time()
                    r = orig(trap, *a, **k)
                    print(f'[bench] {name}: {1e3*(time.time()-t0):.1f} ms host time, {getattr(trap, "_N", -1)} AWG steps', flush=True)
                    return r
                timed._bench_wrapped = True
                return timed
            setattr(TweezerTrap, name, make(orig, name))
        print('[bench] AWG write / compute timers installed (class-level wrappers, this process only)')

    @rpc
    def bench_slope_check(self, f_mod: TFloat, mod_kind: TFloat, is_ref: TBool):
        """BENCH ONLY (host RPC, called right after the arm): the AWG minimum frequency slope against the peak FM slope
        2 pi f df of this shot, and how many written slopes were raised to the minimum."""
        trap = self.tweezer.traps[0]
        try:
            smin = float(trap.dds.avail_freq_slope_step())
        except Exception as e:
            print('[bench] avail_freq_slope_step() failed:', repr(e), flush=True)
            return
        if mod_kind > 0.5:
            print(f'[bench] AM shot f {f_mod:.0f} Hz ref={bool(is_ref)}: avail_freq_slope_step = {smin:.4g} Hz/s (slope check is for FM)', flush=True)
            return
        x_m = 0. if is_ref else float(self.p.x_tweezer_pos_mod)
        df = x_m / abs(trap.x_per_f)
        peak = 2. * np.pi * f_mod * df
        v = np.asarray(trap.values[0:trap._N], dtype=float)
        n_floor = int(np.sum((np.abs(v) <= smin * 1.000001) & (v != 0.)))
        ratio = smin / peak if peak > 0 else float('nan')
        print(f'[bench] FM f {f_mod:.0f} Hz x {x_m*1e6:.3f} um ref={bool(is_ref)}: slope floor {smin:.4g} Hz/s, peak slope {peak:.4g} Hz/s, '
              f'floor/peak = {100.*ratio:.4f} % (design: < 1 %), steps at the floor {n_floor}/{trap._N}', flush=True)

    @kernel
    def _slack(self, tag):
        aprint("[bench] RTIO slack (ms) at:", tag, self.core.mu_to_seconds(now_mu() - self.core.get_rtio_counter_mu()) * 1.e3)

    def _evap1_truncation(self):
        """AmJ 11-25 (user's load rule): evap 1 is the LIBRARY's PID1 curve -- load v_pd_hf_tweezer_1064_ramp_end, end
        v_pd_hf_tweezer_1064_rampdown_end, time t_hf_tweezer_1064_rampdown, tau = t/3 (exponential_ramp's default, as
        cooling.py calls it) -- STOPPED where it reaches the measuring depth (truncated, not re-ended). An exponential with a
        fixed tau is fixed by two points, so exponential_ramp(t_stop, v_load, v_stop, tau_lib) is that curve up to t_stop.
        Library values are read here, before this file sets any evap-1 param. Sets T_EVAP1 (global) and the run params."""
        global T_EVAP1
        t_lib = float(self.p.t_hf_tweezer_1064_rampdown)
        v_end_lib = float(self.p.v_pd_hf_tweezer_1064_rampdown_end)
        tau = t_lib / 3.
        v_stop = V_MEAS_PID1 if STAGE == 'pid1' else V1_HANDOFF
        if not (v_end_lib - 1.e-9 <= v_stop <= V_LOAD + 1.e-9):
            raise ValueError(f'evap-1 stop {v_stop} V must lie in [library end {v_end_lib} V, load {V_LOAD} V]: never '
                             'evaporate further than the library, never above the load')
        E = np.exp(-t_lib / tau)
        q = (v_stop - v_end_lib) / (V_LOAD - v_end_lib)
        T_EVAP1 = float(-tau * np.log(E + q * (1. - E)))      # 0 when v_stop = V_LOAD (no evap 1); t_lib when v_stop = lib end
        self.p.t_evap1_lib = t_lib
        self.p.v_evap1_end_lib = v_end_lib
        self.p.tau_hf_tweezer_evap1 = tau
        self.p.t_hf_tweezer_1064_rampdown = T_EVAP1 if T_EVAP1 > 0. else t_lib
        print(f'[AmJ] load {V_LOAD} V (library); evap 1 = library curve {V_LOAD} -> {v_end_lib} V in {t_lib} s (tau {tau:.4f} s), '
              f'stopped at {v_stop} V after {T_EVAP1:.4f} s ({t_lib - T_EVAP1:.4f} s of the library ramp not run)')

    def _check_mod(self):
        # BENCH: both drives, guards as the FM and AM files
        if not (0. < X_MOD_UM <= X_MOD_MAX_UM) or not (0. < AM_DEPTH <= AM_DEPTH_MAX):
            raise ValueError('X_MOD_UM / AM_DEPTH outside the guards')
        fa = np.asarray(F_GRID_HZ, dtype=float)
        dt_fm = float(self.p.t_tweezer_movement_dt)
        dt_am = float(self.p.t_am_dt)
        if fa.max() * dt_fm > 0.25 or fa.max() * dt_am > 0.155:
            raise ValueError('highest modulation frequency has too few AWG steps per period')
        if T_MOD / dt_fm > N_AWG_STEPS_MAX or AM_T_MOD / dt_am > N_AWG_STEPS_MAX:
            raise ValueError('> 20000 AWG steps')
        amp0 = float(np.atleast_1d(self.p.amp_tweezer_list)[0])
        if amp0 * (1. + AM_DEPTH) > AM_PEAK_AMP_MAX:
            raise ValueError('AM peak AWG amplitude above the guard')
        print(f'[bench] FM {T_MOD} s ({T_MOD/dt_fm:.0f} steps) and AM {AM_T_MOD} s ({AM_T_MOD/dt_am:.0f} steps of {dt_am*1e6:.0f} us), '
              f'f_mod {fa.min():.0f}-{fa.max():.0f} Hz, {N_REPEATS} repeats = {2*(len(fa)+N_REFS)*N_REPEATS} shots (+ {WARMUP_SHOTS} warm-ups)')

    def _vals(self, key):
        """The values a param takes in this run: its scanned values if it is an xvar, else its fixed value."""
        sc = [np.atleast_1d(np.asarray(x.values, dtype=float)).ravel() for x in self.scan_xvars if x.key == key]
        if sc:
            return np.concatenate(sc)
        return np.atleast_1d(np.asarray(getattr(self.p, key), dtype=float)).ravel()

    def _check_limits(self):
        for key in ('i_hf_tweezer_load_current', 'i_hf_tweezer_evap1_current', 'i_hf_raman'):
            v = self._vals(key)
            if np.any(v > I_TWEEZER_STAGE_MAX):
                raise ValueError(f'{key} requests {v.max()} A > {I_TWEEZER_STAGE_MAX} A (tweezer-stage limit)')
        if abs(float(self.p.i_hf_raman) - 182.) > 1e-9:
            raise ValueError('this series runs at 182 A in |1,-1> (i_hf_raman must be 182)')

    def _check_stage(self):
        # W2a's guards refused do_evap2 = 1 with painting at V_min and (evap2_paint_mode = 1) divided by (vam - vmin) = 0.
        # RELAXED HERE, EXPLICITLY: evap 2 is allowed because the painting is held constant at V_min (mode 0, hold), and
        # mode 1 is not implemented in this file. Everything else of W2a's host guards is kept (power ranges, handoff map).
        # if abs(float(self.p.v_hf_tweezer_paint_amp_max) - V_PAINT_MIN) > 1e-9:
        #     raise ValueError('unpainted series: v_hf_tweezer_paint_amp_max must be -4.985 V')
        # AmL 11-25: painted load + evap as the library, painting ramped off to -4.985 V before the measurement
        if abs(float(self.p.v_hf_tweezer_paint_amp_max) - self._lib_vam) > 1e-9 or not (self._lib_vam > V_PAINT_MIN):
            raise ValueError('AmL: v_hf_tweezer_paint_amp_max must be the library value, above V_min (painted load)')
        if abs(float(self.p.v_tweezer_paint_rampdown_end1) - V_PAINT_MIN) > 1e-9 or not (float(self.p.t_tweezer_paint_rampdown1) > 0.):
            raise ValueError('AmL: the painting ramp-off must end at -4.985 V over t_tweezer_paint_rampdown1 > 0 (library 45 ms)')
        if float(self.p.evap2_paint_mode) != 0. or float(self.p.v_paint_evap2) != 100.:
            raise ValueError('evap 2 must hold the painting at -4.985 V (evap2_paint_mode 0, v_paint_evap2 100)')
        if STAGE not in ('pid1', 'pid2'):
            raise ValueError("STAGE must be 'pid1' or 'pid2'")
        if not (0.035 < V_LOAD <= V_PD1_MAX_HOST):
            raise ValueError(f'V_LOAD {V_LOAD} outside (0.035, {V_PD1_MAX_HOST}] V')
        # if not (0.05 <= T_EVAP1 <= 3. and 0.05 <= T_EVAP2 <= 3.):
        if not ((T_EVAP1 == 0. or 0.05 <= T_EVAP1 <= 3.) and 0.05 <= T_EVAP2 <= 3.):   # AmJ 11-25: 0 = no evap 1
            raise ValueError('T_EVAP1 / T_EVAP2 outside [0.05, 3] s')
        if STAGE == 'pid1':
            if not (0.035 < V_MEAS_PID1 <= V_LOAD):   # AmJ 11-25: (was: > 0.035 only)
                raise ValueError('V_MEAS_PID1 must be > 0.035 V')
            self.p.v2_start_lib = -1.
            print(f'[stage] PID1 point (AmL: painted library load + evap 1, painting ramped off): load 0 -> {V_LOAD} V (0.19 s), '
                  + ('no evap 1' if V_MEAS_PID1 >= V_LOAD else f'painted (library) evap 1 {T_EVAP1} s -> {V_MEAS_PID1} V, painting ramped off'))
        else:
            if not (0.035 < V1_HANDOFF <= V_LOAD):
                raise ValueError('V1_HANDOFF must be in (0.035, V_LOAD]')
            z = float(self.p.v_pd2_zero)
            v2s = (self.p.cal_slope * V1_HANDOFF + self.p.cal_intercept) * float(self.p.fraction_hf_tweezer_evap2_start)
            if not (0.1 <= v2s <= V_PD2_MAX_HOST):
                raise ValueError(f'PID2 start {v2s:.3f} V outside [0.1, {V_PD2_MAX_HOST}] V')
            if not (0.02 < V2_END <= v2s + 1.e-9) or V2_END <= z + 5.e-3:
                raise ValueError(f'PID2 end {V2_END} V must be in (max(0.02, v_pd2_zero + 5 mV), start {v2s:.3f}]')
            # AmL 11-25: a PID2 point is the library sequence exactly (prepare_hf_tweezers): its evap params must be the library's
            if abs(V1_HANDOFF - float(self.p.v_evap1_end_lib)) > 1e-9 or abs(V2_END - self._lib_v2_end) > 1e-9 \
                    or abs(T_EVAP2 - self._lib_t2) > 1e-9:
                raise ValueError('AmL: PID2 points run the library prepare_hf_tweezers: V1_HANDOFF / V2_END / T_EVAP2 must equal '
                                 f'the library ({self.p.v_evap1_end_lib}, {self._lib_v2_end}, {self._lib_t2})')
            self.p.v2_start_lib = float(v2s)
            print(f'[stage] PID2 point (AmL: library prepare_hf_tweezers, painted, + ramp_down_painting): load {V_LOAD} V, painted evap 1 -> PID1 {V1_HANDOFF} V, evap 2 (PID2) {v2s:.3f} -> '
                  f'{V2_END} V over {T_EVAP2} s (map PD2 = {self.p.cal_slope:.4g} * PD1 + {self.p.cal_intercept:.4g})')

    @kernel
    def read_handoff_pds(self):
        """N_handoff_reads reads of both servo PDs at the current (held) power -> self._ho = (pd1, pd1 std, pd2, pd2 std).
        A Sampler read blocks until its timestamp, so the RTIO slack is ~0 afterwards; ends with break_realtime + margin."""
        n = self.N_handoff_reads
        s1 = 0.
        q1 = 0.
        s2 = 0.
        q2 = 0.
        for i in range(n):
            self.core.break_realtime()
            v1, v2 = self.tweezer.read_pds()
            s1 += v1
            q1 += v1 * v1
            s2 += v2
            q2 += v2 * v2
        self.core.break_realtime()
        delay(self.p.t_handoff_read_margin)
        m1 = s1 / n
        m2 = s2 / n
        self._ho[0] = m1
        self._ho[1] = self._std(q1, m1, n)
        self._ho[2] = m2
        self._ho[3] = self._std(q2, m2, n)

    @portable
    def _std(self, sum_sq, mean, n) -> TFloat:
        if n < 2:
            return 0.
        var = (sum_sq - n * mean * mean) / (n - 1)
        if var < 0.:
            var = 0.
        return var ** 0.5

    @kernel(flags={"fast-math"})
    def evap2(self):
        """Tweezer evap 2 on PID2 (W2a's loop, painting held): handoff = tweezer._ramp_begin(v2s, True, DAC_SECONDARY, dt)
        as the library does it, then the exponential ramp, power and (constant) painting latched on one LDAC edge per step."""
        z = self.p.v_pd2_zero
        v1h = self.tweezer.pid1_dac.v
        v2s = (self.p.cal_slope * v1h + self.p.cal_intercept) * self.p.fraction_hf_tweezer_evap2_start
        v2e = self.p.v_pd_hf_tweezer_1064_rampdown2_end
        if (v2s < 0.05) or (v2s > 9.0) or (v2e < 0.02) or (v2e > v2s + 1.e-6) or (v2e <= z + 5.e-3):
            aprint("[evap2] PID2 start", v2s, "/ end", v2e, "V outside the allowed range: evap 2 SKIPPED in this shot")
            return
        self._ev[0] = v2s
        self._ev[1] = v2e
        self._ev[2] = 1.

        t = self.p.t_hf_tweezer_1064_rampdown2
        n_steps = self.p.n_tweezer_ramp_steps
        tau = t * self.p.evap2_tau_frac
        pv = self.tweezer.paint_amp_dac.v      # held (= -4.985 V): evap2_paint_mode 0, v_paint_evap2 = hold

        a, k, e_end = exponential_coeffs(t, v2s, v2e, n_steps, tau)
        e = 1.
        dt_mu = self.core.seconds_to_mu(t / n_steps)

        self.tweezer._ramp_begin(v2s, True, DAC_SECONDARY, dt_mu)

        t_mu = now_mu()
        for i in range(n_steps):
            at_mu(t_mu)
            v = v2e + a * (e - e_end)
            self.tweezer._set_pd(v, DAC_SECONDARY)
            self.tweezer.paint_amp_dac.set(pv, load_dac=False)
            self.tweezer._load_pd(DAC_SECONDARY)
            e *= k
            t_mu += dt_mu
        at_mu(t_mu)
        self.tweezer._ramp_end(v2e, DAC_SECONDARY)

    @kernel
    def prep_unpainted(self):
        """The library prepare_hf_tweezers sequence (as W2a's copy of it, mirroring cooling.py today: switch_d2_2d(1), the
        tweezer-load diagnostic trigger and the pickoff trigger are commented out there), with an UNPAINTED load to V_LOAD,
        unpainted evap 1 (PID1) and, for a PID2 point, W2a's evap 2 loop. Ends with the servo-PD power record, ~7 ms."""
        if self.p.do_evap2 == 1.:
            # AmL 11-25: a PID2 point = cooling.py prepare_hf_tweezers(do_tweezer_evap_2=True, ramp_down_painting=True), unchanged
            # (painted load, painted evap 1 + evap 2, 182 A + PID, 30 ms, the 45 ms painting ramp-off)
            self.prepare_hf_tweezers(do_tweezer_evap_2=True, ramp_down_painting=True)
            self._ev[0] = self.p.v2_start_lib
            self._ev[1] = self.p.v_pd_hf_tweezer_1064_rampdown2_end
            self._ev[2] = 1.
            self.read_handoff_pds()
            return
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

        self.set_shims(0., 0., 0.)

        self.lightsheet.exponential_ramp(t=self.p.t_hf_lightsheet_rampdown,
                                         v_start=self.p.v_pd_lightsheet_rampup_end,
                                         v_end=self.p.v_pd_hf_lightsheet_rampdown_end)

        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp,
                                    i_end=self.p.i_hf_tweezer_load_current)

        self.tweezer.on()          # painting_off: painting DAC at -4.985 V
        self.tweezer.exponential_ramp(t=self.p.t_hf_tweezer_1064_ramp,
                                      v_start=0.,
                                      v_end=self.p.v_pd_hf_tweezer_1064_ramp_end,
                                      # paint=False,
                                      paint=True, keep_trap_frequency_constant=False,   # AmL 11-25: the library's painted load (cooling.py prepare_hf_tweezers)
                                      tau=-self.p.t_hf_tweezer_1064_ramp / 3)
        # self.diag.img_tweezer_load_x.trigger()   # commented in cooling.py's prepare_hf_tweezers today

        self.lightsheet.exponential_ramp(t=self.p.t_lightsheet_rampdown3,
                                         v_start=self.p.v_pd_hf_lightsheet_rampdown_end,
                                         v_end=self.p.v_pd_lightsheet_rampdown3_end)
        if self.p.v_pd_lightsheet_rampdown3_end == 0.:
            self.lightsheet.off()

        self.outer_coil.ramp_supply(t=self.p.t_feshbach_field_ramp2,
                                    i_end=self.p.i_hf_tweezer_evap1_current)

        # tweezer evap 1, PID1 -- AmL 11-25: PAINTED as the library (was: UNPAINTED, painting DAC untouched)
        if self.p.skip_evap1 != 1.:
            self.tweezer.exponential_ramp(t=self.p.t_hf_tweezer_1064_rampdown,
                                          v_start=self.p.v_pd_hf_tweezer_1064_ramp_end,
                                          v_end=self.p.v_pd_hf_tweezer_1064_rampdown_end,
                                          tau=self.p.tau_hf_tweezer_evap1,   # AmJ 11-25: the LIBRARY tau (t_lib/3), so the ramp is the library curve, truncated
                                          # paint=False)
                                          paint=True, keep_trap_frequency_constant=True,   # AmL 11-25: the library's painted evap 1
                                          paint_exponent=self.p.paint_amp_exponent_hf_tweezer)   # (law (P/P_load)**e, v_pd_max = the load, as cooling.py)
        self._slack("after evap 1 (PID1)")
        self._ev[0] = -1.
        self._ev[1] = -1.
        self._ev[2] = 0.
        if self.p.do_evap2 == 1.:
            # self.pd_scope_pulse()
            # self.evap2()
            pass   # AmL 11-25: unreachable (PID2 points return above, via the library)
        self._slack("after evap 2 (if any), before the field ramp")
        self.diag.img_tweezer_evap_x.trigger()      # diagnostic frame after the last evap ramp (cooling.py)

        self.dac.supply_current_2dmot.set(v=0.)

        self.outer_coil.ramp_supply(t=20.e-3,
                                    i_end=self.p.i_hf_raman)
        self.outer_coil.start_pid()
        delay(30.e-3)
        # AmL 11-25: the library's own painting ramp-off, as prepare_hf_tweezers(ramp_down_painting=True) does it after the
        # 30 ms (cooling.py ramp_down_painting: linear over t_tweezer_paint_rampdown1 = 45 ms, n = 1000, to
        # v_tweezer_paint_rampdown_end1 = -4.985 V); here from ~-4.83 V at 0.30 V instead of ~-4.91 V at the library 0.16 V
        self.ramp_down_painting()

        # power record at the held power the modulation will see (10 reads; slack ~0 afterwards, ends with break_realtime + 2 ms)
        self.read_handoff_pds()
        self._slack("after the PD reads (read ends with break_realtime + 2 ms)")
    @kernel
    def pd_scope_pulse(self):
        self.ttl.pd_scope_trig.pulse(1.e-6)

    @kernel
    def warmup_kernel(self):
        # same preparation as scan_kernel, no imaging
        self.prep_unpainted()
        delay(self.p.t_tweezer_hold)
        self.tweezer.off()
        self.lightsheet.off()
        delay(self.p.t_tof)

    @kernel
    def put_records(self):
        self.data.pd1_handoff.put_data(self._ho[0])
        self.data.pd1_handoff_std.put_data(self._ho[1])
        self.data.pd2_handoff.put_data(self._ho[2])
        self.data.pd2_handoff_std.put_data(self._ho[3])
        self.data.v2_start.put_data(self._ev[0])
        self.data.v2_end.put_data(self._ev[1])
        self.data.evap2_done.put_data(self._ev[2])

    @kernel
    def scan_kernel(self):
        # arm the AWG modulation of trap 0 (starts on the next AWG trigger, after the hold), as W2a / the lab trap_frequency files
        f_m = self.p.f_mod_abs
        is_ref = f_m <= 0.
        t_mod = self.p.t_tweezer_mod
        t_ramp = self.p.t_tweezer_mod_ramp
        x_m = self.p.x_tweezer_pos_mod
        d_m = self.p.amp_tweezer_mod_depth
        is_am = self.p.mod_kind == 1.
        if is_am:
            t_mod = self.p.t_tweezer_mod_am
            t_ramp = self.p.t_tweezer_mod_ramp_am
        if is_ref:
            self.data.f_mod_applied.put_data(0.)
            self.data.x_mod_applied.put_data(0.)
            self.data.depth_applied.put_data(0.)
        else:
            self.data.f_mod_applied.put_data(f_m)
            if is_am:
                self.data.x_mod_applied.put_data(0.)
                self.data.depth_applied.put_data(self.p.amp_tweezer_mod_depth)
            else:
                self.data.x_mod_applied.put_data(self.p.x_tweezer_pos_mod * 1.e6)
                self.data.depth_applied.put_data(0.)
        if is_ref:
            f_m = 400.
            x_m = 0.
            d_m = 0.
        if is_am:
            self.tweezer.sine_amplitude_modulation(tweezer_idx=0,
                                                   t_mod=t_mod,
                                                   amp_mod_depth=d_m,
                                                   f_mod=f_m,
                                                   t_amod_ramp=t_ramp,
                                                   dt=self.p.t_am_dt,
                                                   trigger=False)
        else:
            self.tweezer.sine_move(tweezer_idx=0,
                                   t_mod=t_mod,
                                   x_mod=x_m,
                                   f_mod=f_m,
                                   t_xmod_ramp=t_ramp,
                                   trigger=False)
        delay(100.e-3)      # arm RPC sits at the shot start (sine_* does wait_until_mu(now_mu()) + a 25 ms AWG RPC delay)
        self._t_arm_mu = now_mu()
        self._slack("after arm + 100 ms")
        self.bench_slope_check(f_m, self.p.mod_kind, is_ref)
        self.core.break_realtime()
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.imaging.set_power(self.p.amp_imaging)
        self.slm.write_phase_mask_kernel(phase=self.p.phase_slm_mask)

        self.prep_unpainted()

        delay(self.p.t_tweezer_hold)
        self.put_records()
        self._slack("before trigger (after hold + records)")
        self._t_trig_mu = now_mu()
        self.tweezer.trigger()
        delay(t_mod)

        self.tweezer.off()

        delay(self.p.t_tof)

        self.ttl.pd_scope_trig3.pulse(1.e-6)
        self._slack("before abs_image")
        aprint("[bench] arm->trigger interval (s):", self.core.mu_to_seconds(self._t_trig_mu - self._t_arm_mu), "f_mod", f_m, "kind", self.p.mod_kind)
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
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath, restart_monitor=False)
