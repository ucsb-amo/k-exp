from artiq.coredevice.core import Core

from waxx.control.artiq.dummy_core import DummyCore
from waxx.control.misc.sdg6000x import SDG6000X_CH, dv
from waxx.control.artiq.TTL import TTL_OUT
from waxx.control.artiq.DAC_CH import DAC_CH
from waxx.control.artiq.DDS import DDS

from waxx.control.misc.moglabs_wavemeter import WavemeterClient
from kexp.config.data_vault import DataContainer

from artiq.language import now_mu, kernel, delay, portable, TList, TFloat

di = 0
# number of steps of a 980 power ramp when none is given
N_RY_980_RAMP_STEPS = 100
# the 980 intensity-PID setpoint on() and off() leave the beam at (2026-12-10:
# the beam is too intense to switch on at a working power; on() only readies
# it, a ramp brings it up)
V_RY_980_SWITCH = 0.


class RydbergBeamBase():
    """Shared control for a Rydberg laser beam.

    Both beams share the same control topology:
    - Frequency is set at the wavemeter position by a fiber EO driven by its
      frequency source: a Siglent channel (``SDG6000X_CH``) or an RF consultant
      (``waxx.control.misc.rf_consultant.RFConsultant``), chosen per beam by
      ``RY_980_RF`` / ``RY_405_RF`` in ``kexp/base/devices.py``.  Both take the same
      calls here -- ``sweep_to``, ``set_frequency``, ``init``, ``lock_status``.
      (and, when enabled, a cavity AO -- off for now, so ``cavity_ao_order``
      defaults to 0 and the term drops out).
    - Intensity is stabilized by a DDS+DAC PID: the setpoint is written to
      ``dac_pid`` and the integrator is cleared by pulsing ``ttl_pid_clear``.

    The only per-beam differences are the switch (TTL vs DDS) and the optional
    mechanical shutter, which the subclasses provide.
    """
    def __init__(self,
                 rf_eo_source: SDG6000X_CH,
                 dac_pid: DAC_CH,
                 ttl_pid_clear: TTL_OUT,
                 eo_shift_direction,
                 wavemeter: WavemeterClient,
                 lock_data_container=DataContainer,
                 siglent_freq_data_container=DataContainer,
                 cavity_ao_frequency=0.,
                 cavity_ao_order=0,
                 ttl_shutter=None,
                 core: Core = DummyCore()):
        # The EO's frequency source: a Siglent channel or an RF consultant.
        # (``siglent`` is its old name, kept for existing code.)
        self.rf_source = rf_eo_source
        self.siglent = rf_eo_source
        self.uses_rf_consultant = not isinstance(rf_eo_source, SDG6000X_CH)
        self.dac_pid = dac_pid
        self.ttl_pid_clear = ttl_pid_clear
        self.ttl_shutter = ttl_shutter

        self._eo_shift_direction = eo_shift_direction
        self._cavity_ao_frequency = cavity_ao_frequency
        self._cavity_ao_order = cavity_ao_order

        self._wavemeter = wavemeter
        self._lock_dc = lock_data_container
        self._siglent_freq_dc = siglent_freq_data_container
        self._core = core

        self._used = False

        self.siglent._stash_defaults()

    @portable
    def reset_used_flag(self):
        self._used = False

    @kernel
    def set_frequency(self, frequency):
        """Set the EO frequency (Hz), whichever source drives it (a jump; use
        sweep_to to walk there)."""
        self.siglent.set(frequency=frequency)

    @kernel
    def set_siglent(self, frequency=dv, amplitude=dv, init=False):
        """Siglent ``set``.  On a beam driven by an RF consultant a frequency
        works, an amplitude (Vpp) is refused -- set its dBm on the consultant."""
        self.siglent.set(frequency=frequency, amplitude=amplitude, init=init)

    @kernel
    def set_power(self, v_pd=dv, load_dac=True):
        self.dac_pid.set(v_pd, load_dac)
        self.ttl_pid_clear.pulse(10.e-6)

    @kernel
    def sweep_to(self, frequency_end=dv, frequency_step=3.e5, reset=False):
        self.siglent.sweep(frequency_end, frequency_step, reset)
        self._used = True

    @kernel
    def lock_status(self, robust=True):
        """Record the wavemeter frequency and the siglent set frequency.

        The wavemeter target is shifted by the fiber-EO sideband and the cavity
        AO. Both beams are frequency controlled at the wavemeter purely by these
        elements, so this method is identical for every beam. The fetched siglent
        frequency is stored alongside the lock reading in a second container.

        Only runs when the beam was actually switched on this shot
        (``self._used``, reset each shot in ``reset_devices``): an unused beam
        has nothing worth recording.

        Safe to leave in with the LAN to the drivers down: both drivers carry
        a link latch (``waxx.util.link_latch``), so after the first failure a
        read costs microseconds, not a connect timeout per query, and a
        failed reading is stored as 0. (see ``_read_lock``).
        """
        if self._used:
            self._core.wait_until_mu(now_mu())
            f = self._read_lock(robust)
            self._lock_dc.put_data(f[0])
            self._siglent_freq_dc.put_data(f[1])
            self._core.break_realtime()

    def _read_lock(self, robust) -> TList(TFloat):
        """Host-side siglent + wavemeter read for ``lock_status``.

        Each reading is attempted on its own: a siglent failure still records
        the wavemeter frequency (without a lock verdict, since the target
        depends on the siglent setting), and a wavemeter failure still records
        the siglent frequency. A failed reading is printed, not raised, and
        stored as 0. (the wavemeter client's own failure value) rather than
        the previous shot's reading -- so a 0. in either container means
        "not read this shot", never a measurement.
        """
        name = getattr(self._wavemeter, 'key', '?')
        try:
            f_siglent = self.siglent.get_frequency()
            siglent_ok = True
        except Exception as e:
            source = "RF consultant" if self.uses_rf_consultant else "siglent"
            print(f"[{name}] {source} read failed, recording 0.: {e!r}")
            f_siglent, siglent_ok = 0., False
        try:
            if siglent_ok:
                frequency_shift = ( self._eo_shift_direction * f_siglent
                                    - self._cavity_ao_order * self._cavity_ao_frequency )
                f_fzw = self._wavemeter.lock_status(frequency_shift, robust)
            else:
                f_fzw = self._wavemeter.get_frequency()
        except Exception as e:
            print(f"[{name}] wavemeter read failed, recording 0.: {e!r}")
            f_fzw = 0.
        return [f_fzw, f_siglent]

class RydbergDDSSwitchBeam(RydbergBeamBase):
    """405 nm beam: DDS-switched (double-pass AOM) with a mechanical shutter.

    The double-pass switch AOM sits after the wavemeter pickoff, so its
    frequency does not enter ``lock_status``; the DDS class handles the
    double-pass detuning math for the switch itself.
    """
    def __init__(self,
                 rf_eo_source: SDG6000X_CH,
                 dds_sw: DDS,
                 dac_pid: DAC_CH,
                 ttl_shutter: TTL_OUT,
                 ttl_pid_clear: TTL_OUT,
                 eo_shift_direction,
                 wavemeter: WavemeterClient,
                 lock_data_container=DataContainer,
                 siglent_freq_data_container=DataContainer,
                 cavity_ao_frequency=0.,
                 cavity_ao_order=0,
                 core: Core = DummyCore()):
        super().__init__(rf_eo_source=rf_eo_source,
                         dac_pid=dac_pid,
                         ttl_pid_clear=ttl_pid_clear,
                         eo_shift_direction=eo_shift_direction,
                         wavemeter=wavemeter,
                         lock_data_container=lock_data_container,
                         siglent_freq_data_container=siglent_freq_data_container,
                         cavity_ao_frequency=cavity_ao_frequency,
                         cavity_ao_order=cavity_ao_order,
                         ttl_shutter=ttl_shutter,
                         core=core)
        self.dds_sw = dds_sw

    @kernel
    def on(self):
        self.dds_sw.on()
        self._used = True

    @kernel
    def off(self):
        self.dds_sw.off()

    @kernel
    def pulse(self, t):
        self.dds_sw.on()
        self._used = True
        delay(t)
        self.dds_sw.off()

    @kernel
    def init(self, init_siglent=False):
        if init_siglent:
            self.siglent.init()
        self.dds_sw._restore_defaults()
        self.dds_sw.set_dds(init=True)
        self.set_power(self.dac_pid.v)
        self.dds_sw.off()
        self.ttl_shutter.off()

    @kernel
    def reboot(self):
        self.dds_sw.set_dds(amplitude=self.dds_sw._amplitude_default)
        self.ttl_shutter.on()
        delay(3.e-3)


class RydbergTTLSwitchBeam(RydbergBeamBase):
    """980 nm beam: TTL-switched AO, siglent fiber EO frequency control."""
    def __init__(self,
                 rf_eo_source: SDG6000X_CH,
                 ttl_sw: TTL_OUT,
                 dac_pid: DAC_CH,
                 ttl_pid_clear: TTL_OUT,
                 eo_shift_direction,
                 wavemeter: WavemeterClient,
                 lock_data_container=DataContainer,
                 siglent_freq_data_container=DataContainer,
                 cavity_ao_frequency=0.,
                 cavity_ao_order=0,
                 core: Core = DummyCore()):
        super().__init__(rf_eo_source=rf_eo_source,
                         dac_pid=dac_pid,
                         ttl_pid_clear=ttl_pid_clear,
                         eo_shift_direction=eo_shift_direction,
                         wavemeter=wavemeter,
                         lock_data_container=lock_data_container,
                         siglent_freq_data_container=siglent_freq_data_container,
                         cavity_ao_frequency=cavity_ao_frequency,
                         cavity_ao_order=cavity_ao_order,
                         core=core)
        self.ttl_sw = ttl_sw

    # -------------------------------------------------------------------------
    # switching. Since 2026-12-10 the 980 is too intense to switch on at a
    # working power: on() and off() only ready the beam, at the PID setpoint
    # V_RY_980_SWITCH (0 V) unless one is given. The power comes from a ramp()
    # after on(). Neither advances the timeline.
    # -------------------------------------------------------------------------

    @kernel
    def on(self, v_pd=dv):
        """Writes the intensity-PID setpoint, then switches the 980 AO on.

        Args:
            v_pd (float, optional): PID setpoint (V) the beam is switched on at.
            Defaults to V_RY_980_SWITCH (0 V): the beam is readied, not set to
            a power -- ramp() it up afterwards.
        """
        if v_pd == dv:
            v_pd = V_RY_980_SWITCH
        self.dac_pid.set(v_pd)
        self.ttl_sw.on()
        self._used = True

    @kernel
    def off(self, v_pd=dv):
        """Switches the 980 AO off, then writes the intensity-PID setpoint.

        Args:
            v_pd (float, optional): PID setpoint (V) left after the switch-off.
            Defaults to V_RY_980_SWITCH (0 V).
        """
        if v_pd == dv:
            v_pd = V_RY_980_SWITCH
        self.ttl_sw.off()
        self.dac_pid.set(v_pd)

    @kernel
    def init(self, init_siglent=False):
        if init_siglent:
            self.siglent.init()
        self.dac_pid.set(self.dac_pid.v)
        self.ttl_sw.off()

    # -------------------------------------------------------------------------
    # ramps of the intensity-PID setpoint (dac_pid), in the style of the
    # tweezer / lightsheet ramps. No painting here: these hand off to the
    # single-channel DAC_CH ramps.
    #
    # The ramps only move the setpoint. They do not switch the beam on or off,
    # and they do not pulse ttl_pid_clear (set_power does): clearing the
    # integrator mid-ramp would kick the loop, and that TTL is shared with the
    # 405 PID. Each uses absolute timestamps, so it lasts exactly t, and leaves
    # dac_pid.v at v_end so the next ramp starts from there.
    # -------------------------------------------------------------------------

    @kernel(flags={"fast-math"})
    def ramp(self, t, v_end,
             v_start=dv,
             n_steps=di,
             cubic_ramp=False):
        """Ramps the 980 intensity-PID setpoint, linearly by default or on a
        smoothstep if cubic_ramp is True.

        Args:
            t (float): the ramp time (s).
            v_end (float): PID setpoint to end on (V).
            v_start (float, optional): PID setpoint to start from (V). Defaults
            to wherever the PID DAC currently sits.
            n_steps (int, optional): number of ramp steps. Defaults to
            N_RY_980_RAMP_STEPS.
            cubic_ramp (bool, optional): if True, uses a smoothstep (zero slope
            at both ends) instead of a linear ramp. Defaults to False.
        """
        if v_start == dv:
            v_start = self.dac_pid.v
        if n_steps == di:
            n_steps = N_RY_980_RAMP_STEPS

        if cubic_ramp:
            self.dac_pid.cubic_ramp(t, v_start, v_end, n_steps)
        else:
            self.dac_pid.linear_ramp(t, v_start, v_end, n_steps)

    @kernel(flags={"fast-math"})
    def cubic_ramp(self, t, v_end,
                   v_start=dv,
                   n_steps=di):
        """Smoothstep (zero slope at both ends) setpoint ramp. Arguments as for
        ramp()."""
        if v_start == dv:
            v_start = self.dac_pid.v
        if n_steps == di:
            n_steps = N_RY_980_RAMP_STEPS

        self.dac_pid.cubic_ramp(t, v_start, v_end, n_steps)

    @kernel(flags={"fast-math"})
    def adiabatic_ramp(self, t, v_end,
                       v_start=dv,
                       n_steps=di,
                       v_offset=0.02):
        """Constant-adiabaticity setpoint ramp (1/sqrt(v - v_offset) linear in
        time; see waxx.control.artiq.ramp_math.adiabatic_coeffs). Arguments as
        for ramp(), plus:

        Args:
            v_offset (float, optional): PID setpoint at zero optical power;
            power is taken proportional to (v - v_offset). Both v_start and
            v_end must be above it. Defaults to 0.02.
        """
        if v_start == dv:
            v_start = self.dac_pid.v
        if n_steps == di:
            n_steps = N_RY_980_RAMP_STEPS

        self.dac_pid.adiabatic_ramp(t, v_start, v_end, n_steps, v_offset)

    @kernel(flags={"fast-math"})
    def exponential_ramp(self, t, v_end,
                         v_start=dv,
                         tau=dv,
                         n_steps=di):
        """Exponential setpoint ramp, rescaled to land exactly on v_end at t.
        Arguments as for ramp(), plus:

        Args:
            tau (float, optional): time constant (s). Defaults to -t/3 (fast
            start, slow approach to v_end); positive tau flips the curvature.
            See waxx.control.artiq.ramp_math.exponential_coeffs.
        """
        if v_start == dv:
            v_start = self.dac_pid.v
        if n_steps == di:
            n_steps = N_RY_980_RAMP_STEPS
        if tau == dv:
            tau = -t / 3.

        self.dac_pid.exponential_ramp(t, v_start, v_end, n_steps, tau)