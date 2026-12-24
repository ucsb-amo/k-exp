from waxx.control.cameras.camera_param_classes import CameraParams, BaslerParams, AndorParams, APDParams, PCOParams, img_types
from waxx.config.camera_id import camera_frame as camera_frame_waxx
from waxx.control.cameras.diagnostic_frame import (DiagnosticImage, DiagnosticCamera,
                                                  camera_trigger_ttl,
                                                  diagnostic_frame as diagnostic_frame_waxx)

from kexp.config.ttl_id import ttl_frame

# The TTL lines the cameras' trigger inputs are wired to. This frame only
# names them (trigger_ttl=_ttl.<line> below): the experiment resolves each
# onto its own, device-bound ttl frame with camera_trigger_ttl.
_ttl = ttl_frame()


class camera_frame(camera_frame_waxx):
    def __init__(self):

        self.setup()

        # Andor DU897_EXF vertical-clock settings. Dark-frame CIC sweep on
        # 2026-09-23 (EM gain 300, 10 us exposure, -63 C, 20 frames/config,
        # fixed threshold = gain-1 bias + 6 sigma):
        #   vs=0.5 us, +3 (old):    2.7e-2 events/pix/frame, readout 18.1 ms
        #   vs=0.3 us, Normal:       3.9e-4 events/pix/frame, readout 17.9 ms
        # 2026-09-24, runs 80707 (0.5 us/+3) vs 80708 (0.3 us/Normal), same
        # beam-only sequence: at 0.3 us / Normal the light frames contain NO
        # image (light - dark peak 38 ADU vs 9400 ADU), dark sigma drops to
        # read noise. The charge is not transferred at that clock, so the low
        # dark-frame count in the sweep was signal loss, not low CIC. Do not
        # use it. Beam check: tools/readout_clock_smear_test.py.
        # Frame gaps: readout 18.1 ms + keep-clean 3.9 ms + margin; 30 ms
        # validated at 0.5 us/+3 in run 80707 (no lost frames).
        self.andor = AndorParams(serial_number= '13445',
                                amp_absorption=.2, exposure_time_abs=10.e-6, em_gain_abs=300.,
                                amp_fluorescence=0.5, exposure_time_fluor=25.e-6, em_gain_fluor=1.,
                                amp_dispersive=0.2, exposure_time_dispersive=5.e-6, em_gain_dispersive=300.,
                                magnification=18.61, #104814+104815, 2026-12-20  # +/- 0.21 (fit SE only): zero-field free fall of a non-BEC
                                t_light_only_image_delay=30.e-3, # 2026-09-23
                                t_dark_image_delay=30.e-3, # 2026-09-23
                                hs_speed=0, preamp=2,
                                vs_speed=1, vs_amp=3, # restored 2026-09-24, run 80707/80708
                                baseline_clamp=1,
                                # 2026-09-26: run-owned fields; only these values are accepted for runs
                                trigger_mode="ext", frame_transfer=0,
                                sensor_roi=(0, 512, 0, 512, 1, 1),
                                trigger_ttl=_ttl.andor)

        # The APD sits behind the Andor's pickoff beamsplitter, and keeps
        # clocking the Andor trigger line so its imaging sequence is
        # bit-identical to an Andor run.
        self.apd = APDParams(amp_absorption=.2, exposure_time_abs=20.e-6,
                            amp_fluorescence=0.5, exposure_time_fluor=25.e-6,
                            amp_dispersive=0.2, exposure_time_dispersive=5.e-6,
                            t_light_only_image_delay=50.e-3,
                            t_dark_image_delay=50.e-3,
                            trigger_ttl=_ttl.andor)

        self.xy_basler = BaslerParams(serial_number='40316451',
                                    exposure_time_fluor = 1.e-3, amp_fluorescence=0.5,
                                    exposure_time_abs = 19.e-6, amp_absorption = 0.5, gain_abs=6.,
                                    exposure_time_dispersive = 100.e-6, amp_dispersive = 0.248,
                                    magnification=0.5,
                                    trigger_ttl=_ttl.basler)

        # Its own camera and settings, but triggered from the same TTL line as
        # the MOT basler (rewired by the user 2026-10-01; was ttl.z_basler): a
        # pulse on ttl.mot_basler_trigger reaches both. The diagnostic streams
        # (kexp.control.cameras.diagnostic_images) are siblings on that line.
        self.x_basler = BaslerParams(serial_number='40320384',
                                    exposure_time_fluor = 1.e-3, amp_fluorescence=0.5,
                                    exposure_time_abs = 19.e-6, amp_absorption = 0.248,
                                    exposure_time_dispersive = 100.e-6, amp_dispersive = 0.248,
                                    # magnification=0.75 (BaslerParams default, unverified)
                                    magnification=23.04, #104816-104822, 2026-12-20  # +/- 0.46: 3.45 um / 0.1498 um/px at the atoms, tweezer spot 99.06 +/- 0.53 px/MHz vs the cloud 17.25 +/- 0.27 px/MHz on the main camera at magnification 18.61. Effective, for the tweezer spot (camera probably defocused); 3.45 um pixel unchecked; user OK 12-20
                                    # magnification=24.67, #101333-101338, 2026-12-01  # +/- 0.72: 3.45 um / 0.1398 um/px at the atoms, tweezer spot 98.67 +/- 0.27 px/MHz vs Andor cloud 17.26 +/- 0.27 px/MHz at magnification 20.02. Effective, for the tweezer spot: assumes this camera is focused on the atom plane; the 3.45 um pixel is the default, unchecked for this camera
                                    trigger_source='Line2',
                                    trigger_ttl=_ttl.mot_basler_trigger)

        self.z_basler = BaslerParams(serial_number='40416468',
                                    exposure_time_fluor = 1.e-3, amp_fluorescence=0.5,
                                    exposure_time_abs = 19.e-6, amp_absorption = 1.0, gain_abs=30.,
                                    exposure_time_dispersive = 100.e-6, amp_dispersive = 0.248,
                                    # magnification=0.75 (BaslerParams default, unverified)
                                    magnification=1.655, # 3.45 um / 2.084 +/- .066 um/px at the atoms, tweezer tone step vs Andor #90582-90589, 2026-10-31. Effective: the 3.45 um pixel is the default, unchecked for this camera
                                    trigger_ttl=_ttl.z_basler)

        self.basler_2dmot = BaslerParams(serial_number='40277703',
                                         trigger_source='Line2',
                                         trigger_ttl=_ttl.basler_2dmot)

        # MOT fluorescence monitor, served by the beacon Basler server on kong
        # -- not on liveOD's bar. Used by the MOT viewer and by per-shot aux
        # grabs (kexp.control.cameras.camera_stream). Trigger wired to
        # ttl.mot_basler_trigger on Line2 (user, 2026-10-01). Sensor model
        # unverified: resolution/magnification are NOT trustworthy for this
        # entry (frame size is auto-detected at grab setup); pixel size
        # 3.45 um per user, 2026-09-30.
        self.mot_basler = BaslerParams(serial_number='40277706',
                                       trigger_source='Line2',
                                       trigger_ttl=_ttl.mot_basler_trigger,
                                       pixel_size_m=2.e-6)

        # acA640-750um: 8/10-bit sensor, no Mono12 -> Mono10p (uint16, 0..1023), 2026-11-14
        # self.apd_plane_camera = BaslerParams(serial_number='25618760',
        #                                      trigger_source='Line4',
        #                                      trigger_ttl=_ttl.apd_plane_camera,
        #                                      pixel_size_m=4.8e-6,
        #                                      pixel_format='Mono10p')

        # self.pco_edge = PCOParams(serial_number='7010807XXXX',
        #                           exposure_time=1.e-3,
        #                           # sensor_roi=(0, 2560, 0, 2160, 4, 4), # global reset mode, 2026-11-15
        #                           # sensor_roi=(960, 1600, 0, 2160, 1, 1), # global shutter mode, 2026-11-15
        #                           sensor_roi=(0, 2560, 0, 2160, 1, 1), # full frame, clean in global shutter, 2026-11-15
        #                           readout_rate='slow',
        #                           magnification=1.,
        #                           trigger_ttl="")

        self.cleanup()

cameras = camera_frame()


class diagnostic_frame(diagnostic_frame_waxx):
    """The reference frames every data-saving run takes (Base(diagnostic_images=True)),
    as ``self.diag``: the images the auxiliary cameras take every shot.

    image   one frame per shot of a ``cameras`` entry (which names its ``trigger_ttl``), saved
            under its attribute name. The sequence takes it with ``self.diag.<image>.trigger()``:
            ``t_offset`` (s) from the cursor, negative = before it. Its ``exposure_time`` (s),
            ``gain`` (dB) and ``roi`` ([x1, y1, x2, y2] sensor pixels); one not given is the
            entry's absorption exposure / gain, and the full frame (stored downsampled
            ``no_roi_downsample`` x). Optional: ``t_stage`` (s or an ExptParams name) -- the length
            of the stage it sits in, an image with |t_offset| longer is not taken; ``label`` and
            ``show`` ('image' | 'counts' | None) for the diagnostic viewer; ``max_exposure_time``
            (s) -- the longest exposure its timing allows: during a run an operator may override
            an image's gain from the Camera Viewer (that image shown alone with Frames, then
            Override...), and its exposure only up to this (none given: gain only).

    A camera's frame index is the order its images are assigned here: assign them in the
    order the sequence takes them. New image: one line here and its trigger() call in the
    sequence. Tag value changes with a run id."""

    def __init__(self):

        self.setup()

        # max_exposure_time (2026-12-17): the longest exposure an operator override may give
        # each image, from where it sits in the sequence at the default params (t_gm 3 ms,
        # t_d1cmot 10 ms, t_2dmot_prephase 150 ms): the frame stays inside the window it
        # documents and well clear of the next edge on its trigger line. Gain is overridable
        # on every image regardless.

        # values settled 2026-10-01 (runs 84546-84574). Offsets were ExptParams
        # t_diag_* until 2026-10-19; their history moved here with them.
        # Exposure / gain / ROI were per camera until 2026-10-20 (each image
        # now carries its camera's values, or its own where it had them).
        # The 2D-MOT and MOT baslers (Basler a2A3840-45um, rolling shutter)
        # expose a mid-sensor ROI ~15-40 ms AFTER the trigger edge: lead the
        # moment of interest by that much, and keep the scene static for the
        # ROI's row span (~16 ms). Edges on one trigger line >~50 ms apart.

        # 2D MOT: mot(), the 2D-MOT-only window before the push comes on
        # t = -10 ms saw the push on (84547-84556), 2026-10-01 -> -60 ms #84556, 2026-10-01
        self.img_2dmot = self.image(cameras.basler_2dmot, t_offset=-60.e-3, t_stage='t_2dmot_prephase', # not taken when the window is shorter
                                    exposure_time=3.5e-3, gain=20., roi=[1685, 741, 1959, 1022],
                                    max_exposure_time=5.e-3, # push on 62 ms after the edge, rolling ROI 15-56 ms
                                    label='2D MOT fluorescence', show='image')

        # xy basler: 19 us / 0 dB is the minimum; the MOT-beam frame still saturates at its bright edge
        # mot(): after the 3D beams come on
        self.img_mot_beams_xy = self.image(cameras.xy_basler, t_offset=5.e-3,
                                           exposure_time=19.e-6, gain=0., roi=[382, 398, 943, 755],
                                           max_exposure_time=1.e-3, # MOT beams just on; load >> 1 ms
                                           label='MOT beams')
        # gm(): after the D1 beams come on; 29 DN at 0 dB (84858-84867) -> its own gain
        self.img_gm_beams_xy = self.image(cameras.xy_basler, t_offset=0.25e-3,
                                          exposure_time=19.e-6, gain=18., roi=[382, 398, 943, 755],
                                          max_exposure_time=2.5e-3, # inside t_gm (3 ms) from 0.25 ms
                                          label='GM beams')

        # z basler: lightsheet frames dropped: this camera does not see the lightsheet (blank up
        # to 20 ms / 20 dB; they were 50 ms after the lightsheet ramp-up and 3 ms after evap 1,
        # 2 ms / 20 dB)
        self.img_mot_beams_z = self.image(cameras.z_basler, t_offset=5.e-3,
                                          exposure_time=19.e-6, gain=0., roi=[660, 300, 1260, 900],
                                          max_exposure_time=1.e-3, # MOT beams just on; load >> 1 ms
                                          label='MOT beams')
        self.img_gm_beams_z = self.image(cameras.z_basler, t_offset=0.,
                                         exposure_time=19.e-6, gain=0., roi=[660, 300, 1260, 900],
                                         max_exposure_time=2.5e-3, # inside t_gm (3 ms)
                                         label='GM beams')

        # MOT basler
        # mot(): before the load ends. t = -50 ms (2026-10-01) -> -150 ms #84561, 2026-10-01
        # (>= 100 ms from the GM edge); not taken for a load shorter than that
        # t = -150 ms -> -75 ms #105242+105246, 2026-12-24: inside the shortest in-shot load of the fast BEC (80 ms)
        self.img_mot = self.image(cameras.mot_basler, t_offset=-75.e-3, t_stage='t_mot_load',
                                  exposure_time=300.e-6, gain=3., roi=[1607, 632, 2541, 1711],
                                  max_exposure_time=20.e-3, # ends >= 70 ms before the load does
                                  label='MOT fluorescence', show='image')
        
        # end of cmot_d1(), where GM starts: 0.5 ms before GM end was blank, the ROI exposed after
        # GM (84546-84561) -> triggered 25 ms before GM starts #84561, 2026-10-01: a rolling
        # exposure across CMOT end, GM and the ramp start; blank at the MOT settings (max 1 DN,
        # 84858-84867): the whole GM at full gain
        # 3 ms, 30 dB -> 0.3 ms, 3 dB #105246, 2026-12-24: 3 ms / 30 dB saturates (105251), and the camera needs > 117 ms
        # after the MOT frame to change its settings (closer, it kept the MOT frame's)
        self.img_gm = self.image(cameras.mot_basler, t_offset=-25.e-3,
                                 exposure_time=300.e-6, gain=3., roi=[1668, 1049, 2373, 1767],
                                 max_exposure_time=10.e-3, # GM + ramp (~9 ms); dark after
                                 label='GM fluorescence', show='image')

        # x basler: shares the MOT basler's trigger line. ROI was [1511, 141, 1729, 788]; moved to
        # the realigned tweezer: full-sensor run 87302 put the beam at (x,y)=(749,519); ROI = pixels
        # above 5% of the full-power peak, padded 30 px (user OK'd the ROI change, 2026-10-19)
        # end of the tweezer ramp-up
        self.img_tweezer_load_x = self.image(cameras.x_basler, t_offset=0.,
                                             exposure_time=100.e-6, gain=1.,
                                             max_exposure_time=1.e-3, # before the evap ramps move
                                             roi=[1134, 158, 1599, 1150], #87302, 2026-10-19
                                             label='tweezer load', show=None)
        # end of the last tweezer evap
        self.img_tweezer_evap_x = self.image(cameras.x_basler, t_offset=1.e-3,
                                             exposure_time=300.e-6, gain=8.,
                                             max_exposure_time=1.e-3, # 1 ms after the last evap
                                             roi=[631, 95, 1099, 988], #87302, 2026-10-19
                                             label='tweezer evap', show=None)

        # tweezer beam position from the pickoff; shares the 2D-MOT basler's trigger line (2026-10-19)
        # end of the tweezer ramp-up, 1 ms after it (user, 2026-10-19; a 2 us offset briefly
        # set that day was a mix-up with the 2 us exposure)
        # self.img_tweezer_pickoff = self.image(cameras.tweezer_pickoff_basler, t_offset=1.e-3,
        #                                       exposure_time=2.e-6, gain=0., roi=[1799, 909, 2787, 1804],
        #                                       label='tweezer pickoff', show='image')

        # self.img_apd_plane = self.image(cameras.apd_plane_camera,
        #                                 exposure_time=5.e-3, gain=11.99,
        #                                 # roi=[0, 0, 640, 480],
        #                                 label='apd plane')

        self.cleanup()


diagnostic_cameras = diagnostic_frame()
