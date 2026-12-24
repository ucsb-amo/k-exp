import numpy as np

from artiq.experiment import *
from artiq.language.core import delay, parallel, sequential, delay_mu, now_mu

from waxa.data.run_info import RunInfo
from waxa.data.counter import counter

from waxx.control.cameras.dummy_cam import DummyCamera
from waxx.control.beat_lock import BeatLockImagingPID
from waxx.util.artiq.async_print import aprint

from kexp.config.dds_id import dds_frame
from kexp.config.ttl_id import ttl_frame
from kexp.config.expt_params import ExptParams
from kexp.config.camera_id import CameraParams

from kexp.control.painted_lightsheet import lightsheet
from kexp.control.awg_tweezer import tweezer
from kexp.control.big_coil import igbt_magnet
from kexp.config.data_vault import DataVault

import logging
from kexp.calibrations import (high_field_imaging_detuning,
                                low_field_imaging_detuning,
                                low_field_pid_imaging_detuning,
                                high_field_pid_imaging_detuning,
                                I_LF_HF_THRESHOLD)
from kexp.config.camera_id import img_types as img, cameras


dv = -10.e9

class Image():
    def __init__(self):
        self.dds = dds_frame()
        self.ttl = ttl_frame()
        self.params = ExptParams()
        self.imaging = BeatLockImagingPID(dds_sw=self.dds.imaging_x_switch,
                                      dds_pid=self.dds.imaging,
                                      dds_beatref=self.dds.beatlock_ref,
                                      expt_params=self.params)
        self.camera_params = CameraParams()
        self.setup_camera = True
        self.run_info = RunInfo()
        self.camera = DummyCamera()
        self.lightsheet = lightsheet()
        self.tweezer = tweezer()
        self.scan_xvars = []
        self._counter = counter()
        # placeholders for syntax highlighting; the real objects come from
        # Base / Devices.prepare_devices
        self.outer_coil = igbt_magnet()
        self.data = DataVault(None)
        # Per-shot latch for record_imaging_conditions. Reset in
        # Base.init_scan_kernel; also initialized in Base.__init__ because the
        # mixin __init__s are not chained.
        self._imaging_conditions_recorded = False

    ### Imaging sequences ###

    @kernel
    def record_imaging_conditions(self):
        """Records, once per shot, the outer-coil current flowing at the
        moment of the first camera trigger into data.i_outer_imaging (A).

        Later frames in the same shot (PWOA, dark, dispersive repeats) do not
        re-record: no experiment changes the field between the frames of one
        shot (decision 2026-09-13, k-jam/jpagett/imaging_field_record/PLAN.md).
        The value is outer_coil.i_pid while the PID holds the coil, otherwise
        outer_coil.i_supply (igbt_magnet.current_now). A shot that never
        triggers the camera leaves the container at its default of zero.

        No RTIO output and no timeline movement, so it is safe inside the
        pre-trigger arithmetic of trigger_camera.
        """
        if not self._imaging_conditions_recorded:
            self.data.i_outer_imaging.put_data(self.outer_coil.current_now())
            self._imaging_conditions_recorded = True

    @kernel
    def set_imaging_shutters(self):
        """Opens the imaging shutter for the relevant beam, and closes the
        shutters for the other imaging beam paths.

        Note that for Andor, fluorescence imaging is currently set up to use the
        xy imaging beam. This should be switched to the z-imaging beam when it
        is installed.

        Keyed on optical_path_key, not key, so the APD -- which sits behind a
        pickoff on the Andor port -- gets the Andor's routing. The else branch
        turns imaging_shutter_x off, which would leave the APD dark.
        """
        if self.camera_params.optical_path_key == cameras.andor.key:
            if self.run_info.imaging_type == img.FLUORESCENCE:
                self.ttl.imaging_shutter_x.off()
                self.ttl.imaging_shutter_xy.on()
            else:
                self.ttl.imaging_shutter_x.on()
                self.ttl.imaging_shutter_xy.off()
        else:
            self.ttl.imaging_shutter_x.off()
            self.ttl.imaging_shutter_xy.on()

    @kernel
    def close_imaging_shutters(self):
        """Closes all imaging shutters.
        """        
        self.ttl.imaging_shutter_x.off()
        self.ttl.imaging_shutter_xy.off()

    @kernel
    def light_image(self, t=dv):
        """Takes an image (PWA or PWOA). Leaves the timeline cursor at the end
        of the camera exposure time (camera_params.exposure_time).

        Args:
            t (float, optional): The imaging light pulse time. Defaults to
            ExptParams.t_imaging pulse.
        """        
        if t == dv:
            t = self.params.t_imaging_pulse
        self.trigger_camera()
        self.pulse_imaging_light(t)
        delay(self.camera_params.exposure_time - t)
        self._counter.light_img_idx = self._counter.light_img_idx + 1

    @kernel
    def dark_image(self):
        self.kill_imaging_light()
        self.trigger_camera()
        delay(self.camera_params.exposure_time)

        self.reset_imaging_beam_settings()

    @kernel
    def pulse_imaging_light(self,t=dv,
                           detune_c=dv,
                           detune_r=dv,
                           amp_c=dv,
                           amp_r=dv,
                           andor_fluor_with_d2_3d_beams = False):
        """Pulses the relevant imaging light for time t. Which beam(s) is pulsed depends on RunInfo.imaging_type.

        - For Andor, pulses the normal imaging beam DDS for both absorption and
        fluorescence (unless andor_fluor_with_d2_3d_beams == True, then uses D2
        3D MOT beams.
        - For the 2D Basler, pulses the 2D MOT beams.
        - For the xy basler (and other cameras), pulses the 3D MOT beams.

        Args:
            - t (float, optional): The imaging pulse time. Defaults to ExptParams.t_imaging_pulse.
            detune_c (float, optional): The cooler detuning for fluorescence
            imaging with MOT beams (3D or 2D).
            - detune_r (float, optional): The repump detuning for fluorescence
            imaging with MOT beams (3D or 2D).
            - amp_c (float, optional): The cooler amplitude for fluorescence
            imaging with MOT beams (3D or 2D).
            - amp_r (float, optional): The repump amplitude for fluorescence
            imaging with MOT beams (3D or 2D).
            - andor_fluor_with_d2_3d_beams (bool, optional): Whether or not to use
            the 3D MOT beams for Andor fluorescence imaging. If False, uses the
            normal x-imaging fiber, which should be installed on the z-imaging
            path to avoid the light directly hitting the Andor sensor.
        """        
        if t == dv:
            t = self.params.t_imaging_pulse
        
        if self.camera_params.key == cameras.basler_2dmot.key:
            if detune_c == dv:
                detune_c = self.params.detune_d2_2d_c_imaging
            if detune_r == dv:
                detune_r = self.params.detune_d2_2d_r_imaging
            if amp_c == dv:
                amp_c = self.params.amp_d2_2d_c_imaging
            if amp_r == dv:
                amp_r = self.params.amp_d2_2d_r_imaging
        else:
            if detune_c == dv:
                detune_c = self.params.detune_d2_c_imaging
            if detune_r == dv:
                detune_r = self.params.detune_d2_r_imaging
            if amp_c == dv:
                amp_c = self.params.amp_d2_c_imaging
            if amp_r == dv:
                amp_r = self.params.amp_d2_r_imaging

        if self.run_info.imaging_type == img.ABSORPTION or self.run_info.imaging_type == img.DISPERSIVE:
            self.pulse_img_beam(t)
            
        elif self.run_info.imaging_type == img.FLUORESCENCE:
            if self.camera_params.optical_path_key == cameras.andor.key:
                if andor_fluor_with_d2_3d_beams:
                    self.pulse_resonant_mot_beams(t)
                else:
                    self.pulse_img_beam(t)
            elif self.camera_params.key == cameras.basler_2dmot.key:
                self.pulse_2d_mot_beams(t)
            else:
                self.pulse_resonant_mot_beams(t)

    @kernel
    def pulse_img_beam(self,t):
        """Pulses the imaging beam.

        Args:
            t (float): The time of the imaging pulse.
        """        
        self.imaging.pulse(t)

    @kernel
    def pulse_2d_mot_beams(self,t,
                           detune_c=dv,
                           detune_r=dv,
                           amp_c=dv,
                           amp_r=dv):
        """
        Sets D2 2D MOT beams to resonance (or the specified detuning) and turns
        them on for time t.

        Args:
            t (float): Time (in seconds) to hold the 2D MOT beams on.
        """
        if detune_c == dv:
            detune_c = self.params.detune_d2_2d_c_imaging
        if detune_r == dv:
            detune_r = self.params.detune_d2_2d_r_imaging
        if amp_c == dv:
            amp_c = self.params.amp_d2_2d_c_imaging
        if amp_r == dv:
            amp_r = self.params.amp_d2_2d_r_imaging
        
        self.dds.d2_2dh_c.set_dds_gamma(detune_c, amplitude=amp_c)
        self.dds.d2_2dh_r.set_dds_gamma(detune_r, amplitude=amp_r)
        self.dds.d2_2dv_c.set_dds_gamma(detune_c, amplitude=amp_c)
        self.dds.d2_2dv_r.set_dds_gamma(detune_r, amplitude=amp_r)
        with parallel:
            self.dds.d2_2dh_c.on()
            self.dds.d2_2dh_r.on()
            self.dds.d2_2dv_c.on()
            self.dds.d2_2dv_r.on()
        delay(t)
        with parallel:
            self.dds.d2_2dh_c.off()
            self.dds.d2_2dh_r.off()
            self.dds.d2_2dv_c.off()
            self.dds.d2_2dv_r.off()

    @kernel
    def pulse_resonant_mot_beams(self,t,
                                 detune_c=dv,
                                 detune_r=dv,
                                 amp_c=dv,
                                 amp_r=dv):
        """
        Sets D2 3D MOT beams to resonance (or the specified detuning) and turns
        them on for time t.

        Args:
            t (float): Time (in seconds) to hold the MOT beams on.
        """
        if detune_c == dv:
            detune_c = self.params.detune_d2_c_imaging
        if detune_r == dv:
            detune_r = self.params.detune_d2_r_imaging
        if amp_c == dv:
            amp_c = self.params.amp_d2_c_imaging
        if amp_r == dv:
            amp_r = self.params.amp_d2_r_imaging

        self.dds.d2_3d_c.set_dds_gamma(detune_c, amplitude=amp_c)
        self.dds.d2_3d_r.set_dds_gamma(detune_r, amplitude=amp_r)
        with parallel:
            self.dds.d2_3d_c.on()
            self.dds.d2_3d_r.on()
        delay(t)
        with parallel:
            self.dds.d2_3d_c.off()
            self.dds.d2_3d_r.off()

    @kernel
    def pulse_D1_beams(self,t,
                        detune_c=dv,
                        detune_r=dv,
                        v_pd_c=dv,
                        v_pd_r=dv):
        """
        Sets D1 GM beams to resonance (or the specified detuning) and turns them
        on for time t.

        Args:
            t (float): Time (in seconds) to hold the resonant MOT beams on.
        """
        if v_pd_c == dv:
            v_pd_c = self.params.v_pd_d1_c_gm
        if v_pd_r == dv:
            v_pd_r = self.params.v_pd_d1_r_gm

        self.dds.d1_3d_c.set_dds_gamma(detune_c, v_pd=v_pd_c)
        self.dds.d1_3d_r.set_dds_gamma(detune_r, v_pd=v_pd_r)
        with parallel:
            self.dds.d1_3d_c.on()
            self.dds.d1_3d_r.on()
        delay(t)
        with parallel:
            self.dds.d1_3d_c.off()
            self.dds.d1_3d_r.off()

    @kernel
    def dispersive_image(self,repeats=1,repeat_delay=100.e-3):
        for n in range(repeats):
            self.trigger_camera()
            self.pulse_imaging_light(self.params.t_imaging_pulse * s)
            delay(repeat_delay)

    @kernel
    def abs_image(self, leave_traps_on=False):
        """Takes a light image (PWA), delays, another light image (PWOA), delay,
        then a dark image. With the outer coil PID on, the coil goes down between
        the pictures (abs_image_and_coil_down). For the field to stay on to the
        last picture and after: self.p.fast_shot_end = 0 in prepare(), or
        abs_image_field_on() for one image.
        """        
        if self.params.fast_shot_end == 1 and self.outer_coil.pid_on and not leave_traps_on:
            self.abs_image_and_coil_down()
        else:
            self.abs_image_field_on(leave_traps_on)

    @kernel
    def abs_image_field_on(self, leave_traps_on=False):
        """abs_image() that never touches the coils."""
        # atoms image (pwa)
        self.light_image()

        if not leave_traps_on:
            self.tweezer.off()
            self.lightsheet.off()

        self.pwoa_and_dark_img()

    @kernel
    def abs_image_and_coil_down(self):
        """Fast end of a shot: abs_image() with the outer coil going down between the pictures. For
        experiments that do nothing with the atoms or the field after the atom picture. The PID hands over to the
        supply (stop_pid, 30 ms) in the first camera gap, the supply goes to 0 in 10 ms after the light picture, and
        reset_coils then skips its own ramp and the discharge. Light and dark picture are taken at a different field
        than the atom picture. Full gain with Base(mot_preload=True, read_magnetometer_per_shot=False,
        diagnostic_images=False). Without the PID on this is abs_image_field_on()."""
        if not self.outer_coil.pid_on:
            self.abs_image_field_on()
            return
        self.light_image()
        self.tweezer.off()
        self.lightsheet.off()

        t_mu = now_mu()
        self.outer_coil.stop_pid()
        t = self.core.mu_to_seconds(now_mu() - t_mu)
        if t < self.camera_params.t_light_only_image_delay:
            delay(self.camera_params.t_light_only_image_delay - t)
        self.light_image()
        self.close_imaging_shutters()

        self._t_outer_coil_down_mu = now_mu()
        self.outer_coil.ramp_supply(t=10.e-3, i_end=0., n_steps=50, t_analog_delay=0.)
        self.outer_coil.set_voltage(0.)
        self.outer_coil.i_pid = 0.      # a full reset after an exception must not bring the current back
        self._outer_coil_down = True
        if self.camera_params.t_dark_image_delay > 10.e-3:
            delay(self.camera_params.t_dark_image_delay - 10.e-3)
        self.dark_image()

    @kernel
    def abs_image_in_trap(self):
        """Abs image, but takes the light image with the tweezer light on.
        """        
        self.abs_image(leave_traps_on=False)

    @kernel
    def abs_image_and_apd(self, data_container,
                          t = dv,
                          leave_traps_on = False):

        if t == dv:
            t = self.params.t_imaging_pulse

        self.trigger_camera()
        self.integrated_imaging_pulse(data_container,
                                      t=t)
        delay(30.e-6)
        
        if not leave_traps_on:
            self.tweezer.off()
            self.lightsheet.off()
        
        self.pwoa_and_dark_img()

    @kernel
    def pwoa_and_dark_img(self):
        # light-only image (pwoa)
        delay(self.camera_params.t_light_only_image_delay * s)
        self.light_image()

        self.close_imaging_shutters()

        # dark image
        delay(self.camera_params.t_dark_image_delay)
        self.dark_image()

    @kernel
    def kill_imaging_light(self):    
        """Turns off the RF switches and sets amplitudes to zero for DDS
        channels controlling light that would otherwise pollute the dark image.
        """        
        if self.run_info.imaging_type == img.ABSORPTION or self.run_info.imaging_type == img.DISPERSIVE:
            # self.ttl.img_beam_sw.off()
            self.dds.imaging_x_switch.set_dds(amplitude=0.)
        elif self.run_info.imaging_type == img.FLUORESCENCE:
            # fully turn off the 3d MOT beams (incl. set amp=0.)
            with parallel:
                self.dds.d2_3d_c.off()
                self.dds.d2_3d_r.off()
            self.dds.d2_3d_c.set_dds(amplitude=0.)
            self.dds.d2_3d_r.set_dds(amplitude=0.)
            # if imaging on 2D MOT camera, also fully kill 2D MOT beams
            if self.camera_params.key == cameras.basler_2dmot.key:
                with parallel:
                    self.dds.d2_2dh_c.off()
                    self.dds.d2_2dh_r.off()
                    self.dds.d2_2dv_c.off()
                    self.dds.d2_2dv_r.off()
                self.dds.d2_2dh_c.set_dds(amplitude=0.)
                self.dds.d2_2dh_r.set_dds(amplitude=0.)
                self.dds.d2_2dv_c.set_dds(amplitude=0.)
                self.dds.d2_2dv_r.set_dds(amplitude=0.)

    @kernel
    def reset_imaging_beam_settings(self):
        """Sets the amplitudes (but does not turn on) whichever beams were just
        turned off for the dark image. Which beams are referenced depends on
        the imaging type.
        """        
        if self.run_info.imaging_type == img.ABSORPTION or self.run_info.imaging_type == img.DISPERSIVE:
            self.imaging.set_power(self.camera_params.amp_imaging)
        elif self.run_info.imaging_type == img.FLUORESCENCE:
            if self.camera_params.key == cameras.basler_2dmot.key:
                self.dds.d2_2dh_c.set_dds(amplitude=self.params.amp_d2_2d_c_imaging)
                self.dds.d2_2dh_r.set_dds(amplitude=self.params.amp_d2_2d_r_imaging)
                self.dds.d2_2dv_c.set_dds(amplitude=self.params.amp_d2_2d_c_imaging)
                self.dds.d2_2dv_r.set_dds(amplitude=self.params.amp_d2_2d_r_imaging)
            else:
                self.dds.d2_3d_c.set_dds(amplitude=self.params.amp_d2_c_imaging)
                self.dds.d2_3d_r.set_dds(amplitude=self.params.amp_d2_r_imaging)

    @kernel
    def trigger_camera(self):
        '''
        Written to pretrigger camera such that the camera exposure begins at the
        timeline cursor position where this is called. Returns the timeline
        cursor to this position after pretrigger.

        Every camera frame passes through here, so the first call of a shot
        also records the imaging conditions (record_imaging_conditions), and
        a mask written to the SLM in parallel is checked before its first
        frame (SLM.ensure_mask_settled).
        '''
        self.slm.ensure_mask_settled()
        self.record_imaging_conditions()
        delay(-self.camera_params.exposure_delay * s)
        self.ttl.camera.pulse(self.camera_params.t_camera_trigger * s)
        t_adv = self.camera_params.exposure_delay - self.camera_params.t_camera_trigger
        self._counter.img_idx = self._counter.img_idx + 1
        delay(t_adv * s)

    @kernel
    def cleanup_image_count(self):
        N_pwa_target = self.params.N_pwa_per_shot
        light_img_idx = self._counter.light_img_idx
        img_idx = self._counter.img_idx

        if self.setup_camera:
            if light_img_idx == N_pwa_target \
                and img_idx == N_pwa_target:

                delay(self.camera_params.t_light_only_image_delay)
                self.light_image()
                
                self.close_imaging_shutters()
                delay(self.camera_params.t_dark_image_delay)
                self.dark_image()

            elif light_img_idx == N_pwa_target + 1 \
                and img_idx == N_pwa_target + 2:
                pass

            elif self.shot_completed:
                raise ValueError("Incorrect number of PWA acquired during the shot.")
            else:
                # The shot raised (an underflow before its image, say) and
                # Scanner's handler runs this cleanup: the count is short
                # because the shot never got there. That exception is the one
                # to report, so the counters are reset (below) and the
                # cleanup goes on to make the coils safe (2026-10-23).
                aprint("[cleanup] shot ended early: image count", img_idx,
                       "/", N_pwa_target, "-- counters reset, no reference frames")
        
        self._counter.light_img_idx = 0
        self._counter.img_idx = 0
    ###

    @kernel(flags={"fast-math"})
    def set_imaging_detuning(self, frequency_detuned = dv):
        '''
        Sets the detuning of the beat-locked imaging laser (in Hz).

        Imaging detuning is controlled by two things -- the Vescent offset lock
        and a double pass (-1 order).

        The offset lock has a multiplier, N, that determines the offset lock
        frequency relative to the lock point of the D2 laser locked at the
        crossover feature for the D2 transition. Offset = N * reference freqeuency.
        
        The reference frequency is provided by a DDS channel (dds_frame.beatlock_ref).
        '''

        # determine this manually -- minimum offset frequency where the offset lock is happy

        if frequency_detuned == dv:
            if self.params.imaging_state == 1.:
                frequency_detuned = self.params.frequency_detuned_imaging_F1
            elif self.params.imaging_state == 2.:
                frequency_detuned = self.params.frequency_detuned_imaging
            
        # does not wait: self.imaging.step_detuning(det) sets and waits the
        # calibrated time; self.imaging.settle_time_to(det) gives that time
        self.imaging.set_imaging_detuning(frequency_detuned)

    @kernel(flags={"fast-math"})
    def set_beatlock_offset(self, f_offset, v_feed_forward):
        """Sets the beat lock by its beat offset f_offset (Hz, = N * the
        beatlock_ref frequency) with an explicit feed-forward v_feed_forward
        (V), DDS and DAC together (self.imaging.set_beat_offset). For
        calibrations and tests; sequences use set_imaging_detuning, which takes
        the feed-forward from the map."""
        self.imaging.set_beat_offset(f_offset, v_feed_forward)

    @kernel(flags={"fast-math"})
    def set_high_field_imaging(self, i_outer,
                                pid_bool=False):
        """Sets the high field imaging detuning according to the current in the
        outer coil (as measured on a transducer). Also sets the imaging DDS
        amplitude.

        Args:
            i_outer (float): The outer coil current (transducer) in A at which
            the imaging will take place.
            pid_bool (float): Whether or not the PID is enabled during imaging.
            Defaults to False.
            amp_imaging (float, optional): Imaging DDS amplitude. Defaults to
            camera_params.amp_imaging.
        """        
        if i_outer > I_LF_HF_THRESHOLD:
            if pid_bool:
                detuning = high_field_pid_imaging_detuning(i_pid=i_outer)
            else:
                detuning = high_field_imaging_detuning(i_transducer=i_outer)
        elif not pid_bool:
            detuning = low_field_imaging_detuning(i_transducer=i_outer)
        else:
            detuning = low_field_pid_imaging_detuning(i_pid=i_outer)
        
        self.set_imaging_detuning(detuning)

    @kernel
    def init_imaging(self,
                    frequency_polmod=0.,
                    global_phase=0.,relative_phase=0.,
                    t_phase_origin_mu=np.int64(-1),
                    phase_mode=1):
        self.imaging.init(frequency_polmod,
                        global_phase,relative_phase,
                        t_phase_origin_mu=t_phase_origin_mu,
                        phase_mode=phase_mode,
                        init=True)