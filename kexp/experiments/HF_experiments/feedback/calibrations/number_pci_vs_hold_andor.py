from artiq.experiment import *
from artiq.language import delay
from kexp import Base, img_types, cameras
from kexp.experiments.HF_experiments.feedback.expt_params_feedback import ExptParams
from kexp.experiments.HF_experiments.feedback.calibrations.number_pci_hold import HoldPostEvap


class number_pci_vs_hold_andor(EnvExperiment, Base, HoldPostEvap):
    """Andor atom number vs the post-evaporation hold (2026-11-23, user
    request): the Andor half of the calibration of the far-detuned APD "number
    PCI" signal; the partner is number_pci_vs_hold_apd.py (same ExptParams,
    same preparation, same hold array and hold kernel from number_pci_hold.py).
    The APD pickoff blinds the Andor, so the two are separate runs.

    Per shot: the HF tweezer BEC (prepare_hf_tweezers), the shared hold, the
    common 1 ms, tweezer off, TOF 2.5 ms (user: "a sufficient TOF for accurate
    count, should be around 2.5 ms"), absorption image at the |1,-1> resonance
    (p.frequency_detuned_hf_f1m1). 8 holds x 8 repeats = 64 shots, 3 warm-ups.
    No camera gain is set (camera defaults).

    Differences from number_pci_vs_hold_apd.py that cannot be removed:
      - imaging detuning at shot start: f1m1 here, the far detuning there;
      - the SLM: flat mask here (setup_slm for absorption), the dispersive phase
        spot there (written in the APD shot); the APD run also sets the imaging
        power set point 2.0 V. The imaging light is off in both until after the
        hold (the SLM, detuning and set point act on the imaging path only);
      - the atoms are read at hold + 1 ms (APD read 0) vs released at hold +
        1 ms and imaged 2.5 ms later (this run); the APD run also shines 10
        reads on the atoms after that point, this run one pulse;
      - the APD stage is in there, out here (not touched by this file);
      - the APD run takes the empty and dark reads, this run the light and
        dark frames.

    End state: tweezer off in the kernel (abs_image); cleanup_scan_kernel
    resets the coils after each shot and after an RTIOUnderflow. On any other
    exception run()'s handler resets the coils and turns the tweezer and
    imaging off before re-raising.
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

        # post-evaporation hold, shared with the APD run
        self.add_hold_xvar()

        self.finish_prepare(shuffle=True)

    @kernel
    def scan_kernel(self):
        self.set_imaging_detuning(frequency_detuned=self.p.frequency_detuned_hf_f1m1)

        self.prepare_hf_tweezers()
        self.hold_post_evap()                  # shared hold, ends with the common 1 ms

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
            raise

    def analyze(self):
        import os
        expt_filepath = os.path.abspath(__file__)
        self.end(expt_filepath)
