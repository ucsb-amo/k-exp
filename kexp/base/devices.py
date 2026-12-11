import numpy as np
import time

from artiq.experiment import *
from artiq.experiment import delay_mu, delay
from artiq.coredevice.ttl import TTLOut
from artiq.coredevice.core import Core
from artiq.coredevice.zotino import Zotino
from artiq.coredevice.dma import CoreDMA
from artiq.coredevice.grabber import Grabber
from artiq.coredevice import urukul

from kexp.config.expt_params import ExptParams

from waxx.control.slm.slm import SLM
from waxx.control.artiq.DDS import DDS
from waxx.control.artiq.mirny import Mirny
from waxx.control.artiq.Shuttler_CH import Shuttler_CH
from waxx.control.misc.ssg3021x import SSG3021X
from waxx.control.beat_lock import BeatLockImaging, PolModBeatLock, BeatLockImagingPID
from kexp.control.imaging_beat_lock import BeatLockImagingFF
from waxx.control.raman_beams import RamanBeamPair
from waxx.control.cameras.dummy_cam import DummyCamera
from waxx.control.misc.thorlabs_kinesis import WaveplateRotatorPhotodiodePID
from waxx.control.integrator import Integrator
from waxx.control.ad9910_fast_init import AD9910FastInit

from kexp.config.dds_id import dds_frame, N_uru
from kexp.config.ttl_id import ttl_frame
from kexp.config.dac_id import dac_frame
from kexp.config.shuttler_id import shuttler_frame
from kexp.config.sampler_id import sampler_frame
from kexp.config.siglent_id import siglent_frame
from kexp.config.rf_consultant_id import rf_consultant_frame
from kexp.config.ip import DEVICE_ID_KINESIS_REF_BEAM_WAVEPLATE_ROTATOR
from kexp.config.wavemeter_id import fzw_frame
from kexp.config.data_vault import DataVault, DataContainer

from kexp.control.big_coil import igbt_magnet, hbridge_magnet
from kexp.control.painted_lightsheet import lightsheet, V_LIGHTSHEET_PAINT_MIN
from kexp.control.awg_tweezer import tweezer, V_TWEEZER_PAINT_MIN
from kexp.control.doubled_rf import doubled_rf
from kexp.control.rydberg_lasers import RydbergDDSSwitchBeam, RydbergTTLSwitchBeam
from kexp.control.misc.raman_beams_pid import RamanBeamsPID

from kexp.calibrations.magnets import (slope_i_transducer_per_v_setpoint_supply_outer,
                                       offset_i_transducer_per_v_setpoint_supply_outer,
                                       slope_i_transducer_per_v_setpoint_pid_outer,
                                       offset_i_transducer_per_v_setpoint_pid_outer,
                                       slope_i_per_v_setpoint_supply_inner)

dv = -0.1
d_exptparams = ExptParams()

from waxx.util.artiq.async_print import aprint
from kexp.base.cameras import img_config


class Devices():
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
        self.raman = RamanBeamsPID()
        self.data = DataVault()
        self.p = self.params

    def prepare_devices(self,expt_params:ExptParams=d_exptparams):
        # for syntax highlighting

        self.params = expt_params
        self.params.compute_derived()

        self.core = Core
        zotino = Zotino
        self.core_dma = CoreDMA

        # get em
        self.core = self.get_device("core")
        self.core_dma = self.get_device("core_dma")
        zotino = self.get_device("zotino0")
        sampler = self.get_device("sampler0")
        # self.grabber = self.get_device("grabber0")
        # self.grabber: Grabber

        # slm
        self.slm = SLM(expt_params=self.params, core=self.core)

        # sampler channels
        self.sampler = sampler_frame(sampler_device=sampler)

        # dac channels
        self.dac = dac_frame(expt_params=self.params, dac_device=zotino)

        self.shuttler = shuttler_frame()
        self.get_shuttler_devices()

        # ttl channels
        self.ttl = ttl_frame()
        self.get_ttl_devices()

        # set up dds_frame
        self.dds = dds_frame(dac_frame_obj=self.dac,
                             shuttler_frame_obj=self.shuttler,
                              core=self.core, expt_params=self.params)
        # self.dds.dds_manager = [DDSManager(self.core)]
        self.get_dds_devices()
        self.dds_list = self.dds.dds_list
        # record_to: whether this run's DDS init was skipped, and why, is kept
        # with its data (HDF5 attr "dds_init"); the terminal stays quiet for
        # the usual all-skipped case.
        self.dds_initializer = AD9910FastInit(core=self.core,
                                              core_cache=self.get_device("core_cache"),
                                              dds_list=self.dds.dds_list,
                                              cache_key="kexp_ad9910_sync_data",
                                              record_to=getattr(self, "_extra_file_texts",
                                                                None))
        
        self.rf = doubled_rf(dds_ch=self.dds.antenna_rf, expt_params=self.params)

        # magnet coils
        self.inner_coil = hbridge_magnet(max_current=170.,
                                        max_voltage=80.,
                                        v_control_dac=self.dac.inner_coil_supply_voltage,
                                        i_control_dac=self.dac.inner_coil_supply_current,
                                        pid_dac=self.dac.inner_coil_pid,
                                        pid_ttl=self.ttl.inner_coil_pid_ttl,
                                        igbt_ttl=self.ttl.inner_coil_igbt,
                                        discharge_igbt_ttl=self.ttl.test_trig,
                                        blanking_ttl=self.ttl.b_field_stab_SRS_blanking_input,
                                        hbridge_ttl=self.ttl.hbridge_helmholtz,
                                        expt_params=self.params,
                                        slope_current_per_vdac_supply=slope_i_per_v_setpoint_supply_inner)
                                      
        self.outer_coil = igbt_magnet(max_current=500.,
                                        max_voltage=80.,
                                        v_control_dac=self.dac.outer_coil_supply_voltage,
                                        i_control_dac=self.dac.outer_coil_supply_current,
                                        pid_dac=self.dac.outer_coil_pid,
                                        pid_ttl=self.ttl.outer_coil_pid_ttl,
                                        igbt_ttl=self.ttl.outer_coil_igbt,
                                        discharge_igbt_ttl=self.ttl.outer_coil_discharge_igbt_ttl,
                                        blanking_ttl=self.ttl.b_field_stab_SRS_blanking_input,
                                        expt_params=self.params,
                                        slope_current_per_vdac_supply=slope_i_transducer_per_v_setpoint_supply_outer,
                                        offset_current_per_vdac_supply=offset_i_transducer_per_v_setpoint_supply_outer,
                                        slope_current_per_vdac_pid=slope_i_transducer_per_v_setpoint_pid_outer,
                                        offset_current_per_vdac_pid=offset_i_transducer_per_v_setpoint_pid_outer)
        
        # painted ligthsheet
        self.lightsheet = lightsheet(pid_dac=self.dac.vva_lightsheet,
                                     paint_amp_dac=self.dac.lightsheet_paint_amp,
                                     alignment_shim_dac=self.dac.zshim_current_control,
                                     sw_ttl=self.ttl.lightsheet_sw,
                                     pid_int_hold_zero_ttl = self.ttl.lightsheet_pid_int_hold_zero,
                                     v_paint_min=V_LIGHTSHEET_PAINT_MIN,
                                     expt_params=self.params,
                                     core=self.core)
        
        self.tweezer = tweezer(ao1_dds=self.dds.tweezer_pid_1,
                               pid1_dac=self.dac.v_pd_tweezer_pid1,
                               ao2_dds=self.dds.tweezer_pid_2,
                               pid2_dac=self.dac.v_pd_tweezer_pid2,
                               sw_ttl=self.ttl.aod_rf_sw,
                               awg_trg_ttl = self.ttl.awg_trigger,
                               pid1_int_hold_zero_ttl = self.ttl.tweezer_pid1_int_hold_zero,
                               pid2_enable_ttl=self.ttl.tweezer_pid2_enable,
                               painting_dac = self.dac.tweezer_paint_amp,
                               pid1_pd = self.sampler.tweezer_pid1_pd,
                               pid2_pd = self.sampler.tweezer_pid2_pd,
                               v_paint_min = V_TWEEZER_PAINT_MIN,
                               expt_params = self.params,
                               core=self.core)
        
        # powers set by the Raman intensity PID setpoints: dds0 (150+) is PID loop 2
        # (DAC raman_150_pid), dds1 (80+) is loop 1 (DAC raman_80_pid); fraction_power
        # maps to dark + p * (max - dark) with p.v_pd_dds0/1_dark, p.v_pd_dds0/1_balanced_max
        self.raman = RamanBeamsPID(dds0=self.dds.raman_150_plus,
                                    dds1=self.dds.raman_80_plus,
                                    dds_sw=self.dds.raman_switch,
                                    dac_pid0=self.dac.raman_150_pid,
                                    dac_pid1=self.dac.raman_80_pid,
                                    core=self.core,
                                    frequency_transition=self.params.frequency_raman_transition,
                                    fraction_power=self.params.fraction_power_raman,
                                    params=self.params)

        # self.raman_lf_hf = RamanBeamPair(dds0=self.dds.raman_150_minus,
        #                                 dds1=self.dds.raman_80_plus,
        #                                 frequency_transition=self.params.frequency_raman_transition,
        #                                 fraction_power=self.params.fraction_power_raman,
        #                                 params=self.params)
        
        self.raman_nf = RamanBeamPair(dds0=self.dds.raman_150_minus,
                                    dds1=self.dds.raman_80_plus,
                                    dds_sw=self.dds.raman_switch,
                                    frequency_transition=self.params.frequency_raman_transition,
                                    fraction_power=self.params.fraction_power_raman,
                                    params=self.params)
        
        # self.ry_980_eo = SSG3021X()

        self.siglent = siglent_frame(self.core)
        self.rf_consultant = rf_consultant_frame(self.core)

        self._fzw = fzw_frame(params=self.params)


        # change argument to _ry_rf_sources() to 'siglent' (default) or 'rf_consultant'
        ry_405_source, ry_980_source = self._ry_rf_sources(ry_980_source='rf_consultant', 
                                                           ry_405_source='rf_consultant')

        self.ry_405 = RydbergDDSSwitchBeam(
                            rf_eo_source=ry_405_source,
                            dds_sw=self.dds.ry_405_sw,
                            dac_pid=self.dac.ry_405_intensity_control,
                            ttl_shutter=self.ttl.ry_405_shutter,
                            ttl_pid_clear=self.ttl.ry_intensity_pid_clear,
                            eo_shift_direction=-1,
                            wavemeter=self._fzw.ry_405,
                            lock_data_container=self.data.frequency_wavemeter_405,
                            siglent_freq_data_container=self.data.frequency_siglent_405,
                            core=self.core
                            )
        
        self.ry_980 = RydbergTTLSwitchBeam(
            rf_eo_source=ry_980_source,
            ttl_sw=self.ttl.ry_980_sw,
            dac_pid=self.dac.ry_980_intensity_control,
            ttl_pid_clear=self.ttl.ry_intensity_pid_clear,
            eo_shift_direction=-1,
            wavemeter=self._fzw.ry_980,
            lock_data_container=self.data.frequency_wavemeter_980,
            siglent_freq_data_container=self.data.frequency_siglent_980,
            core=self.core
            )
        
        # self.reference_arm_waveplate_pid = WaveplateRotatorPhotodiodePID(
        #     kinesis_device_id = DEVICE_ID_KINESIS_REF_BEAM_WAVEPLATE_ROTATOR,
        #     sampler_ch = self.sampler.reference_beam_pd,
        #     core = self.core)
        
        self.integrator = Integrator(ttl_integrate=self.ttl.integrator_int_hold,
                                     ttl_reset=self.ttl.integrator_reset,
                                     sampler_ch=self.sampler.apd_integrator,
                                     expt_params=self.params)

        # camera placeholder
        self.camera = DummyCamera()

    def _ry_rf_sources(self, ry_980_source='siglent', ry_405_source='siglent'): # overwritten with ry_980_source
        """The fiber-EO frequency source of each Rydberg beam, from RY_980_RF /
        RY_405_RF: 'siglent' or 'rf_consultant' (the consultant named in
        RY_RF_CONSULTANT_KEYS)."""
        choice = {'980': ry_980_source, '405': ry_405_source}
        sources = []
        RY_RF_CONSULTANT_KEYS = {'980': 'rf_consultant_980', '405': 'rf_consultant_405'}
        for beam, siglent_ch in (('405', self.siglent.siglent_405),
                                 ('980', self.siglent.siglent_980)):
            which = choice.get(beam, 'siglent')
            if which == 'siglent':
                sources.append(siglent_ch)
            elif which == 'rf_consultant':
                key = RY_RF_CONSULTANT_KEYS[beam]
                rf = getattr(self.rf_consultant, key, None)
                if rf is None:
                    raise ValueError(f"RY_{beam}_RF = 'rf_consultant' (devices.py), but no RF consultant "
                                     f"{key!r} is assigned in beacon/beacon/tpi/rf_consultant_id.py")
                print(f"ry_{beam}: fiber EO driven by RF consultant {key} (S/N {rf.serial})")
                sources.append(rf)
            else:
                raise ValueError(f"RY_{beam}_RF = {which!r} (devices.py): use 'siglent' or 'rf_consultant'")
        return sources

    def configure_imaging_system(self, imaging_configuration):
        
        if imaging_configuration == img_config.PID:
            # BeatLockImagingPID + the beat lock feed-forward DAC: every
            # detuning change writes the beat ref DDS and the feed-forward
            # together (kexp.control.imaging_beat_lock, 2026-11-23)
            self.imaging = BeatLockImagingFF(dac_feed_forward=self.dac.img_beatlock_feed_forward,
                                              dds_sw=self.dds.imaging_x_switch,
                                              dds_beatref=self.dds.beatlock_ref,
                                              dds_pid=self.dds.imaging,
                                              dac_pid_setpoint=self.dds.imaging.dac_ch_obj,
                                              pid_int_clear_ttl=self.ttl.imaging_pid_int_clear_hold,
                                              pid_override_ttl=self.ttl.imaging_pid_manual_override,
                                              integrator=self.integrator,
                                              sampler=self.sampler,
                                              core=self.core,
                                              expt_params=self.params,
                                              setpoint_data_container=self.data.imaging_servo_setpoint)
            # The SLM is in the Andor imaging path: before the imaging beam's
            # first light after a parallel mask write, the SLM checks that
            # the mask is on and settled (SLM.ensure_mask_settled).
            self.imaging.light_guard = self.slm
        else:
            raise ValueError('Both the xy and x imaging fibers are currently derived from the PID setup (as of 2026-02-17)')
        # elif imaging_configuration == img_config.SWITCH:
        #     self.imaging = BeatLockImaging(dds_sw=self.dds.imaging,
        #                                    dds_beatref=self.dds.beatlock_ref,
        #                                    pid_override_ttl=self.ttl.imaging_pid_manual_override,
        #                                    expt_params=self.params)
        
        # elif imaging_configuration == img_config.POLMOD:
        #     self.imaging = PolModBeatLock(dds_sw=self.dds.imaging,
        #                             dds_polmod_v=self.dds.polmod_v,
        #                             dds_polmod_h=self.dds.polmod_h,
        #                             dds_beatref=self.dds.beatlock_ref,
        #                             pid_override_ttl=self.ttl.imaging_pid_manual_override,
        #                             N_beatref_mult=N, beatref_sign=beatref_sign,
        #                             frequency_minimum_beat=f_min_beat,
        #                             expt_params=self.params)

    def get_ttl_devices(self):
        for ttl in self.ttl.ttl_list:
            ttl.ttl_device = self.get_device(ttl.name)

    def get_dds_devices(self):
        for dds in self.dds.dds_list:
            dds.dds_device = self.get_device(dds.name)
            dds.cpld_device = self.get_device(dds.cpld_name)

    def get_shuttler_devices(self):
        self.shuttler._config = self.get_device("shuttler0_config")
        self.shuttler._relay = self.get_device("shuttler0_relay")
        self.shuttler._trigger = self.get_device("shuttler0_trigger")

        for shuttler_ch in self.shuttler.shuttler_list:
            shuttler_ch._dc = self.get_device(shuttler_ch._dc_name)
            shuttler_ch._dds = self.get_device(shuttler_ch._dds_name)
            shuttler_ch._relay = self.shuttler._relay
            shuttler_ch._trigger = self.shuttler._trigger

    @kernel
    def set_all_dds(self):
        for dds in self.dds.dds_list:
            dds.set_dds(init=True)
            delay(5.e-6)
            
    @kernel
    def switch_all_dds(self,state):
        for dds in self.dds.dds_list:
            if state == 1:
                dds.on()
            elif state == 0:
                dds.off()
            delay(self.params.t_rtio)

    @kernel
    def init_all_dds(self, force=False):
        """Brings up every AD9910, skipping the ones that still hold their PLL /
        SYNC setup from an earlier run (~1.4 s a run). See
        waxx.control.ad9910_fast_init. force=True runs the full init on every
        channel -- Base.init_kernel(force_dds_init=True)."""
        self.dds_initializer.init(force)

    @kernel
    def init_all_cpld(self):
        for ddss in self.dds.dds_array:
            ddss[0].cpld_device.init()
            delay(1e-3)
        for dds in self.dds.dds_list:
            dds.dds_device.set_att(0.*dB)

    # def shutdown_sources(self):
    #     from kexp import EthernetRelay
    #     relay = EthernetRelay()
    #     relay.source_off()
