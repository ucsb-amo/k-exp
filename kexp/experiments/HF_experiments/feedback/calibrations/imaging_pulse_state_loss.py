from artiq.experiment import *
from artiq.language import now_mu, at_mu, delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap
import numpy as np

# Cells: (imaging detuning of the pulses (Hz), PID set point (V), number of pulses). Cell 0 = no pulses (control).
# Lines at 182 A (stored): |1,-1> f1m1 -568 MHz; |1,0> ~ -568 + 110.2 = -457.8 MHz (kamo splitting 110.23 MHz).
# Points red of |1,-1> (-620, -720, -1019.5), at the midpoint (-519.5: blue of |1,-1>, red of |1,0>), blue of |1,0>
# (-400, -300, -219.5), the far read as used (-2019.5 at 2.0 V) and at the pulse power (0.20 V).
CELLS = [(-2019.5e6, 0.20, 0),          # 0 control: no pulses
         (-2019.5e6, 2.00, 20),         # 1 far read as used in the per-shot runs
         (-2019.5e6, 0.20, 20),
         (-1019.5e6, 0.20, 20),
         (-720.e6, 0.20, 20),
         (-620.e6, 0.20, 20),
         (-519.5e6, 0.20, 20),          # midpoint (the spin read)
         (-400.e6, 0.20, 20),
         (-300.e6, 0.20, 20),
         (-219.5e6, 0.20, 20)]
STATES = [0, 1]           # 0 up |1,-1> (no Raman pulse), 1 down |1,0> (pi, pulses, pi back)
N_REP = 6
T_HOLD = 0.300


class imaging_pulse_state_loss(EnvExperiment, Base, HoldPostEvap):
    """Loss of |1,0> ("down") vs |1,-1> ("up") atoms from imaging-light pulses, vs the pulses' detuning,
    counted on the Andor (absorption at the |1,-1> resonance) in every shot (user 2026-11-24).

    Why: run 96824 showed the far read after 5 midpoint reads at ~0.24 of its initial value for down atoms vs
    ~0.78 for up atoms, while right after the pulse the far read sees both alike (96831). Hypothesis (untested):
    light red of the |1,0> line (the midpoint is ~-60 MHz from it) photoassociates |1,0> pairs; light blue of a
    line does not. One-body scattering would hit both states about alike.

    Per shot: HF tweezer BEC + 300 ms hold (number_pci_hold); prep_raman; state: up = no pulse, down = pi
    (t_raman_pi_pulse + t_raman_pulse_offset); the cell's N pulses of 5 us, 30.672 us start to start, at the cell's
    detuning and set point (APD stage out; light reaches the atoms through the x path as for the APD runs);
    down arm: second pi pulse back to |1,-1>; imaging detuning back to the |1,-1> resonance and the camera set
    point; tweezer off, TOF 2.5 ms, absorption image on the Andor. The control cell (no pulses) measures the
    pi-pi return for the down arm. 10 cells x 2 states x 6 = 120 shots + 3 warm-ups, ~11 min.
    Raman and imaging pulses use the library pi time and offset at run time (check before submitting).

    End state: abs_image turns the tweezer off; cleanup_scan_kernel per shot / RTIOUnderflow; any other exception:
    run()'s handler resets the coils, tweezer, imaging and the raman shutter off, re-raises.
    """

    def prepare(self):
        Base.__init__(self,
                      save_data=True,
                      camera_select=cameras.andor,
                      imaging_type=img_types.ABSORPTION,
                      expt_params=ExptParams(),
                      warmup_shots=3,
                      mot_preload=True)
        self.p.t_tof = 2.5e-3
        self.p.t_hold_post_evap = T_HOLD
        self.p.t_img_pulse_loss = 5.e-6
        self.p.t_step_pulses_mu = 30672
        self.p.N_pulses_max = max(c[2] for c in CELLS)
        self.det_cells = [float(c[0]) for c in CELLS]
        self.amp_cells = [float(c[1]) for c in CELLS]
        self.n_cells = [int(c[2]) for c in CELLS]
        for det in sorted(set(self.det_cells)) + [self.p.frequency_detuned_hf_f1m1]:
            N = self.imaging._N_beatref_mult
            f_off = self.imaging.imaging_detuning_to_beat_ref(det) * N
            if f_off < self.imaging._frequency_minimum_beat or f_off / N > 400.e6:
                raise ValueError(f"detuning {det/1e6:.1f} MHz -> beat offset {f_off/1e9:.3f} GHz out of range")
        self.p.t_raman_pi_applied = self.p.t_raman_pi_pulse + self.p.t_raman_pulse_offset
        vals = np.repeat(np.array([2 * c + s for c in range(len(CELLS)) for s in STATES], dtype=float), N_REP)
        self.p.cell_state = 0.
        self.xvar('cell_state', vals)
        self.p.N_repeats = 1
        self.data.cell_applied = self.data.add_data_container(4)   # [cell, state, n pulses, detuning MHz]
        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        cs = int(self.p.cell_state + 0.5)
        cell = cs // 2
        state = cs - 2 * cell
        det = self.det_cells[cell]
        amp = self.amp_cells[cell]
        npul = self.n_cells[cell]
        self.data.cell_applied.put_data(float(cell), 0)
        self.data.cell_applied.put_data(float(state), 1)
        self.data.cell_applied.put_data(float(npul), 2)
        self.data.cell_applied.put_data(det * 1.e-6, 3)

        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)
        self.prepare_hf_tweezers()
        self.hold_post_evap()                      # 300 ms incl. the painting ramp-off, ends with 1 ms
        self.prep_raman()

        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)
        delay(5.e-6)

        # the imaging pulses at the cell's detuning and set point
        self.imaging.set_power(amp)
        self.imaging.step_detuning(det, 50.e-6)
        t = now_mu()
        for i in range(npul):
            self.imaging.pulse(self.p.t_img_pulse_loss)
            t += self.p.t_step_pulses_mu
            at_mu(t)
        delay(5.e-6)

        if state == 1:
            self.raman.pulse(self.p.t_raman_pi_applied)   # back to |1,-1> for the |1,-1> absorption count
        self.ttl.raman_shutter.off()

        # back to the |1,-1> resonance and the camera set point, then drop and image
        self.imaging.set_power(self.camera_params.amp_imaging)
        self.imaging.step_detuning(self.p.frequency_detuned_hf_f1m1, 100.e-6)
        delay(1.e-3)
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
            self.tweezer.off()
            self.imaging.off()
            self.ttl.raman_shutter.off()
            raise

    def analyze(self):
        import os
        self.end(os.path.abspath(__file__))
