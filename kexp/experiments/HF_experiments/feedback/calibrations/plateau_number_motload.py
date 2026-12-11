from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import T_HOLD_FIXED, T_COMMON_AFTER
import numpy as np

# COPY of the reviewed plateau experiment (run 97119) with the starting-N knob changed from the pre-hold to the MOT load time (user
# 2026-11-25 ~17:0x: 'if that also changed temperature then the ending number might be dictated by density'; run it if there is a gap).
# Same arms, same timeline, same reader rules.
# Deterministic atom number after a plateau hold, read with the Andor (user 2026-11-25): after a hold in a lossy spin state long enough to
# reach the loss plateau, does the atom number drop to a value independent of the starting N? Also separates atom loss from heating, because the
# Andor counts atoms after TOF (the far read only saw a dispersive signal).
# Templates: imaging_pulse_state_loss.py (Andor absorption readout, TOF 2.5 ms, camera and warm-up setup, handler), f2m2_hold_apd.py (parking,
# one set() per arm, line trigger via prep_raman, handler order: reset_coils, raman.off, ...), number_pci_hold.py (hold timing).
# Far-read signal vs dark hold (relative to |1,-1>): |1,0> 0.60 at 100 us then ~0.3 plateau 300 us - 2 ms (run 97023);
# |2,-2> 0.66 at 300 us, ~0.45 from 0.45 - 2 ms, 0.25 at 5 ms (run 97061).
PRE_HOLD = 0.300                       # s, t_hold_post_evap FIXED at the standard feedback start (user 2026-11-25: separate density from temperature)
MOT_LOADS = [1.0, 0.4, 0.15]           # s, t_mot_load: the starting-N knob here (mot_preload OFF so t_mot_load is the whole load); evaporation
                                       # ends at the same depth, so the temperature should be ~fixed while N (and density) changes
PRE_HOLDS = [PRE_HOLD]                 # (kept for the guard below)
# (review 2026-11-25: 0.6 -> 1.0 s. 96816/96818 give N 2364 / 2095 / 1926 at 100 / 300 / 600 ms, an 18.5 % span, not the 25 % assumed (that was
#  0 -> 600 ms); 1.0 s is unmeasured, ~1700 by extrapolation (~28 % span). The control arm measures N at every pre-hold in this run.)
# arms: 0 |1,-1> control (no pulses); 1 |1,0> 0 hold (pi, park, set, pi back: no programmed wait); 2 |1,0> plateau (pi, park, 1 ms, set, pi back);
#       3 |2,-2> 0 hold (as 1); 4 |2,-2> plateau (pi, park, 2 ms, set, pi back)
ARM_STATE = [0, 1, 1, 2, 2]            # 0 none, 1 |1,0>, 2 |2,-2>
ARM_WAIT = [0., 0., 1.e-3, 0., 2.e-3]  # programmed dark wait between the two pi pulses (s); the measured dark time (incl. the two set() writes) is recorded
N_ARMS = len(ARM_STATE)
N_REP = 12
T_PARK_OFFSET = 1.5e6                  # Raman parked this far below the line (>= 1 MHz from every line), RF off: outside the pulses, incl. the dark wait
T_BEFORE_OP = 2.e-3                    # parked hold before the arm's set() (as f2m2_hold_apd.py)
T_SET_BUDGET = 25.e-6                  # timeline allowance per raman.set() write (4 per pulsed shot) inside the fixed operation window
T_AFTER_OP = 100.e-6                   # after the operation window, before the tweezer release
T_TOF = 2.5e-3                         # imaging_pulse_state_loss.py


class plateau_number_motload(EnvExperiment, Base):
    """Atom number after a dark hold in |1,0> or |2,-2> long enough to reach the loss plateau, vs the starting number, Andor absorption (2026-11-25).

    Shot: HF tweezer BEC; the pre-hold in |1,-1> (t_hold_post_evap 100 / 300 / 1000 ms: 2 ms, painting ramp-off 45 ms, plain delay; then 1 ms); prep_raman
    PARKED (line - 1.5 MHz of the arm's line, RF off, fraction_power_raman, line trigger); 2 ms parked hold; a fixed operation window starts: set(line);
    pi to the lossy state; set(park); the dark wait (0 / 1 ms / 2 ms programmed); set(line); pi back to |1,-1>; set(park); the window is padded to its
    fixed length (at_mu, forward only) so every arm has the same timeline; Raman shutter off; 100 us; tweezer off; TOF 2.5 ms; resonant absorption image
    on the Andor at frequency_detuned_hf_f1m1. NO imaging pulses before the image. APD stage out (cameras.andor, setup_camera default).
    The Raman DDS sits on a line only for the set() -> pulse gaps (review 2026-11-25: parked during the dark wait and after the return, user's rule).
    Arms: 0 |1,-1> control (no pulses, parked, same timeline); 1 |1,0> 0 hold; 2 |1,0> plateau (1 ms); 3 |2,-2> 0 hold; 4 |2,-2> plateau (2 ms).
    The 0-hold arms run the same writes as the plateau arms with no programmed wait: time in the lossy state = 2 pi + two set() writes (measured).
    Pulses: |1,0>: t_raman_pi_pulse + t_raman_pulse_offset at frequency_raman_transition; |2,-2>: t_raman_pi_pulse_1m1_2m2 + t_raman_pulse_offset at
    frequency_raman_transition_1m1_2m2; both at fraction_power_raman (0.25).
    Cells: 3 MOT loads x 5 arms x 12 = 180 shots (pre-hold fixed 300 ms) + 5 warm-ups, shuffled, ~17-18 min.
    Record per shot: data.cell_applied = [cell (= 5 * pre-hold index + arm), pre-hold (ms), arm, programmed dark wait (us), MEASURED dark time
    end of pi 1 -> start of pi 2 (us, 0 for the control), MEASURED operation duration before the padding (us)].
    End state: abs_image turns the tweezer off; cleanup_scan_kernel per shot / on RTIOUnderflow; any other exception: run()'s handler resets the
    coils, then the lightsheet, the Raman RF, tweezer, imaging and the Raman shutter off, and re-raises. Nothing hard to reverse is touched; no
    ExptParams write, no calibrates.
    """

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      expt_params=ExptParams(),
                      warmup_shots=5,
                      mot_preload=False)   # so t_mot_load sets the load (with the pre-load the in-shot load is the 0.1 s minimum)
        self.p.t_tof = T_TOF
        t_min = T_HOLD_FIXED + self.p.t_tweezer_paint_rampdown1
        for h in PRE_HOLDS:
            if h < t_min:
                raise ValueError(f"pre-hold {h * 1e3:.1f} ms shorter than the 2 ms + painting ramp-off ({t_min * 1e3:.1f} ms)")
        # range check of the imaging detuning (beat offset), as imaging_pulse_state_loss.py
        N = self.imaging._N_beatref_mult
        f_off = self.imaging.imaging_detuning_to_beat_ref(self.p.frequency_detuned_hf_f1m1) * N
        if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
            raise ValueError(f"detuning {self.p.frequency_detuned_hf_f1m1 / 1e6:.1f} MHz -> beat offset {f_off / 1e9:.3f} GHz out of range")
        # per-arm Raman line, pi time, park
        f10 = float(self.p.frequency_raman_transition)
        f22 = float(self.p.frequency_raman_transition_1m1_2m2)
        pi10 = float(self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset)
        pi22 = float(self.p.t_raman_pi_pulse_1m1_2m2 + self.p.t_raman_pulse_offset)
        if not (pi10 > 0. and pi22 > 0.):
            raise ValueError("non-positive pi time")
        if abs(f10 - f22) < 2. * T_PARK_OFFSET + 1.e6:
            raise ValueError("the two Raman lines are too close for the parking scheme")
        self.arm_line = [f10, f10, f10, f22, f22]            # arm 0 (control) is parked / set like the |1,0> arms but is never pulsed
        self.arm_pi = [pi10, pi10, pi10, pi22, pi22]
        self.arm_park = [f - T_PARK_OFFSET for f in self.arm_line]
        for pk in self.arm_park:
            if min(abs(pk - f10), abs(pk - f22)) < 1.e6:
                raise ValueError("park within 1 MHz of a Raman line")
        self.arm_pulsed = [0 if s == 0 else 1 for s in ARM_STATE]
        self.arm_wait = [float(w) for w in ARM_WAIT]
        # one fixed operation window for every arm: 2 pi + the longest wait + 4 set() allowances; padded forward with at_mu
        self.t_op_window = 2. * max(pi10, pi22) + max(ARM_WAIT) + 4. * T_SET_BUDGET
        self.p.t_before_op = T_BEFORE_OP
        self.p.t_after_op = T_AFTER_OP
        self.p.t_op_window = self.t_op_window
        # scan: pre-hold (outer) x arm, N_REP repeats
        self.p.t_hold_post_evap = PRE_HOLD
        self.p.t_mot_load = MOT_LOADS[0]
        self.p.arm_idx = 0.
        self.xvar('t_mot_load', np.array(MOT_LOADS))
        self.xvar('arm_idx', np.arange(N_ARMS, dtype=float))
        self.p.N_repeats = N_REP
        self.data.cell_applied = self.data.add_data_container(6)   # [cell, pre-hold ms, arm, programmed wait us, measured dark us, measured op us]
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        arm = int(self.p.arm_idx + 0.5)
        hold = self.p.t_hold_post_evap
        tl = self.p.t_mot_load
        ih = 2
        if tl > 0.7:
            ih = 0
        elif tl > 0.25:
            ih = 1
        t_wait = self.arm_wait[arm]
        t_pi = self.arm_pi[arm]
        self.data.cell_applied.put_data(float(ih * 5 + arm), 0)
        self.data.cell_applied.put_data(tl * 1.e3, 1)                 # column 1 = MOT load (ms) in this copy
        self.data.cell_applied.put_data(float(arm), 2)
        self.data.cell_applied.put_data(t_wait * 1.e6, 3)

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.prepare_hf_tweezers()
        # the pre-hold in |1,-1> (number_pci_hold.HoldPostEvap's timing, local because the hold is an xvar here)
        delay(T_HOLD_FIXED)
        self.ramp_down_painting()
        delay(hold - T_HOLD_FIXED - self.p.t_tweezer_paint_rampdown1)
        delay(T_COMMON_AFTER)

        self.prep_raman(frequency_transition=self.arm_park[arm], fraction_power=self.p.fraction_power_raman)   # parked, RF off
        delay(self.p.t_before_op)
        t_op0 = now_mu()
        t_dark = 0.
        if self.arm_pulsed[arm] == 1:
            self.raman.set(frequency_transition=self.arm_line[arm])    # to the line, right before the pulse
            self.raman.pulse(t_pi)                                     # to the lossy state
            t_a = now_mu()
            self.raman.set(frequency_transition=self.arm_park[arm])    # parked (RF off) for the dark wait
            delay(t_wait)                                              # dark wait (0 in the 0-hold arms)
            self.raman.set(frequency_transition=self.arm_line[arm])
            t_b = now_mu()
            self.raman.pulse(t_pi)                                     # back to |1,-1>
            self.raman.set(frequency_transition=self.arm_park[arm])    # parked again until the next shot's prep_raman
            t_dark = self.core.mu_to_seconds(t_b - t_a)
        t_op1 = now_mu()
        t_end = t_op0 + self.core.seconds_to_mu(self.t_op_window)
        if t_op1 < t_end:
            at_mu(t_end)                                               # same timeline for every arm (forward only; a longer op is recorded)
        self.data.cell_applied.put_data(t_dark * 1.e6, 4)
        self.data.cell_applied.put_data(self.core.mu_to_seconds(t_op1 - t_op0) * 1.e6, 5)
        self.ttl.raman_shutter.off()
        delay(self.p.t_after_op)

        self.tweezer.off()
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
            self.reset_coils()
            self.lightsheet.off()                 # an exception inside prepare_hf_tweezers can leave it on (review 2026-11-25)
            self.raman.off()                      # Raman RF switch, after the coils
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
