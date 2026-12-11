from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple, Union

import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import numpy as np

from kexp.base.feedback import (Feedback, READ_TWIST_SIGN, _feedback_kwargs_from_atomdata, feedback_grid_convention, map_estimate,
                                feedback_grid_derived, feedback_hypothesis_grid)


DEFAULT_OMEGA_GROUP_TOLERANCE_RAD_S = 2.0 * np.pi * 100.0

# Colormap shared by every trace-overlay plot (replay plots and optimizer
# fit-report overlays) so the same trace keeps the same colour across figures.
TRACE_CMAP_NAME = "tab20"


def _trace_color_list(n_traces: int) -> List[object]:
    """Return `n_traces` colours from the shared trace colormap, in plot order."""
    n = max(1, int(n_traces))
    cmap = plt.get_cmap(TRACE_CMAP_NAME, n)
    return [cmap(i) for i in range(n)]


def _require_atomdata_attr(obj, name, path_hint):
    if not hasattr(obj, name):
        raise ValueError(f"Missing {path_hint}.{name} required for plotting.")
    return getattr(obj, name)


@dataclass
class FeedbackReplayResult:
    """Container for replay/simulation outputs.

    Shapes use repeat on axis 0 and pulse-step on axis 1.

    Attributes
    ----------
    s_z_rr
        Resonance-track expectation value for each repeat and step.
        Shape: (N_repeat, N_step).
    P0_rr
        Posterior over frequency hypotheses for each repeat/step.
        Shape: (N_repeat, N_step, m).
    omega_control_rr
        Control omega used as experiment input per repeat/step (rad/s).
    omega_recomputed_rr
        Recomputed omega from posterior per repeat/step (rad/s).
    t_input_rr
        Reconstructed pulse-start time used as input to posterior update (s).
    t_s_z_rr
        Time associated with stored s_z values (post-measurement, s).
    k_rr
        Photon-count-equivalent measurement used by posterior update.
    apd_rr
        APD voltages used by replay/simulation (V).
    apd_norm_rr
        APD mapped to spin-like scale in [-1, 1] using the selected measurement model.
    omega_guess_list
        Frequency hypothesis grid used in this run (rad/s).
    zidx
        Index in omega_guess_list nearest to real resonance.
    state_rr
        Optional resonance Bloch trajectory [sx, sy, sz].
        Shape: (N_repeat, N_step, 3) when requested, else None.
    t_raman_pulse_rr
        Raman pulse time applied at each repeat/step (s), as used for the
        replay time base. Saved per shot for randomized-pulse-time runs;
        constant at p.t_raman_pulse for older datasets.
    dT_mu_rr
        Reconstructed inter-pulse gap following each pulse (machine units).
    metadata
        Additional run metadata and applied overrides.
    """

    s_z_rr: np.ndarray
    P0_rr: np.ndarray
    omega_control_rr: np.ndarray
    omega_recomputed_rr: np.ndarray
    t_input_rr: np.ndarray
    t_s_z_rr: np.ndarray
    k_rr: np.ndarray
    apd_rr: np.ndarray
    apd_norm_rr: np.ndarray
    omega_guess_list: np.ndarray
    zidx: int
    state_rr: Optional[np.ndarray] = None
    t_raman_pulse_rr: Optional[np.ndarray] = None
    dT_mu_rr: Optional[np.ndarray] = None
    metadata: Dict[str, object] = field(default_factory=dict)


class FeedbackReplayCore(Feedback):
    """Replay engine for feedback experiments using atomdata.

    Setting ``fr.p.<param> = value`` before calling replay will override that
    parameter for all subsequent replays.  The change is detected by comparing
    the current ``self.p`` against a baseline snapshot taken at construction
    time, so only explicitly modified attributes are treated as overrides.
    """

    # Maps self.p attribute name → kwargs key used by _apply_feedback_kwargs_to_params
    _P_ATTR_TO_KWARG: Dict[str, str] = {
        "feedback_grid_size": "feedback_grid_size",
        "t_raman_pulse": "t_raman_pulse",
        "t_raman_pulse_ideal": "t_raman_pulse_ideal",
        "t_raman_pulse_offset": "t_raman_pulse_offset",
        "t_img_pulse": "t_img_pulse",
        "t_raman_pi_pulse": "t_raman_pi_pulse",
        "amp_imaging": "amp_imaging",
        "frequency_raman_transition": "frequency_resonance",
        "frequency_lightshift": "frequency_z_lightshift",
        "back_action_coherence": "back_action_coherence",
        "read_twist_per_sz": "read_twist_per_sz",
        "back_action_coherence_slope": "back_action_coherence_slope",
        "read_alpha_lightshift": "read_alpha_lightshift",
        "feedback_fractional_grid_center_offset": "fractional_grid_center_offset",
        "feedback_fractional_initial_offset": "fractional_initial_offset",
        "feedback_guess_span_Omega": "guess_span_Omega",
        "frequency_feedback_grid_full_span": "full_span_hz",
        "feedback_grid_shift": "grid_shift",
        "N_photons_per_shot": "n_photons_per_shot",
        "std_n_photons_per_shot": "std_n_photons_per_shot",
        "v_apd_all_up": "v_apd_all_up",
        "v_apd_all_down": "v_apd_all_down",
        "feedback_measurement_midpoint_fraction": "feedback_measurement_midpoint_fraction",
        "feedback_measurement_midpoint_remap_enabled": "feedback_measurement_midpoint_remap_enabled",
        "t_io_update_pretrigger_mu": "t_io_update_pretrigger_mu",
        "t_ffu_pipeline_latency_fudge_mu": "t_ffu_pipeline_latency_fudge_mu",
    }

    def __init__(
        self,
        ad,
        omega_group_tolerance_rad_s: float = DEFAULT_OMEGA_GROUP_TOLERANCE_RAD_S,
    ):
        self.ad = ad
        self._run_id = int(getattr(getattr(ad, "run_info", None), "run_id", -1))
        self._apd_rr_cached = self._to_repeat_step(
            self._restore_shot_step_axis(ad.data.apd), "ad.data.apd")
        self._omega_rr_cached = None
        if hasattr(ad.data, "omega_raman"):
            self._omega_rr_cached = self._to_repeat_step(
                self._restore_shot_step_axis(ad.data.omega_raman), "ad.data.omega_raman")
        # Per-shot drawn raman pulse times (randomized-pulse-time runs). Older
        # datasets lack this container; _resolve_t_raman_pulse_rr then falls
        # back to the scalar p.t_raman_pulse, which reproduces the
        # pre-randomization replay exactly.
        self._t_raman_pulse_rr_cached = None
        if hasattr(ad.data, "t_raman_pulse"):
            self._t_raman_pulse_rr_cached = self._to_repeat_step(
                self._restore_shot_step_axis(ad.data.t_raman_pulse), "ad.data.t_raman_pulse")
        # The fastest loop's gap table (p.fastest_gap_table_on = 1, since 2026-12-01): ns added to the gap
        # after each pulse, per shot. Replaces the first-gap stretch in _add_gap_extra. None: no table.
        self._gap_extra_rr_mu = self._recorded_gap_extra_rr_mu(ad)
        # Per-shot APD endpoints the kernel used (older pre-shot runs with
        # p.preshot_endpoint_gain > 0: data.preshot_endpoints = [v_up, v_down,
        # N_photons_per_shot, updated] per shot; FeedbackExpt no longer takes them).
        # Replay applies them shot by shot; use_shot_endpoints = False replays the
        # same shots on the calibration instead (the paired comparison).
        self._shot_endpoints_rr = None
        if (hasattr(ad.data, "preshot_endpoints")
                and float(np.ravel(getattr(ad.p, "preshot_endpoint_gain", 0.0))[0]) > 0.0):
            self._shot_endpoints_rr = self._to_repeat_step(
                np.asarray(ad.data.preshot_endpoints, dtype=float), "ad.data.preshot_endpoints")
        self.use_shot_endpoints = True
        # Create independent copy of parameters so modifications don't affect shared atomdata
        self.p = copy.copy(ad.p)
        self._base_kwargs = self._build_base_feedback_kwargs(ad)
        self._omega_resonance_rad_s = 2.0 * np.pi * float(self._base_kwargs["frequency_resonance"])
        self.omega_group_tolerance_rad_s = float(omega_group_tolerance_rad_s)
        self._default_timing = self._get_default_timing_params()
        self._omega_group_cache_key: Optional[Tuple[object, ...]] = None
        self._omega_group_cache_value: Optional[Tuple[Tuple[int, ...], ...]] = None
        self._pulse_weight_profile_cache: Dict[Tuple[int, float, float], np.ndarray] = {}
        
        # Freeze t_between_pulses_mu so scanning t_raman_pulse, t_img_pulse, delta_t_mu
        # doesn't change it. Phase is recomputed with frozen t_between and new pulse timings.
        self._frozen_t_between_pulses_mu = int(self._default_timing.get("t_between_pulses_mu", 0))

        # The as-run scalar pulse time. Optimizer overrides of t_raman_pulse
        # shift the per-pulse effective times by (override - nominal) while the
        # as-run timeline stays frozen (see _run_shot_into_buffers).
        self._t_raman_pulse_nominal_recorded = self._scalar_from_maybe_array(
            self._base_kwargs.get("t_raman_pulse"), name="t_raman_pulse", fallback=0.0)

        # Non-pulse part of the kernel's per-step gap formula,
        #   dT_i = (slack + pretrigger + int64(t_pulse_i*1e9) + img + fifo) & ~7,
        # reconstructed from recorded params for per-pulse timeline replay.
        # Validated against the recorded t_between_pulses_mu at the nominal
        # pulse time; if that fails (older data formats), _compute_dT_rr_mu
        # falls back to the constant frozen gap, which is exact whenever the
        # pulse-time list is constant.
        self._t_between_base_mu = int(
            self._default_timing["t_calculation_slack_compensation_mu"]
            + self._default_timing["t_raman_set_pretrigger_mu"]
            + self._default_timing["t_img_pulse_mu"]
            + self._default_timing["t_fifo_mu"]
        )
        _nominal_mu = int(np.int64(self._t_raman_pulse_nominal_recorded * 1.0e9))
        self._t_between_base_valid = (
            ((self._t_between_base_mu + _nominal_mu) & ~7) == self._frozen_t_between_pulses_mu
        )

        self._apply_feedback_kwargs_to_params(self._base_kwargs)
        Feedback.__init__(self)
        # Snapshot self.p after initialization so later fr.p.x = val assignments
        # can be detected and honoured during replay reinitialisation.
        self._p_baseline: Dict[str, object] = self._snapshot_p_for_replay()

    def __getstate__(self) -> Dict[str, object]:
        """Drop non-picklable atomdata references for process-based workers."""
        state = dict(self.__dict__)
        state["ad"] = None
        state["_omega_group_cache_key"] = None
        state["_omega_group_cache_value"] = None
        state["_pulse_weight_profile_cache"] = {}
        return state

    def __setstate__(self, state: Dict[str, object]) -> None:
        self.__dict__.update(state)

    def _snapshot_p_for_replay(self) -> Dict[str, object]:
        """Return a dict of all replay-relevant self.p values keyed by attr name."""
        p = self.p
        return {attr: getattr(p, attr, None) for attr in self._P_ATTR_TO_KWARG}

    def _extract_p_user_overrides(self) -> Dict[str, object]:
        """Return a kwargs-keyed dict of self.p values that differ from the baseline snapshot.

        Only attributes that the user explicitly changed on ``fr.p`` after
        construction are returned.  The baseline is fixed at construction time
        and is never updated, so overrides persist across multiple replay calls.
        """
        p = self.p
        baseline = self._p_baseline
        overrides: Dict[str, object] = {}
        for attr, kwarg_key in self._P_ATTR_TO_KWARG.items():
            current_val = getattr(p, attr, None)
            baseline_val = baseline.get(attr)
            if current_val is None and baseline_val is None:
                continue
            if current_val is None or baseline_val is None:
                if current_val is not None:
                    overrides[kwarg_key] = current_val
                continue
            try:
                changed = bool(current_val != baseline_val)
            except (TypeError, ValueError):
                changed = True
            if changed:
                overrides[kwarg_key] = current_val
        return overrides

    def _apply_feedback_kwargs_to_params(self, kwargs: Dict[str, object]) -> None:
        """Apply replay keyword-style parameters onto ``self.p`` for Feedback init.

        ``Feedback.__init__`` now reads values from ``self.p`` instead of accepting
        replay kwargs directly, so replay-side overrides are mirrored onto params
        before reinitialization.
        """
        p = self.p

        if kwargs.get("feedback_grid_size") is not None:
            p.feedback_grid_size = int(kwargs["feedback_grid_size"])

        t_raman_pulse = kwargs.get("t_raman_pulse", kwargs.get("dt_eff"))
        if t_raman_pulse is not None:
            p.t_raman_pulse = float(t_raman_pulse)

        # t_raman_pulse_offset (the AOM/switch turn-on latency) and
        # t_raman_pulse_ideal express the same thing. The offset is the knob
        # _resolve_timing reads, so whichever one arrives here, both are written
        # and left consistent -- otherwise an override of one would be silently
        # overruled by the stale value of the other. _reinitialize_feedback drops
        # whichever the caller did not set, so scanning either one works.
        t_raman_pulse_offset = kwargs.get("t_raman_pulse_offset")
        t_raman_pulse_ideal = kwargs.get("t_raman_pulse_ideal", kwargs.get("dt_ideal"))
        if t_raman_pulse_offset is not None:
            p.t_raman_pulse_offset = float(t_raman_pulse_offset)
            p.t_raman_pulse_ideal = float(p.t_raman_pulse) - float(t_raman_pulse_offset)
        elif t_raman_pulse_ideal is not None:
            p.t_raman_pulse_ideal = float(t_raman_pulse_ideal)
            if hasattr(p, "t_raman_pulse_offset"):
                p.t_raman_pulse_offset = float(p.t_raman_pulse) - float(t_raman_pulse_ideal)

        if kwargs.get("t_img_pulse") is not None:
            p.t_img_pulse = float(kwargs["t_img_pulse"])

        if kwargs.get("t_raman_pi_pulse") is not None:
            p.t_raman_pi_pulse = float(kwargs["t_raman_pi_pulse"])

        if kwargs.get("amp_imaging") is not None:
            p.amp_imaging = float(kwargs["amp_imaging"])

        if kwargs.get("frequency_resonance") is not None:
            p.frequency_raman_transition = float(kwargs["frequency_resonance"])

        if kwargs.get("frequency_z_lightshift") is not None:
            p.frequency_lightshift = float(kwargs["frequency_z_lightshift"])

        if kwargs.get("back_action_coherence") is not None:
            p.back_action_coherence = float(kwargs["back_action_coherence"])

        # the state-dependent read model (kexp.base.feedback.READ_TWIST_SIGN)
        if kwargs.get("read_twist_per_sz") is not None:
            p.read_twist_per_sz = float(kwargs["read_twist_per_sz"])

        if kwargs.get("back_action_coherence_slope") is not None:
            p.back_action_coherence_slope = float(kwargs["back_action_coherence_slope"])

        if kwargs.get("read_alpha_lightshift") is not None:
            p.read_alpha_lightshift = float(kwargs["read_alpha_lightshift"])

        if kwargs.get("fractional_grid_center_offset") is not None:
            p.feedback_fractional_grid_center_offset = float(kwargs["fractional_grid_center_offset"])

        if kwargs.get("fractional_initial_offset") is not None:
            p.feedback_fractional_initial_offset = float(kwargs["fractional_initial_offset"])

        if kwargs.get("guess_span_Omega") is not None:
            p.feedback_guess_span_Omega = float(kwargs["guess_span_Omega"])

        if kwargs.get("full_span_hz") is not None:
            p.frequency_feedback_grid_full_span = float(kwargs["full_span_hz"])

        if kwargs.get("grid_shift") is not None:
            p.feedback_grid_shift = float(kwargs["grid_shift"])

        # Convention 2: the grid is fixed in Hz, so its Omega-unit numbers follow
        # the replay's t_pi (an override of t_raman_pi_pulse rescales Omega, not
        # the grid the experiment ran on)
        if feedback_grid_convention(p) >= 2:
            p.feedback_guess_span_Omega, p.feedback_initial_offset_Omega = feedback_grid_derived(
                float(p.frequency_feedback_grid_full_span), int(p.feedback_grid_size),
                float(p.t_raman_pi_pulse), float(p.feedback_fractional_initial_offset))
            self._span_Omega_written = float(p.feedback_guess_span_Omega)

        if kwargs.get("n_photons_per_shot") is not None:
            n_photons = float(kwargs["n_photons_per_shot"])
            p.n_photons_per_shot = n_photons
            p.N_photons_per_shot = n_photons

        if kwargs.get("std_n_photons_per_shot") is not None:
            std_photons = float(kwargs["std_n_photons_per_shot"])
            p.std_n_photons_per_shot = std_photons
            p.n_std_photons_per_shot = std_photons

        if kwargs.get("v_apd_all_up") is not None:
            p.v_apd_all_up = float(kwargs["v_apd_all_up"])

        if kwargs.get("v_apd_all_down") is not None:
            p.v_apd_all_down = float(kwargs["v_apd_all_down"])

        if kwargs.get("feedback_measurement_midpoint_fraction") is not None:
            p.feedback_measurement_midpoint_fraction = float(kwargs["feedback_measurement_midpoint_fraction"])

        if kwargs.get("feedback_measurement_midpoint_remap_enabled") is not None:
            p.feedback_measurement_midpoint_remap_enabled = bool(
                kwargs["feedback_measurement_midpoint_remap_enabled"]
            )

        if kwargs.get("t_io_update_pretrigger_mu") is not None:
            p.t_io_update_pretrigger_mu = int(kwargs["t_io_update_pretrigger_mu"])

        if kwargs.get("t_ffu_pipeline_latency_fudge_mu") is not None:
            p.t_ffu_pipeline_latency_fudge_mu = int(kwargs["t_ffu_pipeline_latency_fudge_mu"])

    def get_t_between_pulses_mu_frozen(self) -> int:
        """Get the frozen t_between_pulses_mu from when replay was created.
        
        This value is NOT recalculated when timing parameters (t_raman_pulse, t_img_pulse,
        t_io_update_pretrigger_mu, t_ffu_pipeline_latency_fudge_mu) are modified for scanning.
        Phase calculations in replay use this frozen value plus the scanned timing parameters
        to recompute the phase with ideal pulse area accounting.
        """
        return self._frozen_t_between_pulses_mu

    def _effective_feedback_grid_size(self) -> int:
        p = self.p
        if p is not None and hasattr(p, "feedback_grid_size"):
            return int(getattr(p, "feedback_grid_size"))

        if p is not None and hasattr(p, "omega_guess_list"):
            omega_guess = np.asarray(getattr(p, "omega_guess_list"), dtype=float).ravel()
            omega_guess = omega_guess[np.isfinite(omega_guess)]
            if omega_guess.size > 0:
                return int(omega_guess.size)

        return int(self.m)

    def _build_base_feedback_kwargs(self, ad) -> Dict[str, object]:
        kwargs = _feedback_kwargs_from_atomdata(ad)

        p = getattr(ad, "p", None)
        if p is None:
            raise ValueError("atomdata must provide ad.p with feedback parameters.")

        if kwargs.get("frequency_resonance") is None:
            raise ValueError("Missing ad.p.frequency_raman_transition required for replay.")
        if kwargs.get("t_raman_pi_pulse") is None:
            raise ValueError("Missing ad.p.t_raman_pi_pulse required for replay.")
        if kwargs.get("t_raman_pulse") is None and kwargs.get("dt_eff") is None:
            raise ValueError("Missing t_raman_pulse/dt_eff required for replay timing.")
        if kwargs.get("t_img_pulse") is None:
            raise ValueError("Missing ad.p.t_img_pulse required for replay timing.")
        if kwargs.get("back_action_coherence") is None:
            kwargs["back_action_coherence"] = float(getattr(p, "back_action_coherence", 1.0))

        if not hasattr(ad, "data") or not hasattr(ad.data, "apd"):
            raise ValueError("atomdata must provide ad.data.apd for replay.")

        if hasattr(p, "feedback_grid_size"):
            kwargs["feedback_grid_size"] = int(getattr(p, "feedback_grid_size"))
        elif hasattr(p, "omega_guess_list"):
            omega_guess = np.asarray(p.omega_guess_list, dtype=float)
            if omega_guess.ndim == 1 and omega_guess.size > 0:
                kwargs["feedback_grid_size"] = int(omega_guess.size)

        # The per-shot read model (p.feedback_read_model scanned: a per-shot A/B of two
        # read models), kept raw like the offset below; -1 = not interleaved.
        self._read_model_source = getattr(p, "feedback_read_model", -1.0)

        # Keep the raw value for per-repeat replay support when scanned in xvar.
        self._fractional_initial_offset_source = getattr(
            p,
            "feedback_fractional_initial_offset",
            kwargs.get("fractional_initial_offset", -5.0),
        )
        kwargs["fractional_initial_offset"] = self._scalar_from_maybe_array(
            self._fractional_initial_offset_source,
            name="feedback_fractional_initial_offset",
            fallback=-5.0,
        )

        # Convention 2 (kexp.base.feedback, 'hypothesis grid'): the grid shift,
        # kept raw like the offset (per shot from the xvars when scanned), and the
        # full span, which replay takes as one value for the run
        self._grid_shift_source = getattr(p, "feedback_grid_shift", 0.0)
        kwargs["grid_shift"] = self._scalar_from_maybe_array(
            self._grid_shift_source, name="feedback_grid_shift", fallback=0.0)
        if feedback_grid_convention(p) >= 2:
            full_span = np.unique(np.ravel(np.asarray(p.frequency_feedback_grid_full_span, dtype=float)))
            if full_span.size != 1:
                raise ValueError(
                    "frequency_feedback_grid_full_span varies shot to shot "
                    f"({full_span}): replay takes one grid width per run")
            kwargs["full_span_hz"] = float(full_span[0])

        return kwargs

    def _scalar_from_maybe_array(self, value, *, name: str, fallback: float) -> float:
        if value is None:
            return float(fallback)

        arr = np.asarray(value, dtype=float).ravel()
        if arr.size == 0:
            return float(fallback)
        if not np.isfinite(arr[0]):
            raise ValueError(f"{name} must contain finite values.")
        return float(arr[0])

    def _initialize_lightshift(self):
        super()._initialize_lightshift()
        self._initialize_read_models()

    def _initialize_read_models(self):
        """Older A/B runs (86509-86520): p.feedback_read_model scanned over {0, 1} picked, per shot,
        model 0 = the fixed read params or model 1 = p.read_model1_*. Removed from the kernel
        2026-10-30; kept here so those runs replay as they ran. Not scanned (-1, or absent):
        nothing changes per shot."""
        p = self.p
        rm = np.ravel(np.asarray(getattr(p, "feedback_read_model", -1.0), dtype=float))
        self.read_model_per_shot = bool(rm.size and np.all(np.isfinite(rm)) and np.any(rm >= 0.0))
        self.rm0_alpha_lightshift_on = self.read_alpha_lightshift_on
        self.rm0_alpha_lightshift = self.read_alpha_lightshift
        self.rm0_twist_on = self.read_twist_on
        self.rm0_twist = self.read_twist
        self.rm0_coherence_slope_on = self.read_coherence_slope_on
        self.rm0_coherence_slope = self.read_coherence_slope
        self.rm0_coherence = self.back_action_coherence
        a1 = float(getattr(p, "read_model1_alpha_lightshift", float("nan")))
        self.rm1_alpha_lightshift_on = bool(np.isfinite(a1))
        self.rm1_alpha_lightshift = a1 if self.rm1_alpha_lightshift_on else 0.0
        self.rm1_twist = READ_TWIST_SIGN * float(getattr(p, "read_model1_twist_per_sz", 0.0))
        self.rm1_twist_on = self.rm1_twist != 0.0
        self.rm1_coherence_slope = float(getattr(p, "read_model1_coherence_slope", 0.0))
        self.rm1_coherence_slope_on = self.rm1_coherence_slope != 0.0
        self.rm1_coherence = float(getattr(p, "read_model1_coherence", self.back_action_coherence))

    def select_read_model(self, model):
        """At the start of a shot: model >= 0.5 -> read model 1, else model 0. Does nothing unless
        the run scanned p.feedback_read_model."""
        if not self.read_model_per_shot:
            return
        m = "rm1_" if model >= 0.5 else "rm0_"
        self.read_alpha_lightshift_on = getattr(self, m + "alpha_lightshift_on")
        self.read_alpha_lightshift = getattr(self, m + "alpha_lightshift")
        self.read_twist_on = getattr(self, m + "twist_on")
        self.read_twist = getattr(self, m + "twist")
        self.read_coherence_slope_on = getattr(self, m + "coherence_slope_on")
        self.read_coherence_slope = getattr(self, m + "coherence_slope")
        self.back_action_coherence = getattr(self, m + "coherence")

    def _resolve_read_model_r(self, n_repeat: int) -> np.ndarray:
        """The read model of each shot (row): from the run's xvars when it was
        scanned (any number of xvars, in the replay's row order), else the run's
        p.feedback_read_model -- one value for every shot (-1: not interleaved),
        or one value per shot. Anything else raises."""
        per_shot = self._xvar_per_shot("feedback_read_model", n_repeat)
        if per_shot is not None:
            return per_shot
        values = np.asarray(getattr(self, "_read_model_source", -1.0), dtype=float).ravel()
        if values.size == 1:
            return np.full((n_repeat,), float(values[0]), dtype=float)
        if values.size == int(n_repeat):
            return values.astype(float)
        raise ValueError(
            f"feedback_read_model has {values.size} values for {n_repeat} shots and is not one "
            f"of the run's xvars: which shot used which model is unknown")

    def _resolve_fractional_initial_offset_r(
        self,
        n_repeat: int,
    ) -> np.ndarray:
        source = getattr(
            self.p,
            "feedback_fractional_initial_offset",
            self._fractional_initial_offset_source,
        )

        values = np.asarray(source, dtype=float).ravel()
        if values.size == 0:
            raise ValueError("feedback_fractional_initial_offset cannot be empty.")

        # Feedback.__init__ needs a scalar offset to build one grid, so
        # _base_kwargs reduces a scanned offset to its first element and
        # _apply_feedback_kwargs_to_params writes that scalar onto self.p. Reading
        # self.p alone would therefore replay every shot on shot 0's grid, even
        # though _run_shot_into_buffers calls _grid_for_offset per shot precisely
        # to honour the scan -- which is what _fractional_initial_offset_source was
        # kept for. Recover it, but only while self.p still holds that collapsed
        # first element, so a deliberate override (the optimizer registering this
        # parameter) still wins.
        raw = np.asarray(self._fractional_initial_offset_source, dtype=float).ravel()
        if (
            values.size == 1
            and raw.size == int(n_repeat)
            and raw.size > 1
            and np.isfinite(raw).all()
            and np.isclose(values[0], raw[0])
        ):
            values = raw
        # A run with several xvars (e.g. offset x read model): the raw value is not
        # one per shot, and the scalar above would replay every shot on shot 0's
        # grid. While self.p still holds the collapsed first element (no override),
        # take each shot's offset from the run's xvars, in the replay's row order.
        if values.size == 1 and raw.size > 0 and np.isclose(values[0], raw[0]):
            per_shot = self._xvar_per_shot("feedback_fractional_initial_offset", n_repeat)
            if per_shot is not None and per_shot.size > 1:
                values = per_shot
        if not np.all(np.isfinite(values)):
            raise ValueError("feedback_fractional_initial_offset must be finite.")

        if values.size == 1:
            values = np.full((n_repeat,), float(values[0]), dtype=float)
        elif values.size != int(n_repeat):
            raise ValueError(
                "feedback_fractional_initial_offset must be scalar or length N_repeat. "
                f"Got length {values.size} for N_repeat={n_repeat}."
            )

        # Always in Omega, what _grid_for_offset and the initial drive take: in
        # convention 2 the parameter is the fraction u of the largest allowed
        # offset, converted here with the replay's grid (kexp.base.feedback,
        # 'hypothesis grid')
        if feedback_grid_convention(self.p) >= 2:
            _, values = feedback_grid_derived(
                float(self.p.frequency_feedback_grid_full_span), int(self.p.feedback_grid_size),
                float(self.p.t_raman_pi_pulse), values)

        return np.asarray(values, dtype=float)

    def _get_default_timing_params(self) -> Dict[str, float]:
        p = self.p

        t_between = getattr(p, "t_between_pulses_mu", None)
        if t_between is None:
            t_calc = int(getattr(p, "t_calculation_slack_compensation_mu", 0))
            t_fifo = int(getattr(p, "t_fifo_mu", 1000))
            t_between = int(
                self.compute_t_between_pulses_mu(
                    t_calculation_slack_compensation_mu=t_calc,
                    t_raman_pulse=float(getattr(p, "t_raman_pulse", getattr(p, "dt_eff"))),
                    t_img_pulse=float(getattr(p, "t_img_pulse")),
                    t_fifo_mu=np.int64(t_fifo),
                )
            )

        return {
            "t_between_pulses_mu": int(t_between),
            "t_io_update_pretrigger_mu": int(getattr(p, "t_io_update_pretrigger_mu", 0)),
            "t_ffu_pipeline_latency_fudge_mu": int(getattr(p, "t_ffu_pipeline_latency_fudge_mu", 0)),
            # default mirrors the kernel's own default in
            # Feedback.compute_t_between_pulses_mu (and the fallback call above,
            # which relies on it). Defaulting to 0 here would silently shift
            # every reconstructed dT by 650 mu on data missing this param.
            "t_raman_set_pretrigger_mu": int(getattr(p, "t_raman_set_pretrigger_mu", 650)),
            "t_calculation_slack_compensation_mu": int(getattr(p, "t_calculation_slack_compensation_mu", 0)),
            "t_fifo_mu": int(getattr(p, "t_fifo_mu", 1000)),
            # recorded imaging pulse in mu, converted exactly as the kernel's
            # compute_t_between_pulses_mu does (int64 truncation)
            "t_img_pulse_mu": int(np.int64(float(getattr(p, "t_img_pulse", 0.0)) * 1.0e9)),
            # the fastest loop's first gap (pulse 0 -> 1) longer by this, ns (since 2026-11-05; recorded as
            # what ran, 0 for the standard loop; runs before it have no stretch)
            "first_gap_extra_mu": self._recorded_first_gap_extra_mu(p),
        }

    @staticmethod
    def _recorded_first_gap_extra_mu(p) -> int:
        """The first-gap stretch the run had: p.fastest_first_gap_extra_mu on a fastest-loop run
        (p.fast_path 2), else 0. A negative value (the unresolved auto setting) never ran as such: 0."""
        if int(np.ravel(getattr(p, "fast_path", 0))[0]) != 2:
            return 0
        extra = int(np.ravel(getattr(p, "fastest_first_gap_extra_mu", 0))[0])
        return extra if extra > 0 else 0

    def _recorded_gap_extra_rr_mu(self, ad):
        """(n_shots, N_pulses) int64 ns added to each gap by the fastest loop's gap table, or None when the
        table was off. ValueError when it was on and the per-shot record is missing or not whole numbers:
        the gaps cannot be rebuilt from the params alone. A shot never taken (its whole row NaN) gets 0."""
        if int(np.ravel(getattr(ad.p, "fastest_gap_table_on", 0))[0]) != 1:
            return None
        if not hasattr(ad.data, "fastest_gap_extra_mu"):
            raise ValueError("fastest_gap_table_on = 1 but data.fastest_gap_extra_mu is missing: "
                             "the gaps of this run cannot be rebuilt")
        extra = self._to_repeat_step(
            self._restore_shot_step_axis(ad.data.fastest_gap_extra_mu), "ad.data.fastest_gap_extra_mu")
        extra = np.array(extra, dtype=float)
        extra[np.all(np.isnan(extra), axis=1)] = 0.
        if not np.all(np.isfinite(extra)) or np.any(extra != np.round(extra)) or np.any(extra < 0):
            raise ValueError("data.fastest_gap_extra_mu must hold whole, non-negative ns for every shot taken")
        return extra.astype(np.int64)

    @staticmethod
    def _restore_shot_step_axis(arr):
        """Give a data-container array back its per-shot axis.

        A container holding one value per shot loads from atomdata as
        (n_shots,) -- the trailing size-1 per-shot axis is squeezed out (see
        waxx.config.data_vault.DataContainer.squeeze_axes). _to_repeat_step
        reads a 1D array as a single repeat of n steps, which is the right
        reading for a user-supplied flat override but the wrong one here: these
        are n shots of a single step. Restoring the axis keeps both readings
        correct. No-op for arrays that already carry a per-shot axis.
        """
        x = np.asarray(arr)
        if x.dtype != object and x.ndim == 1:
            return x[:, None]
        return arr

    def _to_repeat_step(self, arr, name: str) -> np.ndarray:
        x = np.asarray(arr)

        if x.dtype == object:
            rows = [np.asarray(row, dtype=float).ravel() for row in x]
            if len(rows) == 0:
                raise ValueError(f"{name} cannot be empty.")
            n_step = len(rows[0])
            for idx, row in enumerate(rows):
                if len(row) != n_step:
                    raise ValueError(
                        f"{name} has ragged row lengths; row 0 has {n_step}, row {idx} has {len(row)}."
                    )
            return np.vstack(rows)

        x = np.asarray(arr, dtype=float)
        if x.ndim == 1:
            return x.reshape(1, -1)
        if x.ndim == 2:
            return x
        if x.ndim > 2:
            # a run with several xvars: (*xvardims, step) -> one row per shot, in
            # C order -- the order _xvar_per_shot gives each xvar's values in
            return x.reshape(-1, x.shape[-1])
        raise ValueError(f"{name} must be 1D or 2D (repeat, step), got shape {x.shape}.")

    def _xvar_per_shot(self, key: str, n_repeat: int) -> Optional[np.ndarray]:
        """The value of xvar ``key`` for every shot row, in the replay's row order
        (the run's xvars, C order: the last xvar fastest, as _to_repeat_step
        flattens the data); None when ``key`` is not one of the run's xvars.
        Raises when the shot count does not match."""
        ad = getattr(self, "ad", None)
        # ad.xvarnames is an ndarray: 'or []' on it raises for two or more xvars
        xn = getattr(ad, "xvarnames", None)
        names = [] if xn is None else [str(n) for n in np.atleast_1d(xn).tolist()]
        if key not in names:
            return None
        axes = [np.asarray(x, dtype=float).ravel() for x in ad.xvars]
        values = np.meshgrid(*axes, indexing="ij")[names.index(key)].ravel()
        if values.size != int(n_repeat):
            raise ValueError(
                f"xvar {key}: {values.size} per-shot values from the run's xvars "
                f"({[len(a) for a in axes]}) but {n_repeat} shots in the data")
        return values

    def _resolve_trace_indices(
        self,
        n_traces: int,
        trace_indices: Optional[Union[int, Sequence[int]]] = None,
        *,
        name: str = "trace_indices",
    ) -> List[int]:
        if n_traces < 0:
            raise ValueError(f"n_traces must be non-negative, got {n_traces}.")

        if trace_indices is None:
            return list(range(int(n_traces)))

        if np.isscalar(trace_indices):
            raw_indices = [trace_indices]
        else:
            raw_indices = list(trace_indices)

        selected: List[int] = []
        for raw in raw_indices:
            idx = int(raw)
            if idx < 0:
                idx += int(n_traces)
            if idx < 0 or idx >= int(n_traces):
                raise ValueError(
                    f"{name} contains out-of-range index {int(raw)} for {n_traces} traces."
                )
            if idx not in selected:
                selected.append(idx)

        return selected

    def _broadcast_override(
        self,
        arr: Optional[Sequence[float]],
        name: str,
        n_repeat: int,
        n_step: int,
    ) -> Optional[np.ndarray]:
        if arr is None:
            return None

        x = np.asarray(arr, dtype=float)
        if x.ndim == 1:
            if x.shape[0] != n_step:
                raise ValueError(f"{name} length must be {n_step}, got {x.shape[0]}.")
            return np.tile(x.reshape(1, -1), (n_repeat, 1))
        if x.ndim == 2:
            if x.shape != (n_repeat, n_step):
                raise ValueError(f"{name} shape must be ({n_repeat}, {n_step}), got {x.shape}.")
            return x
        raise ValueError(f"{name} must be 1D or 2D, got shape {x.shape}.")

    def _resolve_grid(
        self,
    ) -> Tuple[np.ndarray, int]:
        freq_res = float(self._base_kwargs["frequency_resonance"])
        omega_res = 2.0 * np.pi * freq_res

        if hasattr(self.p, "omega_guess_list"):
            omega_saved = np.asarray(self.p.omega_guess_list, dtype=float).ravel()
        else:
            omega_saved = np.asarray(self.omega_guess_list, dtype=float).ravel()

        feedback_grid_size = getattr(self.p, "feedback_grid_size", None)
        if feedback_grid_size is None or int(feedback_grid_size) == omega_saved.size:
            omega_guess = omega_saved
        else:
            omega_guess = np.linspace(
                float(np.min(omega_saved)),
                float(np.max(omega_saved)),
                int(feedback_grid_size),
            )

        zidx = int(np.argmin(np.abs(omega_guess - omega_res)))
        return omega_guess, zidx

    def _reinitialize_feedback(
        self,
    ) -> Tuple[np.ndarray, int]:
        kwargs = dict(self._base_kwargs)

        # Honour any fr.p.x = val overrides set by the user before this replay call.
        # These take precedence over _base_kwargs.
        user_p_overrides = self._extract_p_user_overrides()

        # t_raman_pulse_offset and t_raman_pulse_ideal express the same thing.
        # Whichever one the caller actually set wins; the stale partner is
        # dropped so it cannot silently overwrite the override.
        if "t_raman_pulse_offset" in user_p_overrides:
            kwargs.pop("t_raman_pulse_ideal", None)
        elif "t_raman_pulse_ideal" in user_p_overrides:
            kwargs.pop("t_raman_pulse_offset", None)

        # Convention 2 derives the Omega-unit span from the grid width in Hz
        # (_apply_feedback_kwargs_to_params), which would silently undo this override
        if "guess_span_Omega" in user_p_overrides and feedback_grid_convention(self.p) >= 2:
            if float(user_p_overrides["guess_span_Omega"]) != getattr(self, "_span_Omega_written", None):
                raise ValueError(
                    "feedback_guess_span_Omega is derived in a feedback_grid_convention 2 run; "
                    "override frequency_feedback_grid_full_span (Hz) instead")
            del user_p_overrides["guess_span_Omega"] # the value this replay derived itself

        kwargs.update(user_p_overrides)

        self._apply_feedback_kwargs_to_params(kwargs)
        Feedback.__init__(self)  # computes omega_guess_list from formula

        # the index _initialize_frequency_grid snapped onto resonance (before any
        # convention-2 shift); in convention 1 the argmin it replaced, exactly
        zidx = int(self.p.feedback_resonance_grid_index)

        return self.omega_guess_list.copy(), int(zidx)

    def _grid_shift_scalar(self) -> float:
        """The run's one grid shift, for callers that do not pass a shot's own.
        Refuses a run whose shift varies shot to shot (scanned), unless an
        override on self.p sets one for every shot."""
        raw = np.ravel(np.asarray(getattr(self, "_grid_shift_source", 0.0), dtype=float))
        current = float(np.ravel(getattr(self.p, "feedback_grid_shift", 0.0))[0])
        if np.unique(raw).size > 1 and np.isclose(current, raw[0]):
            raise ValueError(
                f"feedback_grid_shift varies shot to shot ({np.unique(raw)}): pass the shot's "
                "grid_shift (_resolve_grid_shift_r) to _grid_for_offset")
        return current

    def _grid_and_resonance_index(
        self,
        fractional_initial_offset: float,
        grid_shift: Optional[float] = None,
    ) -> Tuple[np.ndarray, int, float]:
        """(grid, index snapped onto resonance, resonance's fractional index) for
        one shot: kexp.base.feedback.feedback_hypothesis_grid, the host copy of
        the kernel's construction. ``fractional_initial_offset`` is in Omega (what
        _resolve_fractional_initial_offset_r returns, in either convention)."""
        if grid_shift is None:
            grid_shift = self._grid_shift_scalar()
        return feedback_hypothesis_grid(
            float(self._omega_resonance_rad_s), float(self.Omega),
            float(self.p.feedback_guess_span_Omega), int(self.m),
            float(fractional_initial_offset), grid_shift=float(grid_shift),
            convention=feedback_grid_convention(self.p),
            center_exact=int(getattr(self.p, "feedback_grid_center_exact_offset", 0)))

    def _resolve_grid_shift_r(self, n_repeat: int) -> np.ndarray:
        """Each shot's feedback_grid_shift (grid steps; 0 in convention 1): an
        override set on self.p for every shot; otherwise the run's own -- per
        shot from its xvars when scanned, else its one value."""
        raw = np.ravel(np.asarray(getattr(self, "_grid_shift_source", 0.0), dtype=float))
        current = float(np.ravel(getattr(self.p, "feedback_grid_shift", 0.0))[0])
        if raw.size and np.isclose(current, raw[0]):
            per_shot = self._xvar_per_shot("feedback_grid_shift", n_repeat)
            if per_shot is not None:
                return np.asarray(per_shot, dtype=float)
            if np.unique(raw).size > 1:
                raise ValueError(
                    f"feedback_grid_shift holds {raw.size} values but is not one of the run's "
                    "xvars: which shot used which shift is unknown")
        return np.full((int(n_repeat),), current, dtype=float)

    def _grid_for_offset(
        self,
        fractional_initial_offset: float,
        grid_shift: Optional[float] = None,
    ) -> Tuple[np.ndarray, int]:
        """Recompute hypothesis grid and resonance index for a given initial offset.

        ``fractional_initial_offset`` is in Omega; ``grid_shift`` (convention 2,
        grid steps) is the run's one value when not given. The index returned is
        the point snapped onto resonance BEFORE the shift; resonance's fractional
        index after it is _grid_and_resonance_index's third value.

        The grid formula mirrors ``_initialize_frequency_grid``:
            grid[j] = omega_res + Omega * (center - span * linspace(-1,1,m)[j])
        with center = offset when the run has feedback_grid_center_exact_offset
        = 1 (runs from 2026-09-27 on) and round(offset) otherwise (every run
        before, whose files have no such parameter), followed by the rigid
        shift that snaps the nearest hypothesis exactly onto resonance
        (Feedback._initialize_frequency_grid in kexp/base/feedback.py).

        That shift is not cosmetic. The raw formula only lands a hypothesis on
        resonance when ``round(offset)`` happens to be a multiple of the grid
        spacing ``2*span/(m-1)``; otherwise the whole grid sits up to half a step
        off. Run 76272 (span 3.0, m 21, offset 2 -> spacing 0.3, 2/0.3 = 6.67) is
        exactly such a case: without the shift every hypothesis frequency is
        displaced by 0.1*Omega from the one the experiment actually drove, the
        grid contains no zero-detuning point at all, and the resonance bin that
        ``compute_posterior_peak_metrics`` scores against is not the resonance.
        """
        grid, zidx, _ = self._grid_and_resonance_index(fractional_initial_offset, grid_shift)
        return grid, zidx

    def _resolve_timing(
        self,
    ) -> Dict[str, float]:
        p = self.p
        timing = dict(self._default_timing)

        if hasattr(p, "t_io_update_pretrigger_mu"):
            timing["t_io_update_pretrigger_mu"] = int(getattr(p, "t_io_update_pretrigger_mu"))
        if hasattr(p, "t_ffu_pipeline_latency_fudge_mu"):
            timing["t_ffu_pipeline_latency_fudge_mu"] = int(getattr(p, "t_ffu_pipeline_latency_fudge_mu"))
        if hasattr(p, "t_between_pulses_mu"):
            timing["t_between_pulses_mu"] = int(getattr(p, "t_between_pulses_mu"))
        if hasattr(p, "t_raman_set_pretrigger_mu"):
            timing["t_raman_set_pretrigger_mu"] = int(getattr(p, "t_raman_set_pretrigger_mu"))

        dt_eff = float(self.p.t_raman_pulse)
        # Prefer the explicit turn-on latency. _run_shot_into_buffers turns
        # dt_eff - dt_ideal back into a per-pulse delay, so scanning the offset
        # moves every pulse's rotation area, including randomized-pulse-time runs
        # where the scalar t_raman_pulse_ideal cannot track the drawn times.
        t_offset = getattr(self.p, "t_raman_pulse_offset", None)
        if t_offset is not None:
            dt_ideal = dt_eff - float(t_offset)
        else:
            dt_ideal = float(self.p.t_raman_pulse_ideal)
        dt_img = float(self.p.t_img_pulse)

        timing["dt_eff"] = dt_eff
        timing["dt_ideal"] = dt_ideal
        timing["t_img_pulse"] = dt_img

        return timing

    def _resolve_apd_rr(self, apd_override_rr: Optional[Sequence[float]]) -> np.ndarray:
        if apd_override_rr is None:
            apd_rr = np.asarray(self._apd_rr_cached, dtype=float)
        else:
            apd_rr = self._to_repeat_step(apd_override_rr, "apd_override_rr")

        if apd_rr.shape[1] == 0:
            raise ValueError("APD input must contain at least one pulse step.")

        return apd_rr

    def _resolve_omega_rr(
        self,
        n_repeat: int,
        n_step: int,
        omega_override_rr: Optional[Sequence[float]],
    ) -> Optional[np.ndarray]:
        if omega_override_rr is not None:
            return self._broadcast_override(omega_override_rr, "omega_override_rr", n_repeat, n_step)

        if self._omega_rr_cached is not None:
            omega_rr = np.asarray(self._omega_rr_cached, dtype=float)
            omega_rr = self._trim_known_unused_trailing_column(omega_rr, "ad.data.omega_raman", n_step)
            if omega_rr.shape != (n_repeat, n_step):
                raise ValueError(
                    f"cached omega_raman shape {omega_rr.shape} does not match APD shape ({n_repeat}, {n_step})."
                )
            return omega_rr

        return None

    def _resolve_t_raman_pulse_rr(self, n_repeat: int, n_step: int) -> Tuple[np.ndarray, str]:
        """Per-shot, per-pulse raman pulse times actually applied by the experiment.

        Returns ``(t_raman_pulse_rr, source)`` with shape (n_repeat, n_step).
        New-format runs save the drawn times in ad.data.t_raman_pulse; older
        runs pulsed the scalar p.t_raman_pulse every step, so the fallback is a
        constant array at the recorded nominal -- with which the per-pulse
        replay reduces exactly to the pre-randomization behavior.
        """
        if self._t_raman_pulse_rr_cached is not None:
            t_rr = np.asarray(self._t_raman_pulse_rr_cached, dtype=float)
            t_rr = self._trim_known_unused_trailing_column(t_rr, "ad.data.t_raman_pulse", n_step)
            if t_rr.shape != (n_repeat, n_step):
                raise ValueError(
                    f"cached t_raman_pulse shape {t_rr.shape} does not match APD shape ({n_repeat}, {n_step})."
                )
            return t_rr, "measured"

        return (
            np.full((n_repeat, n_step), self._t_raman_pulse_nominal_recorded, dtype=float),
            "constant-param",
        )

    def _t_raman_pulse_seed_summary(self):
        """Per-shot pulse-time seeds (data.t_raman_pulse_seed) for result metadata.

        Returns the scalar seed when every shot used the same one, the
        per-shot int array otherwise, or None for datasets without the container.
        """
        seeds = getattr(getattr(self.ad, "data", None), "t_raman_pulse_seed", None)
        if seeds is None:
            return None
        seeds = np.asarray(seeds, dtype=float).ravel().astype(int)
        if seeds.size == 0:
            return None
        if np.all(seeds == seeds[0]):
            return int(seeds[0])
        return seeds

    def _compute_dT_rr_mu(self, t_raman_pulse_rr: np.ndarray) -> np.ndarray:
        """Reconstruct each shot's per-step inter-pulse gap (machine units).

        Mirrors the kernel's per-step recomputation in feedback_loop:
            dT_i = (slack + pretrigger + int64(t_pulse_i * 1e9) + img + fifo) & ~7
        using the recorded (frozen) non-pulse terms, so optimizer overrides of
        t_raman_pulse / t_img_pulse shift pulse areas without rewriting the
        as-run timeline (the same freezing policy as _frozen_t_between_pulses_mu).

        When the base terms cannot be validated against the recorded
        t_between_pulses_mu (pre-randomization data formats), falls back to the
        constant frozen gap -- exact whenever the pulse-time list is constant.
        """
        t_pulse = np.asarray(t_raman_pulse_rr, dtype=float)
        if not self._t_between_base_valid:
            if not np.allclose(t_pulse, t_pulse.flat[0]):
                import warnings
                warnings.warn(
                    "t_between_pulses_mu base terms could not be validated against the "
                    "recorded value; replaying a varying pulse-time list with a constant "
                    "inter-pulse gap. Timing may be off by up to 8 ns per step.",
                    UserWarning,
                )
            return self._add_first_gap_extra(
                np.full(t_pulse.shape, self._frozen_t_between_pulses_mu, dtype=np.int64))
        # .astype(np.int64) truncates toward zero, matching np.int64() in the kernel
        t_pulse_mu = (t_pulse * 1.0e9).astype(np.int64)
        dT = (np.int64(self._t_between_base_mu) + t_pulse_mu) & ~np.int64(7)
        return self._add_first_gap_extra(dT)

    def _add_first_gap_extra(self, dT: np.ndarray) -> np.ndarray:
        """The fastest loop stretches the gap after pulse 0 (index 0 on the step axis) by the recorded
        first_gap_extra_mu; the next step's phase and every later time follow from it, as in the kernel.
        With the gap table the recorded per-shot extras are used instead (they replace the first-gap stretch)."""
        table = getattr(self, "_gap_extra_rr_mu", None)
        if table is not None:
            if table.shape != dT.shape:
                raise ValueError(f"data.fastest_gap_extra_mu has shape {table.shape}, the gaps {dT.shape}")
            return dT + table
        extra =int(self._default_timing.get("first_gap_extra_mu", 0))
        if extra and dT.shape[-1] > 0:
            dT = np.array(dT, dtype=np.int64, copy=True)
            dT[..., 0] += np.int64(extra)
        return dT

    @staticmethod
    def _trim_known_unused_trailing_column(
        arr: np.ndarray, name: str, n_step: int, zero_atol: float = 1.0e-9
    ) -> np.ndarray:
        """Drop a known-dead trailing column from older HF_experiments/feedback runs.

        omega_raman/s_z/t data containers used to be sized N_pulses+1 (mirroring
        omega_raman_mesh/probabilities' reserved "before first pulse" row), but the
        feedback_loop kernel only ever wrote `put_data(value, i)` for i in
        range(N_pulses) -- no i+1 offset and no seeded index 0. So runs recorded
        before data_vault_feedback.py was fixed to size these at N_pulses carry one
        extra always-zero trailing column vs. apd. Trim it here so old runs still
        load; only trims when that column is actually all-zero, so real data is
        never silently discarded.
        """
        if arr.ndim < 2 or arr.shape[-1] != n_step + 1:
            return arr
        trailing = arr[..., -1]
        if not np.allclose(trailing, 0.0, atol=zero_atol):
            return arr
        import warnings
        warnings.warn(
            f"{name} has shape {arr.shape}, one column more than APD's {n_step} steps; "
            "trimming the unused all-zero trailing column left over from the old "
            "N_pulses+1 container sizing.",
            UserWarning,
        )
        return arr[..., :-1]

    def _normalize_apd(
        self,
        apd_rr: np.ndarray,
        *,
        feedback_measurement_midpoint_remap_enabled: Optional[bool] = None,
    ) -> np.ndarray:
        apd_arr = np.asarray(apd_rr, dtype=float)

        # Vectorized equivalent of spin_value_from_apd to avoid per-element Python overhead
        # during optimizer replay loops.
        photon_fraction = (apd_arr - float(self.v_apd_all_down)) / float(self.v_range)
        p1 = np.clip(photon_fraction, 0.0, 1.0)

        if feedback_measurement_midpoint_remap_enabled is None:
            use_midpoint_remap = bool(self.feedback_measurement_midpoint_remap_enabled)
        else:
            use_midpoint_remap = bool(feedback_measurement_midpoint_remap_enabled)

        if not use_midpoint_remap:
            return 2.0 * p1 - 1.0

        midpoint = float(self.feedback_measurement_midpoint_fraction)
        delta = midpoint - 0.5
        if abs(delta) < 1.0e-15:
            return 2.0 * p1 - 1.0

        discriminant = 0.25 - 4.0 * delta * (p1 - midpoint)
        discriminant = np.maximum(discriminant, 0.0)
        hz = (0.5 - np.sqrt(discriminant)) / (2.0 * delta)
        return np.clip(hz, -1.0, 1.0)

    def _resolve_result_apd_norm_rr(
        self,
        result: FeedbackReplayResult,
        *,
        feedback_measurement_midpoint_remap_enabled: Optional[bool] = None,
    ) -> np.ndarray:
        """Reuse stored APD normalization unless it was built with different settings.

        Stale-cache guard: the stored apd_norm_rr also depends on the midpoint
        fraction, which optimizers sweep between the replay that produced
        `result` and this call.
        """
        result_remap_enabled = bool(
            result.metadata.get(
                "feedback_measurement_midpoint_remap_enabled",
                self.feedback_measurement_midpoint_remap_enabled,
            )
        )
        remap_matches = (
            feedback_measurement_midpoint_remap_enabled is None
            or bool(feedback_measurement_midpoint_remap_enabled) == result_remap_enabled
        )

        stored_midpoint = result.metadata.get("feedback_measurement_midpoint_fraction")
        midpoint_matches = stored_midpoint is None or np.isclose(
            float(stored_midpoint),
            float(self.feedback_measurement_midpoint_fraction),
            rtol=0.0,
            atol=1.0e-15,
        )

        if remap_matches and midpoint_matches:
            return np.asarray(result.apd_norm_rr, dtype=float)

        return self._normalize_apd(
            result.apd_rr,
            feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
        )

    def _get_cached_pulse_weight_profile(
        self,
        n_points: int,
        *,
        pulse_weight_power: float = 0.0,
    ) -> np.ndarray:
        coherence = float(np.clip(self.back_action_coherence, 0.0, 1.0))
        cache_key = (int(n_points), float(pulse_weight_power), coherence)
        cached = self._pulse_weight_profile_cache.get(cache_key)
        if cached is not None:
            return cached

        profile = self._compute_pulse_weight_profile(
            n_points,
            pulse_weight_power=pulse_weight_power,
        )
        self._pulse_weight_profile_cache[cache_key] = profile
        return profile

    def _group_repeats_by_omega(
        self,
        omega_rr: np.ndarray,
        tolerance_rad_s: Optional[float] = None,
    ) -> List[List[int]]:
        tol = self.omega_group_tolerance_rad_s if tolerance_rad_s is None else float(tolerance_rad_s)
        omega_arr = np.asarray(omega_rr, dtype=float)
        cache_key = (
            int(omega_arr.__array_interface__["data"][0]),
            tuple(int(v) for v in omega_arr.shape),
            str(omega_arr.dtype),
            float(tol),
        )
        if self._omega_group_cache_key == cache_key and self._omega_group_cache_value is not None:
            return [list(group) for group in self._omega_group_cache_value]

        n_repeat = omega_arr.shape[0]
        if n_repeat <= 1:
            groups = [[idx] for idx in range(n_repeat)]
            self._omega_group_cache_key = cache_key
            self._omega_group_cache_value = tuple(tuple(group) for group in groups)
            return groups

        # For moderate repeat counts, compute all reference distances in one NumPy pass.
        # This preserves the existing first-reference grouping semantics while moving the
        # expensive max(abs(...)) work out of nested Python loops.
        use_vectorized_distance = n_repeat <= 512 and omega_arr.ndim == 2
        pairwise_within_tol = None
        if use_vectorized_distance:
            pairwise_within_tol = (
                np.max(np.abs(omega_arr[:, None, :] - omega_arr[None, :, :]), axis=2) <= tol
            )

        groups: List[List[int]] = []
        for r in range(n_repeat):
            placed = False
            for group in groups:
                ref = group[0]
                if pairwise_within_tol is not None:
                    is_match = bool(pairwise_within_tol[r, ref])
                else:
                    is_match = bool(np.max(np.abs(omega_arr[r] - omega_arr[ref])) <= tol)
                if is_match:
                    group.append(r)
                    placed = True
                    break
            if not placed:
                groups.append([r])

        self._omega_group_cache_key = cache_key
        self._omega_group_cache_value = tuple(tuple(group) for group in groups)
        return groups

    def average_by_omega_group(
        self,
        result: FeedbackReplayResult,
        *,
        use_stderr: bool = True,
        tolerance_rad_s: Optional[float] = None,
        feedback_measurement_midpoint_remap_enabled: Optional[bool] = None,
    ) -> List[Dict[str, np.ndarray]]:
        """Compute grouped averages for repeats sharing the same omega sequence."""
        groups = self._group_repeats_by_omega(result.omega_control_rr, tolerance_rad_s=tolerance_rad_s)
        apd_norm_rr = self._resolve_result_apd_norm_rr(
            result,
            feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
        )

        summaries: List[Dict[str, np.ndarray]] = []
        for members in groups:
            idx = np.asarray(members, dtype=int)
            n = max(1, len(members))
            denom = np.sqrt(float(n)) if use_stderr and n > 1 else 1.0

            apd_mean = np.mean(apd_norm_rr[idx], axis=0)
            apd_std = np.std(apd_norm_rr[idx], axis=0, ddof=1) if n > 1 else np.zeros(apd_norm_rr.shape[1])

            sz_mean = np.mean(result.s_z_rr[idx], axis=0)
            sz_std = np.std(result.s_z_rr[idx], axis=0, ddof=1) if n > 1 else np.zeros(result.s_z_rr.shape[1])

            omega_mean = np.mean(result.omega_control_rr[idx], axis=0)
            omega_comp_mean = np.mean(result.omega_recomputed_rr[idx], axis=0)

            summaries.append(
                {
                    "members": idx,
                    "t_input": np.mean(result.t_input_rr[idx], axis=0),
                    "t_s_z": np.mean(result.t_s_z_rr[idx], axis=0),
                    "apd_norm_mean": apd_mean,
                    "apd_norm_err": apd_std / denom,
                    "s_z_mean": sz_mean,
                    "s_z_err": sz_std / denom,
                    "omega_control_mean": omega_mean,
                    "omega_recomputed_mean": omega_comp_mean,
                }
            )

        return summaries

    def summarize_result_groups(
        self,
        result: FeedbackReplayResult,
        *,
        group_shots: bool = True,
        use_stderr: bool = True,
        tolerance_rad_s: Optional[float] = None,
        feedback_measurement_midpoint_remap_enabled: Optional[bool] = None,
    ) -> List[Dict[str, np.ndarray]]:
        """Return either omega-group summaries or one summary per shot.

        Parameters
        ----------
        group_shots
            If True, group repeats by shared omega-control sequence.
            If False, treat each repeat as its own fit group.
        """
        if group_shots:
            return self.average_by_omega_group(
                result,
                use_stderr=use_stderr,
                tolerance_rad_s=tolerance_rad_s,
                feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
            )

        apd_norm_rr = self._resolve_result_apd_norm_rr(
            result,
            feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
        )

        summaries: List[Dict[str, np.ndarray]] = []
        n_repeat = int(result.s_z_rr.shape[0])
        for repeat_idx in range(n_repeat):
            idx = np.asarray([repeat_idx], dtype=int)
            summaries.append(
                {
                    "members": idx,
                    "t_input": np.asarray(result.t_input_rr[repeat_idx], dtype=float),
                    "t_s_z": np.asarray(result.t_s_z_rr[repeat_idx], dtype=float),
                    "apd_norm_mean": np.asarray(apd_norm_rr[repeat_idx], dtype=float),
                    "apd_norm_err": np.zeros(apd_norm_rr.shape[1], dtype=float),
                    "s_z_mean": np.asarray(result.s_z_rr[repeat_idx], dtype=float),
                    "s_z_err": np.zeros(result.s_z_rr.shape[1], dtype=float),
                    "omega_control_mean": np.asarray(result.omega_control_rr[repeat_idx], dtype=float),
                    "omega_recomputed_mean": np.asarray(result.omega_recomputed_rr[repeat_idx], dtype=float),
                }
            )

        return summaries

    def replay_measured(
        self,
        *,
        include_photon_noise: Optional[bool] = None,
        update_raman_frequency: Optional[bool] = None,
        update_rabi_frequency: bool = False,
        control_omega_source: str = "measured",
        return_full_state: bool = False,
        n_jobs: int = 1,
        parallel_verbose: int = 0,
    ) -> FeedbackReplayResult:
        """Replay using measured APD and measured control omega by default.

        Replay parameters are sourced from ``self.p``.
        """
        return self._run_sequence(
            include_photon_noise=include_photon_noise,
            update_raman_frequency=update_raman_frequency,
            update_rabi_frequency=update_rabi_frequency,
            control_omega_source=control_omega_source,
            return_full_state=return_full_state,
            apd_override_rr=None,
            omega_override_rr=None,
            default_use_measured_apd=True,
            n_jobs=int(n_jobs),
            parallel_verbose=int(parallel_verbose),
        )

    def simulate_counterfactual(
        self,
        *,
        apd_input_rr: Optional[Sequence[float]] = None,
        omega_control_rr: Optional[Sequence[float]] = None,
        include_photon_noise: Optional[bool] = None,
        update_raman_frequency: Optional[bool] = None,
        update_rabi_frequency: bool = False,
        control_omega_source: str = "recomputed",
        return_full_state: bool = False,
        n_jobs: int = 1,
        parallel_verbose: int = 0,
    ) -> FeedbackReplayResult:
        """Run a what-if simulation with optional APD and omega inputs.

        Replay parameters are sourced from ``self.p``.
        """
        return self._run_sequence(
            include_photon_noise=include_photon_noise,
            update_raman_frequency=update_raman_frequency,
            update_rabi_frequency=update_rabi_frequency,
            control_omega_source=control_omega_source,
            return_full_state=return_full_state,
            apd_override_rr=apd_input_rr,
            omega_override_rr=omega_control_rr,
            default_use_measured_apd=False,
            n_jobs=int(n_jobs),
            parallel_verbose=int(parallel_verbose),
        )

    def simulate_feedback_run_apd(
        self,
        *,
        detuning_offset_Omega: float = 0.0,
        seed: int = 0,
        noise_scale: float = 1.0,
        include_photon_noise: bool = True,
        omega_control_rr: Optional[Sequence[float]] = None,
    ) -> Dict[str, object]:
        """Synthesise a closed-loop feedback run with a known injected resonance.

        The true resonance is placed ``detuning_offset_Omega`` away from
        ``p.frequency_raman_transition``, and the loop is run forward: each pulse
        drives at the frequency the posterior currently favours, the true Bloch
        vector is rotated by that drive, photons are drawn from the resulting
        ``s_z``, and the posterior consumes them and picks the next drive.

        This is what makes a null test possible.  Scoring a real run against
        ``p.frequency_raman_transition`` can only ever show self-consistency,
        because that number is itself a calibration.  Here the answer is known and
        deliberately *not* at the calibration label, so a pipeline that merely
        gravitates toward its own prior is caught: the joint posterior has to land
        on the injected offset, not on zero.

        ``simulate_pulse_train_apd`` in ``kexp.analysis.rabi_posterior`` is the
        open-loop analogue -- it holds the drive fixed, which is right for a Rabi
        calibration train but not for a feedback run whose drive hops every pulse.

        The synthetic run reuses the loaded run's shape and pulse schedule, so the
        returned ``apd_rr`` can be handed straight to ``simulate_counterfactual``.

        Parameters
        ----------
        detuning_offset_Omega
            True resonance minus the nominal one, in units of Omega.  Use a value
            that is *not* a multiple of the grid step to also probe off-grid truth.
        noise_scale
            Multiplies ``std_n_photons_per_shot`` when drawing photon counts.
        include_photon_noise
            Passed through to the posterior updates driving the loop.
        omega_control_rr
            OPEN-LOOP mode. When given, the drive frequency at every pulse is
            taken from this ``(n_repeat, n_step)`` schedule instead of from the
            posterior, and the posterior is stepped with
            ``update_raman_frequency=0`` so it never steers. This is what an
            experiment with ``update_raman_frequency_bool = 0`` and a
            precomputed pulse list actually does (``deterministic_bayesian``,
            ``simulation_check``); the closed-loop default cannot reproduce it,
            and scoring such a run against closed-loop synthetic data compares
            two different experiments.

        Returns
        -------
        dict
            ``apd_rr``, ``omega_control_rr``, ``s_z_true_rr``,
            ``omega_true_rad_s``, ``detuning_offset_Omega``.
        """
        n_repeat, n_step = np.asarray(self._apd_rr_cached, dtype=float).shape
        fractional_initial_offset_r = self._resolve_fractional_initial_offset_r(
            n_repeat=n_repeat)
        grid_shift_r = self._resolve_grid_shift_r(n_repeat)

        self._reinitialize_feedback()
        timing = self._resolve_timing()

        t_raman_pulse_rr, _ = self._resolve_t_raman_pulse_rr(
            n_repeat=n_repeat, n_step=n_step)
        dT_rr_mu = self._compute_dT_rr_mu(t_raman_pulse_rr)
        dT_rr_mu = dT_rr_mu + np.int64(
            int(timing["t_between_pulses_mu"]) - self._frozen_t_between_pulses_mu)

        tP_mu = int(timing["t_between_pulses_mu"])
        T_pre_mu = int(timing["t_io_update_pretrigger_mu"])
        dt_fudge_mu = int(timing["t_ffu_pipeline_latency_fudge_mu"])
        t_img = float(timing["t_img_pulse"])

        dt_shift = float(timing["dt_eff"]) - self._t_raman_pulse_nominal_recorded
        t_turn_on_delay = float(timing["dt_eff"]) - float(timing["dt_ideal"])

        omega_true = float(
            self._omega_resonance_rad_s + self.Omega * float(detuning_offset_Omega))
        n_photons = float(self.N_photons_per_shot)
        sigma_photons = float(self.std_n_photons_per_shot) * float(noise_scale)
        v_down = float(self.v_apd_all_down)
        v_range = float(self.v_range)

        omega_ctrl_fixed = None
        if omega_control_rr is not None:
            omega_ctrl_fixed = self._broadcast_override(
                omega_control_rr, "omega_control_rr", n_repeat, n_step)
        closed_loop = omega_ctrl_fixed is None

        rng = np.random.default_rng(int(seed))
        apd_rr = np.zeros((n_repeat, n_step), dtype=float)
        omega_control_rr = np.zeros((n_repeat, n_step), dtype=float)
        s_z_true_rr = np.zeros((n_repeat, n_step), dtype=float)

        read_model_r = (self._resolve_read_model_r(n_repeat) if self.read_model_per_shot
                        else None)
        for r in range(n_repeat):
            grid_r, _ = self._grid_for_offset(float(fractional_initial_offset_r[r]),
                                              float(grid_shift_r[r]))
            self.omega_guess_list = grid_r
            self.omega_sq_list = grid_r * grid_r
            if read_model_r is not None:
                self.select_read_model(float(read_model_r[r]))
            self.reset_feedback_state()

            t_pulse_s = np.asarray(t_raman_pulse_rr[r], dtype=float)
            dt_eff_s = t_pulse_s + dt_shift
            dt_ideal_s = dt_eff_s - t_turn_on_delay
            dT_mu_s = dT_rr_mu[r]
            t_in_s = np.concatenate(([0.0], np.cumsum(dT_mu_s[:-1]))) * 1.0e-9

            # True Bloch vector, starting where reset_feedback_state initialises
            # every hypothesis (self.initial_sz: +1, or -1 after the pre-shot pi pulse).
            sx, sy, sz = 0.0, 0.0, float(self.initial_sz)

            phase_tracker = 0.0
            omega_prev = 0.0
            self.omega_raman = float(
                self._omega_resonance_rad_s
                + self.Omega * float(fractional_initial_offset_r[r]))

            for i in range(n_step):
                omega_ctrl = (float(self.omega_raman) if closed_loop
                              else float(omega_ctrl_fixed[r, i]))
                # generate_posterior reads self.omega_raman as this pulse's drive;
                # in open-loop mode nothing else sets it to the scheduled value.
                self.omega_raman = omega_ctrl

                _gap_mu = tP_mu if i == 0 else int(dT_mu_s[i - 1])
                _t_old = _gap_mu - T_pre_mu + 4 + dt_fudge_mu
                _t_new = T_pre_mu - 4 - dt_fudge_mu
                phase_tracker += (_t_old * omega_prev + _t_new * omega_ctrl) * 1.0e-9

                t_in = float(t_in_s[i])
                dt_eff = float(dt_eff_s[i])
                dt_ideal = float(dt_ideal_s[i])

                # One hypothesis -- the true one -- stepped exactly as
                # generate_posterior steps each grid point (kexp/base/feedback.py
                # lines 205-256), so the synthetic data is generated by the same
                # physics the analysis assumes.
                delta_omega = omega_ctrl - omega_true
                norm_H = np.sqrt(self.Omega * self.Omega + delta_omega * delta_omega)
                if norm_H > 0.0:
                    inv_norm_H = 1.0 / norm_H
                    Omega_over_H = self.Omega * inv_norm_H
                    u_z = delta_omega * inv_norm_H
                    theta = -dt_ideal * norm_H
                    sin_H, cos_H = np.sin(theta), np.cos(theta)
                else:
                    Omega_over_H, u_z, sin_H, cos_H = 0.0, 0.0, 0.0, 1.0

                phi = phase_tracker - omega_true * t_in
                u_x = Omega_over_H * np.cos(phi)
                u_y = Omega_over_H * np.sin(phi)
                omc = 1.0 - cos_H

                hx = ((cos_H + omc * u_x * u_x) * sx
                      + (omc * u_x * u_y - sin_H * u_z) * sy
                      + (omc * u_x * u_z + sin_H * u_y) * sz)
                hy = ((omc * u_x * u_y + sin_H * u_z) * sx
                      + (cos_H + omc * u_y * u_y) * sy
                      + (omc * u_y * u_z - sin_H * u_x) * sz)
                hz = ((omc * u_x * u_z - sin_H * u_y) * sx
                      + (omc * u_y * u_z + sin_H * u_x) * sy
                      + (cos_H + omc * u_z * u_z) * sz)

                # The APD sees this z; back-action never touches it.
                p1 = float(self.expected_photon_fraction(hz))
                k_true = n_photons * p1
                if include_photon_noise and sigma_photons > 0.0:
                    k_true = k_true + rng.normal(0.0, sigma_photons)
                v_apd = v_down + k_true * v_range / n_photons

                # z rotation from the imaging light shift, then measurement
                # back-action on the transverse components only.
                alpha_z = dt_eff * (omega_true - omega_ctrl) - self.omega_z_lightshift * t_img
                if self.read_alpha_lightshift_on:
                    alpha_z = dt_eff * (omega_true - omega_ctrl) - self.read_alpha_lightshift
                # the state-dependent read (as the kernel; here the truth, so the
                # twist's sin / cos are exact, not the kernel's polynomials)
                if self.read_twist_on:
                    alpha_z = alpha_z + self.read_twist * hz
                coherence = self.back_action_coherence
                if self.read_coherence_slope_on:
                    coherence = float(np.clip(coherence + self.read_coherence_slope * hz, 0.0, 1.0))
                cos_z, sin_z = np.cos(alpha_z), np.sin(alpha_z)
                sx = (cos_z * hx + sin_z * hy) * coherence
                sy = (-sin_z * hx + cos_z * hy) * coherence
                sz = hz

                apd_rr[r, i] = v_apd
                omega_control_rr[r, i] = omega_ctrl
                s_z_true_rr[r, i] = hz

                # Advance the controller on the count the analysis would derive
                # from this voltage, so the loop closes on the same quantity.
                k_val = float(np.rint(n_photons * (v_apd - v_down) / v_range))
                self.t_raman_pulse_current = dt_eff
                self.t_raman_pulse_ideal_current = dt_ideal

                omega_prev = omega_ctrl
                omega_new, _, omega_std = self.generate_posterior(
                    k_val,
                    t_in,
                    phase_raman_pulse_start=phase_tracker,
                    update_raman_frequency=1 if closed_loop else 0,
                    update_rabi_frequency=0,
                    include_photon_noise=1 if include_photon_noise else 0,
                )
                # In open-loop mode the posterior still consumes every count, it
                # just does not choose the next drive -- so its suggestion is
                # deliberately discarded here.
                if closed_loop:
                    self.omega_raman = float(omega_new)
                self.Omega = float(omega_std)

        return {
            "apd_rr": apd_rr,
            "omega_control_rr": omega_control_rr,
            "s_z_true_rr": s_z_true_rr,
            "omega_true_rad_s": omega_true,
            "detuning_offset_Omega": float(detuning_offset_Omega),
        }

    def _run_shot_into_buffers(
        self,
        r: int,
        n_step: int,
        apd_rr: np.ndarray,
        t_raman_pulse_rr: np.ndarray,
        dT_rr_mu: np.ndarray,
        fractional_initial_offset_r: np.ndarray,
        grid_shift_r: np.ndarray,
        omega_measured_rr: Optional[np.ndarray],
        control_omega_source: str,
        timing: Dict[str, float],
        include_photon_noise: bool,
        update_raman_frequency: bool,
        update_rabi_frequency: bool,
        return_full_state: bool,
        zidx: int,
        s_z_rr: np.ndarray,
        P0_rr: np.ndarray,
        omega_control_rr: np.ndarray,
        omega_recomputed_rr: np.ndarray,
        t_input_rr: np.ndarray,
        t_s_z_rr: np.ndarray,
        k_rr: np.ndarray,
        state_rr: Optional[np.ndarray],
    ) -> None:
        """Process a single shot (repeat) and write outputs in-place.

        Using preallocated output buffers avoids per-shot tuple allocation and copy-back
        overhead, which is especially expensive in threaded replay runs.
        """
        # Rebuild hypothesis grid for this shot's initial offset — each xvar
        # value has a different grid center (round(initial_offset) in Omega units).
        grid_r, zidx = self._grid_for_offset(float(fractional_initial_offset_r[r]),
                                             float(grid_shift_r[r]))
        self.omega_guess_list = grid_r
        self.omega_sq_list = grid_r * grid_r
        # Convention 2 with a grid shift: no hypothesis sits on resonance, so the
        # resonance track is propagated on its own (_step_resonance_track, the
        # model of one more grid point exactly on resonance; it never enters P0).
        # Without a shift it is the hypothesis at zidx, exactly as before.
        off_grid = float(grid_shift_r[r]) != 0.0
        res_x, res_y, res_z = 0.0, 0.0, float(self.initial_sz)

        # this shot's read model, as the kernel's initialize_feedback selects it
        if self.read_model_per_shot:
            self.select_read_model(float(self._resolve_read_model_r(int(apd_rr.shape[0]))[r]))
        self.reset_feedback_state()

        phase_tracker = 0.0
        omega_prev = 0.0

        tP_mu = int(timing["t_between_pulses_mu"])
        T_pre_mu = int(timing["t_io_update_pretrigger_mu"])
        dt_fudge_mu = int(timing["t_ffu_pipeline_latency_fudge_mu"])
        t_img = float(timing["t_img_pulse"])

        # Per-pulse times for this shot. The as-run values set the timeline;
        # optimizer overrides act on the pulse areas fed to the posterior:
        # scanning t_raman_pulse shifts every drawn time by (override - nominal),
        # and t_raman_pulse_ideal moves the turn-on delay -- for constant-list
        # (older) runs both reduce exactly to the scalar behavior.
        t_pulse_s = np.asarray(t_raman_pulse_rr[r], dtype=float)
        dT_mu_s = dT_rr_mu[r]
        dt_shift = float(timing["dt_eff"]) - self._t_raman_pulse_nominal_recorded
        t_turn_on_delay = float(timing["dt_eff"]) - float(timing["dt_ideal"])
        dt_eff_s = t_pulse_s + dt_shift
        dt_ideal_s = dt_eff_s - t_turn_on_delay

        # Pulse-start times: pulse i starts after the gaps trailing pulses 0..i-1.
        t_in_s = np.concatenate(([0.0], np.cumsum(dT_mu_s[:-1]))) * 1.0e-9

        # This shot's endpoints as the kernel had them (per-shot endpoint runs);
        # _run_sequence puts the calibration back after the last shot.
        if self.use_shot_endpoints and getattr(self, "_shot_endpoints_rr", None) is not None:
            e = self._shot_endpoints_rr[r]
            self.v_apd_all_up, self.v_apd_all_down = float(e[0]), float(e[1])
            self.N_photons_per_shot = float(e[2])
            self.v_range = self.v_apd_all_up - self.v_apd_all_down

        # Precompute photon-count-equivalent measurements once per shot to reduce
        # per-step Python call overhead in the hot replay loop.
        k_vals = np.rint(
            float(self.N_photons_per_shot)
            * (np.asarray(apd_rr[r], dtype=float) - float(self.v_apd_all_down))
            / float(self.v_range)
        ).astype(float, copy=False)

        omega_guess_start_r = float(
            self._omega_resonance_rad_s + self.Omega * float(fractional_initial_offset_r[r])
        )

        if control_omega_source in {"measured", "override"}:
            self.omega_raman = float(omega_measured_rr[r, 0])
        else:
            self.omega_raman = omega_guess_start_r

        for i in range(n_step):
            if control_omega_source in {"measured", "override"}:
                omega_ctrl = float(omega_measured_rr[r, i])
            else:
                omega_ctrl = float(self.omega_raman)

            self.omega_raman = omega_ctrl

            # Phase model mirrors RamanBeamPair.io_update_and_phase_update with dt0=dt1=4 mu:
            # old-freq period = dT - T_pretrigger + dt0 + dt_fudge
            # new-freq period = T_pretrigger - dt0 - dt_fudge  (where dt0 = 4 mu)
            # dT is the gap since the previous pulse (per-step for randomized
            # pulse times); step 0 keeps the nominal tP_mu, matching the
            # kernel's pre-loop dT (it multiplies omega_prev = 0 regardless).
            _gap_mu = tP_mu if i == 0 else int(dT_mu_s[i - 1])
            _t_old = _gap_mu - T_pre_mu + 4 + dt_fudge_mu
            _t_new = T_pre_mu - 4 - dt_fudge_mu
            phase_tracker += (_t_old * omega_prev + _t_new * self.omega_raman) * 1.0e-9

            t_in = float(t_in_s[i])
            k_val = float(k_vals[i])

            # pulse i's effective/ideal times, read by generate_posterior
            self.t_raman_pulse_current = float(dt_eff_s[i])
            self.t_raman_pulse_ideal_current = float(dt_ideal_s[i])

            omega_prev = self.omega_raman
            if off_grid:
                # before generate_posterior: the same drive, Omega and pulse times
                res_x, res_y, res_z = self._step_resonance_track(
                    res_x, res_y, res_z, t_in, phase_tracker)
            omega_new, _, omega_std = self.generate_posterior(
                k_val,
                t_in,
                phase_raman_pulse_start=phase_tracker,
                update_raman_frequency=1 if update_raman_frequency else 0,
                update_rabi_frequency=1 if update_rabi_frequency else 0,
                include_photon_noise=1 if include_photon_noise else 0,
            )

            self.omega_raman = float(omega_new)
            self.Omega = float(omega_std)

            if not off_grid:
                res_x = float(self.state_x[zidx])
                res_y = float(self.state_y[zidx])
                res_z = float(self.state_z[zidx])
            s_z_rr[r, i] = res_z
            P0_rr[r, i, :] = self.P0
            omega_control_rr[r, i] = omega_ctrl
            omega_recomputed_rr[r, i] = float(self.omega_raman)
            t_input_rr[r, i] = t_in
            t_s_z_rr[r, i] = t_in + float(dt_eff_s[i]) + t_img
            k_rr[r, i] = k_val

            if return_full_state and state_rr is not None:
                state_rr[r, i, 0] = res_x
                state_rr[r, i, 1] = res_y
                state_rr[r, i, 2] = res_z

    def _step_resonance_track(
        self,
        sx: float,
        sy: float,
        sz: float,
        t: float,
        phase_raman_pulse_start: float,
    ) -> Tuple[float, float, float]:
        """One pulse and read of the model's spin at exactly resonance -- what
        generate_posterior does to each grid point, for one more point at
        omega_res: the same drive (self.omega_raman), Omega, pulse times, LUT
        trig, read model and back-action. Call it before generate_posterior.
        Off-grid runs only (convention 2, feedback_grid_shift != 0); with the
        point on the grid it reproduces state[zidx] to the LUT's rounding."""
        omega = float(self._omega_resonance_rad_s)
        Omega = float(self.Omega)
        delta_omega = float(self.omega_raman) - omega
        dt_eff = self.t_raman_pulse_current
        dt_ideal = self.t_raman_pulse_ideal_current

        norm_H = np.sqrt(Omega * Omega + delta_omega * delta_omega)
        if norm_H > 0.0:
            Omega_over_H = Omega / norm_H
            u_z = delta_omega / norm_H
            (sin_H, cos_H) = self.sincos_lut_interp(-dt_ideal * norm_H)
        else:
            Omega_over_H, u_z, sin_H, cos_H = 0.0, 0.0, 0.0, 1.0
        (sin_wt, cos_wt) = self.sincos_lut_interp(phase_raman_pulse_start - omega * t)
        u_x = Omega_over_H * cos_wt
        u_y = Omega_over_H * sin_wt
        omc = 1.0 - cos_H

        hx = ((cos_H + omc * u_x * u_x) * sx + (omc * u_x * u_y - sin_H * u_z) * sy
              + (omc * u_x * u_z + sin_H * u_y) * sz)
        hy = ((omc * u_x * u_y + sin_H * u_z) * sx + (cos_H + omc * u_y * u_y) * sy
              + (omc * u_y * u_z - sin_H * u_x) * sz)
        hz = ((omc * u_x * u_z - sin_H * u_y) * sx + (omc * u_y * u_z + sin_H * u_x) * sy
              + (cos_H + omc * u_z * u_z) * sz)

        alpha_z_lightshift = self.omega_z_lightshift * self.p.t_img_pulse
        if self.read_alpha_lightshift_on:
            alpha_z_lightshift = self.read_alpha_lightshift
        (sin_z, cos_z) = self.sincos_lut_interp(dt_eff * (omega - float(self.omega_raman))
                                                - alpha_z_lightshift)
        nx = cos_z * hx + sin_z * hy
        ny = -sin_z * hx + cos_z * hy
        if self.read_twist_on:
            d_twist = self.read_twist * hz
            cos_d = 1.0 - d_twist * d_twist * 0.5
            nx, ny = cos_d * nx + d_twist * ny, -d_twist * nx + cos_d * ny
        coherence = self.back_action_coherence
        if self.read_coherence_slope_on:
            coherence = min(max(coherence + self.read_coherence_slope * hz, 0.0), 1.0)
        return float(nx * coherence), float(ny * coherence), float(hz)


    def _run_sequence(
        self,
        *,
        include_photon_noise: Optional[bool],
        update_raman_frequency: Optional[bool],
        update_rabi_frequency: bool,
        control_omega_source: str,
        return_full_state: bool,
        apd_override_rr: Optional[Sequence[float]],
        omega_override_rr: Optional[Sequence[float]],
        default_use_measured_apd: bool,
        n_jobs: int = 1,
        parallel_verbose: int = 0,
    ) -> FeedbackReplayResult:
        if include_photon_noise is None:
            include_photon_noise = bool(getattr(self.p, "include_photon_noise", 1))

        if update_raman_frequency is None:
            update_raman_frequency = bool(getattr(self.p, "update_raman_frequency_bool", 1))

        if control_omega_source not in {"measured", "recomputed", "override"}:
            raise ValueError("control_omega_source must be one of: measured, recomputed, override.")

        if control_omega_source == "override" and omega_override_rr is None:
            raise ValueError("control_omega_source='override' requires omega_override_rr.")

        if (apd_override_rr is None) and (not default_use_measured_apd):
            raise ValueError("simulate_counterfactual requires apd_input_rr when not using measured APD.")

        apd_rr = self._resolve_apd_rr(apd_override_rr=apd_override_rr)
        n_repeat, n_step = apd_rr.shape
        fractional_initial_offset_r = self._resolve_fractional_initial_offset_r(n_repeat=n_repeat)
        grid_shift_r = self._resolve_grid_shift_r(n_repeat)

        omega_guess_list, zidx = self._reinitialize_feedback()

        timing = self._resolve_timing()

        # As-run per-pulse times and the timeline they imply. A user override
        # of p.t_between_pulses_mu still works as before: its difference from
        # the frozen value shifts every reconstructed gap.
        t_raman_pulse_rr, t_raman_pulse_source = self._resolve_t_raman_pulse_rr(
            n_repeat=n_repeat, n_step=n_step)
        dT_rr_mu = self._compute_dT_rr_mu(t_raman_pulse_rr)
        dT_rr_mu = dT_rr_mu + np.int64(
            int(timing["t_between_pulses_mu"]) - self._frozen_t_between_pulses_mu)

        omega_measured_rr = self._resolve_omega_rr(n_repeat=n_repeat, n_step=n_step, omega_override_rr=omega_override_rr)
        if control_omega_source in {"measured", "override"} and omega_measured_rr is None:
            raise ValueError("No omega control data available. Provide omega_override_rr or saved ad.data.omega_raman.")

        # Preallocate output arrays once and fill them in-place.
        s_z_rr = np.zeros((n_repeat, n_step), dtype=float)
        P0_rr = np.zeros((n_repeat, n_step, self.m), dtype=float)
        omega_control_rr = np.zeros((n_repeat, n_step), dtype=float)
        omega_recomputed_rr = np.zeros((n_repeat, n_step), dtype=float)
        t_input_rr = np.zeros((n_repeat, n_step), dtype=float)
        t_s_z_rr = np.zeros((n_repeat, n_step), dtype=float)
        k_rr = np.zeros((n_repeat, n_step), dtype=float)
        state_rr = np.zeros((n_repeat, n_step, 3), dtype=float) if return_full_state else None

        # Shot-level parallelism is NOT safe here. _run_shot_into_buffers mutates
        # shared instance state on every pulse -- self.P0, self.state_x/y/z,
        # self.omega_guess_list/omega_sq_list, self.omega_raman, self.Omega,
        # self.t_raman_pulse_current -- all of which are single arrays/scalars
        # allocated once by Feedback.__init__. Under backend='threading' concurrent
        # shots overwrite each other's Bloch state and posterior with no locking,
        # and the run returns wrong numbers silently rather than raising.
        # Process-level parallelism (optimizer outer_n_jobs) is unaffected: each
        # worker unpickles its own FeedbackReplay.
        if n_jobs != 1:
            raise ValueError(
                f"n_jobs={n_jobs} is not supported: the shot loop mutates shared "
                "posterior/Bloch state, so threaded replay silently corrupts results. "
                "Use the optimizer's outer_n_jobs (process-based) for parallelism."
            )

        for r in range(n_repeat):
            self._run_shot_into_buffers(
                r, n_step, apd_rr, t_raman_pulse_rr, dT_rr_mu,
                fractional_initial_offset_r, grid_shift_r, omega_measured_rr, control_omega_source, timing,
                include_photon_noise, update_raman_frequency, update_rabi_frequency,
                return_full_state, zidx,
                s_z_rr, P0_rr, omega_control_rr, omega_recomputed_rr, t_input_rr, t_s_z_rr, k_rr, state_rr,
            )

        # per-shot endpoints (if any) back to the calibration
        self.v_apd_all_up, self.v_apd_all_down = self.v_apd_all_up_cal, self.v_apd_all_down_cal
        self.v_range, self.N_photons_per_shot = self.v_range_cal, self.N_photons_per_shot_cal

        apd_norm_rr = self._normalize_apd(
            apd_rr,
        )

        return FeedbackReplayResult(
            s_z_rr=s_z_rr,
            P0_rr=P0_rr,
            omega_control_rr=omega_control_rr,
            omega_recomputed_rr=omega_recomputed_rr,
            t_input_rr=t_input_rr,
            t_s_z_rr=t_s_z_rr,
            k_rr=k_rr,
            apd_rr=apd_rr,
            apd_norm_rr=apd_norm_rr,
            omega_guess_list=omega_guess_list,
            zidx=int(zidx),
            state_rr=state_rr,
            t_raman_pulse_rr=t_raman_pulse_rr,
            dT_mu_rr=dT_rr_mu,
            metadata={
                "run_id": int(getattr(self, "_run_id", -1)),
                "N_repeat": int(n_repeat),
                "N_step": int(getattr(self.p, "N_pulses", n_step)),
                "t_raman_pulse_source": t_raman_pulse_source,
                "t_raman_pulse_seed": self._t_raman_pulse_seed_summary(),
                "feedback_grid_size": self._effective_feedback_grid_size(),
                "control_omega_source": str(control_omega_source),
                "include_photon_noise": bool(include_photon_noise),
                "update_raman_frequency": bool(update_raman_frequency),
                "update_rabi_frequency": bool(update_rabi_frequency),
                "feedback_measurement_midpoint_remap_enabled": bool(
                    self.feedback_measurement_midpoint_remap_enabled
                ),
                "feedback_measurement_midpoint_fraction": float(
                    self.feedback_measurement_midpoint_fraction
                ),
                "timing": timing,
            },
        )


class FeedbackReplay(FeedbackReplayCore):
    """Notebook-friendly wrapper around FeedbackReplayCore.

    This subclass keeps plotting and quick-analysis helpers separate from the
    core replay engine so simulation methods stay focused and readable.
    """

    def apd_to_sz(
        self,
        apd,
        *,
        feedback_measurement_midpoint_remap_enabled: Optional[bool] = None,
    ):
        """Convert APD voltage value(s) into measured spin-like Sz.

        This applies the same APD calibration and optional midpoint remap used
        by replay and fitting code, so notebook checks match the feedback model.
        Scalars return a float; array-like inputs return a NumPy array.
        """
        apd_arr = np.asarray(apd, dtype=float)
        sz = self._normalize_apd(
            apd_arr,
            feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
        )
        if apd_arr.ndim == 0:
            return float(sz)
        return np.asarray(sz, dtype=float)

    def compute_convergence_score(
        self,
        result: FeedbackReplayResult,
        *,
        sigma_omega: float = 1.0,
    ) -> float:
        """Compute mean per-shot Gaussian convergence score for the last pulse.

        For each shot the last-pulse recomputed omega (posterior mean) is
        converted to a detuning in units of Omega (Rabi frequency).  A Gaussian
        score ``exp(-0.5 * delta^2 / sigma_omega^2)`` is computed per shot and
        averaged across all shots.  Score equals 1.0 when every shot ends
        exactly at resonance, decaying toward 0 as shots diverge.

        Parameters
        ----------
        result
            Replay result from ``replay_measured(...)`` or similar.
        sigma_omega
            Gaussian width in Omega units.  Default 1.0 (one grid step width).

        Returns
        -------
        float
            Mean convergence score in [0, 1].
        """
        omega_last = np.asarray(result.omega_recomputed_rr[:, -1], dtype=float)
        omega_res = float(self._omega_resonance_rad_s)
        Omega = np.pi / float(self.p.t_raman_pi_pulse)
        detuning = (omega_last - omega_res) / Omega
        sigma = max(float(sigma_omega), 1.0e-12)
        scores = np.exp(-0.5 * detuning * detuning / (sigma * sigma))
        return float(np.mean(scores))

    def _true_resonance_indices(self, result: FeedbackReplayResult) -> np.ndarray:
        """Per-shot index of the exact-resonance hypothesis, in that shot's grid.

        ``result.zidx`` is a single run-level value from ``_reinitialize_feedback``,
        but ``_run_shot_into_buffers`` rebuilds the grid per shot from that shot's
        ``feedback_fractional_initial_offset`` and writes ``P0_rr[r]`` against it.
        For a run that scans the initial offset the two disagree, so the index has
        to be recomputed shot by shot.

        FRACTIONAL (float): a convention-2 run with a grid shift has resonance
        between grid points, at the snapped index + feedback_grid_shift (it
        moves the grid up in frequency, and the grid is stored descending).
        Without a shift every value is a whole number, the index as before.
        """
        n_repeat = int(result.P0_rr.shape[0])
        offset_r = self._resolve_fractional_initial_offset_r(n_repeat=n_repeat)
        shift_r = self._resolve_grid_shift_r(n_repeat)
        return np.asarray(
            [self._grid_and_resonance_index(float(o), float(s))[2]
             for o, s in zip(offset_r, shift_r)], dtype=float)

    @staticmethod
    def _p_at_resonance(P0: np.ndarray, true_idx: np.ndarray) -> np.ndarray:
        """Each shot's posterior mass in the grid cell that holds resonance: the
        point at round(true_idx); on a cell boundary (resonance exactly half way
        between two points, feedback_grid_shift = +-1/2) the mean of the two.
        With resonance on a point, exactly P0 there."""
        rows = np.arange(P0.shape[0])
        lo = np.floor(true_idx + 1.0e-9).astype(int)
        frac = true_idx - lo
        at_point = P0[rows, np.clip(np.rint(true_idx).astype(int), 0, P0.shape[1] - 1)]
        boundary = np.isclose(frac, 0.5, atol=1.0e-9)
        if np.any(boundary):
            hi = np.clip(lo + 1, 0, P0.shape[1] - 1)
            at_point = np.where(boundary, 0.5 * (P0[rows, lo] + P0[rows, hi]), at_point)
        return at_point

    def check_posterior_peak_preconditions(
        self,
        result: FeedbackReplayResult,
        *,
        strict: bool = True,
    ) -> Dict[str, object]:
        """Validate that a run can carry a meaningful posterior-peak score.

        Three things silently invalidate the metric:

        remesh
            ``maybe_remesh`` moves the hypothesis grid mid-shot, but
            ``FeedbackReplayCore`` never calls it, so replay diverges from what
            physically happened whenever the run had remeshing enabled.
        timing
            When ``_t_between_base_valid`` is False the inter-pulse gaps come from
            a constant fallback, and the posterior phase
            ``phi = phase_raman_pulse_start - omega0*t`` accumulates that error
            over every pulse.
        degenerate offsets
            With ``feedback_fractional_initial_offset == 0`` for every shot the
            grid already starts centred on the assumed resonance, so a model that
            barely updates ``P0`` still scores near 1. The metric only has teeth
            when the run scans the offset.

        ``strict`` raises on the first two. The third is always just a warning: a
        zero-offset run is still worth scoring, only not worth optimising against.
        """
        n_repeat = int(result.P0_rr.shape[0])
        offset_r = self._resolve_fractional_initial_offset_r(n_repeat=n_repeat)
        remesh_threshold = float(getattr(self.p, "feedback_remesh_threshold_Omega", 0.0))
        degenerate = bool(np.all(offset_r == 0.0))

        # With update_raman_frequency_bool = 0 the posterior never sets the next
        # drive, so a 'recomputed' replay reproduces the 'measured' one and the
        # two-mode comparison is vacuous. This is a property of how the run was
        # taken, not of the analysis, so it is a warning rather than a failure.
        updates_drive = bool(getattr(self.p, "update_raman_frequency_bool", 1))

        # A run that scanned feedback_fractional_initial_offset carries one offset
        # per shot in _fractional_initial_offset_source, and _run_shot_into_buffers
        # calls _grid_for_offset per shot precisely to honour that. But
        # _apply_feedback_kwargs_to_params writes the offset onto self.p through
        # float(), collapsing the array to its first element, and
        # _resolve_fractional_initial_offset_r reads self.p first -- so every shot
        # is replayed on shot 0's grid. P0_rr then does not describe the experiment
        # and no score computed from it means anything.
        source = np.asarray(
            getattr(self, "_fractional_initial_offset_source", offset_r), dtype=float
        ).ravel()
        offsets_collapsed = bool(
            source.size == n_repeat
            and np.unique(source).size > 1
            and np.unique(offset_r).size == 1
        )

        problems: List[str] = []
        if remesh_threshold != 0.0:
            problems.append(
                f"feedback_remesh_threshold_Omega = {remesh_threshold:g} (remeshing was "
                "enabled), but FeedbackReplayCore never calls maybe_remesh, so the "
                "replayed hypothesis grid is not the one the experiment used."
            )
        if offsets_collapsed:
            problems.append(
                "the run scans feedback_fractional_initial_offset over "
                f"{int(np.unique(source).size)} values, but replay collapsed it to the "
                f"single value {float(offset_r[0]):g}, so every shot was replayed on "
                "shot 0's hypothesis grid instead of its own."
            )
        if not self._t_between_base_valid:
            problems.append(
                "inter-pulse gaps are reconstructed from the constant fallback "
                "(_t_between_base_valid is False), so the posterior phase error "
                "accumulates over every pulse."
            )

        report: Dict[str, object] = {
            "remesh_threshold_Omega": remesh_threshold,
            "remesh_replayed": bool(remesh_threshold == 0.0),
            "timing_base_valid": bool(self._t_between_base_valid),
            "offsets_degenerate": degenerate,
            "n_unique_offsets": int(np.unique(offset_r).size),
            "updates_drive": updates_drive,
            "offsets_collapsed": offsets_collapsed,
            "problems": problems,
        }

        if problems and strict:
            raise ValueError(
                "This run cannot carry a meaningful posterior-peak score:\n  - "
                + "\n  - ".join(problems)
                + "\nPass strict=False to score it anyway."
            )
        for message in problems:
            print(f"[posterior-peak] warning: {message}")
        if not updates_drive:
            print(
                "[posterior-peak] warning: update_raman_frequency_bool = 0, so the "
                "posterior never chose the next drive frequency. A 'recomputed' replay "
                "then reproduces the 'measured' one and the two-mode comparison says "
                "nothing -- score this run in 'measured' mode only."
            )
        if degenerate:
            print(
                "[posterior-peak] warning: every shot has "
                "feedback_fractional_initial_offset = 0, so the hypothesis grid starts "
                "centred on the assumed resonance. A model that barely updates P0 still "
                "scores near 1 -- scan the offset before optimising against this."
            )
        return report

    def compute_posterior_peak_metrics(
        self,
        result: FeedbackReplayResult,
        *,
        step_index: int = -1,
        sigma_bins: float = 1.5,
        tolerance_bins: int = 0,
    ) -> Dict[str, float]:
        """Score how often the per-shot posterior peaks at the true resonance.

        Reads ``result.P0_rr[:, step_index, :]`` -- the posterior each shot ended
        with -- and compares its peak against that shot's exact-resonance grid
        index. Nothing is re-simulated: the replay already ran the real
        ``generate_posterior``. ``_initialize_frequency_grid`` shifts the grid so
        one hypothesis lands exactly on resonance, so "peaks at resonance" is
        exactly ``argmax(P0) == true_idx``. A convention-2 run with a grid shift
        has resonance between points (``true_idx`` fractional): there the hit is
        the peak at the nearest point (both at a shift of +-1/2), and ``p_true``
        the mass in the cell holding resonance (_p_at_resonance).

        Scoring is deliberately split in two. ``hit_rate`` is the literal question,
        but it is an integer count over shots, so as a function of any model
        parameter it is a staircase with wide plateaus -- fine for a grid scan,
        poor for the GP surrogate in ``fit(method='bayesian')``. ``gaussian_mass``
        weights the whole posterior by its distance from the resonance bin, which
        is smooth in the model parameters because ``P0`` is, and degrades
        gracefully (off-by-one beats off-by-ten). Optimise the second, quote the
        first.

        Parameters
        ----------
        step_index
            Which pulse's posterior to score. ``-1`` (default) is the final one.
        sigma_bins
            Width of the Gaussian weight, in grid steps.
        tolerance_bins
            A shot counts as a hit when its peak is within this many grid steps of
            resonance. ``0`` (default) demands the exact bin.

        Returns
        -------
        dict
            ``hit_rate``, ``hit_rate_stderr``, ``gaussian_mass``,
            ``mean_abs_index_error``, ``tie_fraction``,
            ``flat_posterior_fraction``, ``n_repeat``.
        """
        P0_final = np.asarray(result.P0_rr[:, int(step_index), :], dtype=float)
        true_idx = self._true_resonance_indices(result)
        n_repeat, m = P0_final.shape
        j = np.arange(m)

        argmax_idx = np.argmax(P0_final, axis=1)
        max_prob = P0_final[np.arange(n_repeat), argmax_idx]
        # the mean index of a tie, as the kernel's drive rule (map_estimate)
        peak_idx = map_estimate(P0_final, j)

        # np.argmax silently takes the first of several equal maxima, so a tied
        # posterior scores as a hit or a miss on grid ordering alone. Count them,
        # so a run that is mostly ties cannot look decisive.
        tie_fraction = float(
            np.mean(np.sum(np.isclose(P0_final, max_prob[:, None]), axis=1) > 1))

        # generate_posterior treats max_prob < 1.15/m as "no peak" and falls back
        # to the posterior mean (kexp/base/feedback.py:320-326). Those shots have
        # not converged; report them rather than letting them pass as neutral.
        flat_fraction = float(np.mean(max_prob < 1.15 / m))

        # A hit: the peak within tolerance_bins of the point(s) nearest resonance.
        # With resonance on a point this is |peak - true_idx| <= tolerance_bins, as
        # before; off grid (feedback_grid_shift) it is within tolerance_bins + 1/2,
        # so at a shift of +-1/2 both neighbours count.
        hit = np.abs(peak_idx - true_idx) <= int(tolerance_bins) + 0.5 + 1.0e-9
        hit_rate = float(np.mean(hit))

        sigma = max(float(sigma_bins), 1.0e-12)
        weight = np.exp(-0.5 * ((j[None, :] - true_idx[:, None]) / sigma) ** 2)
        gaussian_mass_r = np.sum(P0_final * weight, axis=1)
        gaussian_mass = float(np.mean(gaussian_mass_r))

        # A uniform posterior collects sum_j (1/m)*w_j regardless of the data --
        # a free floor of roughly sqrt(2*pi)*sigma/m (0.179 at m=21, sigma=1.5).
        # Since a confident-but-3-bins-wrong posterior scores only 0.135, plain
        # gaussian_mass can pay a candidate more for flattening P0 than for being
        # informative. Report the floor and the excess over it so that incentive
        # is visible, and expose log_score, which has no such floor.
        gaussian_mass_uniform_r = np.sum(weight, axis=1) / float(m)
        gaussian_mass_uniform = float(np.mean(gaussian_mass_uniform_r))

        # Proper scoring rule: log P0 at the true hypothesis. Uniform scores
        # exactly -log(m); confidently wrong is punished without bound, so there
        # is no hedging optimum. Clipped only to keep -inf out of the mean.
        p_true = self._p_at_resonance(P0_final, true_idx)
        log_score_r = np.log(np.clip(p_true, 1.0e-300, None))
        log_score = float(np.mean(log_score_r))

        def _stderr(x: np.ndarray) -> float:
            x = np.asarray(x, dtype=float)
            if x.size < 2:
                return 0.0
            return float(np.std(x, ddof=1) / np.sqrt(x.size))

        return {
            "hit_rate": hit_rate,
            "hit_rate_stderr": float(
                np.sqrt(max(hit_rate * (1.0 - hit_rate), 0.0) / max(n_repeat, 1))),
            "gaussian_mass": gaussian_mass,
            "gaussian_mass_stderr": _stderr(gaussian_mass_r),
            "gaussian_mass_uniform": gaussian_mass_uniform,
            "gaussian_mass_excess": gaussian_mass - gaussian_mass_uniform,
            "log_score": log_score,
            "log_score_stderr": _stderr(log_score_r),
            "log_score_uniform": float(-np.log(max(m, 1))),
            "p_true_mean": float(np.mean(p_true)),
            "mean_abs_index_error": float(np.mean(np.abs(argmax_idx - true_idx))),
            "tie_fraction": tie_fraction,
            "flat_posterior_fraction": flat_fraction,
            "n_repeat": int(n_repeat),
        }

    def compute_joint_posterior(
        self,
        result: FeedbackReplayResult,
        *,
        step_index: int = -1,
        n_grid: Optional[int] = None,
    ) -> Dict[str, object]:
        """Combine every shot's final posterior into one posterior for the run.

        Shots that started from different initial offsets ran on different
        hypothesis grids (``_grid_for_offset``), so their ``P0`` arrays are not
        elementwise comparable -- each is interpolated onto a common detuning axis
        in units of Omega first. Where a shot's own grid did not reach, it made no
        statement, so it contributes a flat factor rather than pulling the joint
        toward an edge.

        Shots are independent given the hypothesis, so the joint is the product of
        their likelihoods -- but the prior is shared and must be counted once, not
        once per shot. This is the accounting used by ``RabiPosterior.run``
        (kexp/analysis/rabi_posterior.py:756-762); a naive product over ``P0``
        would sharpen the result by re-multiplying the prior ``n_repeat - 1``
        extra times.

        Returns
        -------
        dict
            ``detuning`` (common axis, Omega units), ``posterior_joint``,
            ``posterior_shot`` (interpolated, per shot), ``map_detuning``,
            ``peaks_at_resonance``, ``n_repeat``.
        """
        P0_final = np.asarray(result.P0_rr[:, int(step_index), :], dtype=float)
        n_repeat, m = P0_final.shape
        omega_res = float(self._omega_resonance_rad_s)
        Omega = float(self.Omega)

        offset_r = self._resolve_fractional_initial_offset_r(n_repeat=n_repeat)
        shift_r = self._resolve_grid_shift_r(n_repeat)
        grids = np.asarray(
            [self._grid_for_offset(float(o), float(s))[0] for o, s in zip(offset_r, shift_r)],
            dtype=float)
        detuning_r = (grids - omega_res) / Omega

        n_common = int(n_grid) if n_grid else max(4 * m, 201)
        detuning = np.linspace(
            float(np.min(detuning_r)), float(np.max(detuning_r)), n_common)
        fill = 1.0 / float(n_common)

        posterior_shot = np.empty((n_repeat, n_common), dtype=float)
        for r in range(n_repeat):
            order = np.argsort(detuning_r[r])
            interp = np.interp(
                detuning, detuning_r[r][order], P0_final[r][order],
                left=np.nan, right=np.nan)
            interp = np.where(np.isfinite(interp), interp, fill)
            total = float(np.sum(interp))
            posterior_shot[r] = interp / total if total > 0.0 else fill

        tiny = np.finfo(float).tiny
        log_prior = np.full(n_common, np.log(fill))
        log_joint = np.sum(
            np.log(np.where(posterior_shot > 0.0, posterior_shot, tiny)), axis=0)
        log_joint = log_joint - (n_repeat - 1) * log_prior
        log_joint = log_joint - np.max(log_joint)
        posterior_joint = np.exp(log_joint)
        posterior_joint = posterior_joint / np.sum(posterior_joint)

        map_idx = int(np.argmax(posterior_joint))
        step = float(detuning[1] - detuning[0]) if n_common > 1 else np.inf

        return {
            "detuning": detuning,
            "posterior_joint": posterior_joint,
            "posterior_shot": posterior_shot,
            "map_detuning": float(detuning[map_idx]),
            "peaks_at_resonance": bool(abs(float(detuning[map_idx])) <= 0.5 * step),
            "n_repeat": int(n_repeat),
        }

    def run_default(self, *, return_full_state: bool = False) -> FeedbackReplayResult:
        """Convenience default: replay measured APD with measured omega control."""
        return self.replay_measured(return_full_state=return_full_state)

    def run_with_recomputed_omega_control(
        self,
        *,
        return_full_state: bool = False,
        include_photon_noise: Optional[bool] = None,
        update_raman_frequency: Optional[bool] = None,
    ) -> FeedbackReplayResult:
        """Replay APD while applying recomputed omega as control at each step."""
        return self.replay_measured(
            control_omega_source="recomputed",
            return_full_state=return_full_state,
            include_photon_noise=include_photon_noise,
            update_raman_frequency=update_raman_frequency,
        )

    def grouped_average(
        self,
        result: FeedbackReplayResult,
        *,
        use_stderr: bool = True,
    ) -> List[Dict[str, np.ndarray]]:
        """Easy-call grouped averaging by shared omega control sequence."""
        return self.average_by_omega_group(result, use_stderr=use_stderr)

    def compute_group_fit_metrics(
        self,
        groups: List[Dict[str, np.ndarray]],
        *,
        use_weighted_loss: bool = False,
        pulse_weight_power: float = 0.0,
        eps: float = 1.0e-12,
    ) -> Dict[str, object]:
        """Compute aggregate fit metrics between grouped APD and grouped resonant s_z.

        Parameters
        ----------
        groups
            Output of `grouped_average(...)` or `average_by_omega_group(...)`.
        use_weighted_loss
            If True, use weights 1/(apd_norm_err^2 + eps).
        pulse_weight_power
            Exponent applied to pulse index in the coherence-derived weight
            profile: ``weight_i = back_action_coherence ** (pulse_weight_power * i)``.
            Default 0 gives uniform weighting.
        eps
            Small positive number for weighted-loss stability.
        """
        group_rows: List[Dict[str, float]] = []

        weighted_sq_sum = 0.0
        weight_sum = 0.0
        total_points = 0

        for gidx, group in enumerate(groups):
            sim = np.asarray(group["s_z_mean"], dtype=float).ravel()
            apd = np.asarray(group["apd_norm_mean"], dtype=float).ravel()

            if sim.size == 0 or apd.size == 0 or sim.shape != apd.shape:
                group_rows.append(
                    {
                        "group_index": float(gidx),
                        "mse": np.nan,
                        "n_points": 0.0,
                    }
                )
                continue

            residual = sim - apd
            sq = residual * residual
            pulse_weight_profile = self._get_cached_pulse_weight_profile(
                residual.size,
                pulse_weight_power=pulse_weight_power,
            )

            if use_weighted_loss:
                sigma = np.asarray(group.get("apd_norm_err", np.zeros_like(residual)), dtype=float).ravel()
                if sigma.shape != residual.shape:
                    sigma = np.zeros_like(residual)
                w = 1.0 / (sigma * sigma + float(eps))
            else:
                w = np.ones_like(residual)

            w = w * pulse_weight_profile

            group_weight_sum = float(np.sum(w))
            group_sq_sum = float(np.sum(w * sq))
            group_mse = np.nan if group_weight_sum <= 0.0 else group_sq_sum / group_weight_sum

            weighted_sq_sum += group_sq_sum
            weight_sum += group_weight_sum
            total_points += int(residual.size)

            group_rows.append(
                {
                    "group_index": float(gidx),
                    "mse": float(group_mse),
                    "n_points": float(residual.size),
                }
            )

        overall_mse = np.nan if weight_sum <= 0.0 else weighted_sq_sum / weight_sum
        return {
            "overall_mse": float(overall_mse) if np.isfinite(overall_mse) else np.nan,
            "n_groups": int(len(groups)),
            "n_points": int(total_points),
            "use_weighted_loss": bool(use_weighted_loss),
            "back_action_coherence": float(np.clip(self.back_action_coherence, 0.0, 1.0)),
            "pulse_weight_power": float(pulse_weight_power),
            "group_metrics": group_rows,
        }

    def _compute_pulse_weight_profile(
        self,
        n_points: int,
        *,
        pulse_weight_power: float = 0.0,
    ) -> np.ndarray:
        """Return per-pulse fit weights implied by back-action coherence.

        The feedback model multiplies transverse coherence by
        ``back_action_coherence`` after each pulse. Reuse that same geometric
        decay in the fit objective so later, more-dephased points count less.
        """
        n_points = int(n_points)
        if n_points < 0:
            raise ValueError("n_points must be non-negative.")
        if n_points == 0:
            return np.zeros(0, dtype=float)

        coherence = float(np.clip(self.back_action_coherence, 0.0, 1.0))
        power = float(pulse_weight_power)
        if power < 0.0:
            raise ValueError("pulse_weight_power must be non-negative.")

        if coherence == 1.0 or power == 0.0:
            return np.ones(n_points, dtype=float)

        step_index = np.arange(n_points, dtype=float) * power
        return np.power(coherence, step_index, dtype=float)

    def _extract_apd_noise_fraction(self) -> float:
        """Extract APD measurement noise as a fraction of expected photon count.

        Returns ratio of std_n_photons_per_shot / N_photons_per_shot if available,
        else returns 0.0 (noiseless assumption).
        """
        try:
            N_photons = float(getattr(self.p, "N_photons_per_shot", 1.0))
            std_photons = float(getattr(self.p, "std_n_photons_per_shot", 0.0))
            if N_photons > 0.0:
                return std_photons / N_photons
        except (AttributeError, TypeError, ValueError):
            pass
        return 0.0

    @staticmethod
    def _resolve_aggregate_mode(aggregate_mode: str, *, group_shots: bool) -> str:
        mode = str(aggregate_mode).strip().lower()
        if mode == "auto":
            return "point_weighted" if group_shots else "mean_over_groups"
        if mode not in ("point_weighted", "mean_over_groups"):
            raise ValueError(
                f"Unsupported aggregate_mode={aggregate_mode!r}. "
                "Use 'auto', 'point_weighted' or 'mean_over_groups'."
            )
        return mode

    def compute_group_fit_metrics_with_noise(
        self,
        result: FeedbackReplayResult,
        *,
        group_shots: bool = True,
        precomputed_groups: Optional[List[Dict[str, np.ndarray]]] = None,
        include_apd_noise: Optional[bool] = None,
        apd_noise_override_fraction: Optional[float] = None,
        apd_noise_min_std: float = 0.03,
        aggregate_mode: str = "auto",
        tolerance_rad_s: Optional[float] = None,
        pulse_weight_power: float = 0.0,
        eps: float = 1.0e-12,
    ) -> Dict[str, object]:
        """Compute per-omega-group fit metrics (naturally per-shot for feedback runs).

        Groups repeats by omega sequence similarity. For validation experiments
        with deterministic omega (all repeats same), this yields 1 group and 1 MSE.
        For feedback experiments with varying omega per shot, this yields N groups
        (one per unique omega) and returns the average MSE across groups.

        Parameters
        ----------
        result
            Replay result from replay_measured(...) or similar.
        group_shots
            If True, group repeats by shared omega-control sequence before
            scoring. If False, score each repeat independently (per-shot fit).
        include_apd_noise
            Global APD-noise enable flag.
            If None (default), APD noise is enabled in principle and then filtered
            per group by shot count: groups with more than one run do not use APD
            noise weighting. Groups with exactly one run can use APD noise weighting.
            If False, APD noise weighting is disabled for all groups.
            If True, APD noise weighting is enabled for singleton groups only
            (groups with >1 run still do not use APD noise weighting).
        apd_noise_override_fraction
            Optional override for APD noise fraction (std_photons / N_photons).
            If provided, use this value instead of extracting from calibration.
            Only used when APD noise weighting is enabled.
        apd_noise_min_std
            Minimum APD uncertainty floor on normalized APD scale. This prevents
            near-zero APD points from receiving extremely large weights.
        aggregate_mode
            Group-loss aggregation mode:
            - 'auto': point-weighted for grouped fits, mean-over-groups for per-shot fits
            - 'point_weighted': aggregate by total weighted residual across points
            - 'mean_over_groups': arithmetic mean of per-group MSE values
        tolerance_rad_s
            Omega grouping tolerance. If None, uses self.omega_group_tolerance_rad_s.
            Tighter tolerance → more groups (for feedback: closer to 1 group per shot).
        pulse_weight_power
            Exponent applied to pulse index in the coherence-derived weight
            profile: ``weight_i = back_action_coherence ** (pulse_weight_power * i)``.
            Default 0 gives uniform weighting.
        eps
            Small positive number for numerical stability.

        Returns
        -------
        dict
            Keys: overall_mse, n_groups, n_points, apd_noise_fraction,
            apd_noise_applied_any, group_metrics.
        """
        groups = precomputed_groups
        if groups is None:
            groups = self.summarize_result_groups(
                result,
                group_shots=group_shots,
                use_stderr=True,
                tolerance_rad_s=tolerance_rad_s,
            )

        if float(apd_noise_min_std) < 0.0:
            raise ValueError("apd_noise_min_std must be non-negative.")
        aggregate_mode_resolved = self._resolve_aggregate_mode(
            aggregate_mode,
            group_shots=bool(group_shots),
        )

        # Auto: enable APD noise globally, but still filter per-group by member count.
        global_include_apd_noise = True if include_apd_noise is None else bool(include_apd_noise)

        # Determine APD noise fraction once, then apply per eligible group.
        if global_include_apd_noise:
            if apd_noise_override_fraction is not None:
                apd_noise_frac = float(apd_noise_override_fraction)
            else:
                apd_noise_frac = self._extract_apd_noise_fraction()
        else:
            apd_noise_frac = 0.0

        if apd_noise_frac < 0.0:
            raise ValueError("APD noise fraction must be non-negative.")

        group_rows: List[Dict[str, float]] = []
        group_mse_values: List[float] = []
        total_points = 0
        apd_noise_applied_any = False
        weighted_sq_sum = 0.0
        weight_sum = 0.0

        for gidx, group in enumerate(groups):
            sim = np.asarray(group["s_z_mean"], dtype=float).ravel()
            apd = np.asarray(group["apd_norm_mean"], dtype=float).ravel()
            n_members = int(np.asarray(group.get("members", []), dtype=int).size)
            use_group_apd_noise = bool(global_include_apd_noise and apd_noise_frac > 0.0 and n_members <= 1)

            if sim.size == 0 or apd.size == 0 or sim.shape != apd.shape:
                group_rows.append(
                    {
                        "group_index": float(gidx),
                        "mse": np.nan,
                        "n_points": 0.0,
                        "n_members": float(n_members),
                        "use_apd_noise": float(1 if use_group_apd_noise else 0),
                    }
                )
                continue

            residual = sim - apd
            sq = residual * residual
            pulse_weight_profile = self._get_cached_pulse_weight_profile(
                residual.size,
                pulse_weight_power=pulse_weight_power,
            )

            if use_group_apd_noise:
                # Weight by inverse measurement uncertainty with a floor to avoid
                # pathological overweighting at near-zero APD.
                measurement_std = np.hypot(np.abs(apd) * apd_noise_frac, float(apd_noise_min_std))
                w = 1.0 / (measurement_std * measurement_std + float(eps))
                apd_noise_applied_any = True
            else:
                w = np.ones_like(residual)

            w = w * pulse_weight_profile

            group_weight_sum = float(np.sum(w))
            group_sq_sum = float(np.sum(w * sq))
            group_mse = np.nan if group_weight_sum <= 0.0 else group_sq_sum / group_weight_sum
            weighted_sq_sum += group_sq_sum
            weight_sum += group_weight_sum

            total_points += int(residual.size)

            if np.isfinite(group_mse):
                group_mse_values.append(float(group_mse))

            group_rows.append({
                "group_index": float(gidx),
                "mse": float(group_mse) if np.isfinite(group_mse) else np.nan,
                "n_points": float(residual.size),
                "n_members": float(n_members),
                "use_apd_noise": float(1 if use_group_apd_noise else 0),
                "weight_sum": float(group_weight_sum),
            })

        if aggregate_mode_resolved == "point_weighted":
            overall_mse = np.nan if weight_sum <= 0.0 else float(weighted_sq_sum / weight_sum)
        else:
            overall_mse = np.nan if len(group_mse_values) == 0 else float(np.mean(group_mse_values))

        return {
            "overall_mse": float(overall_mse) if np.isfinite(overall_mse) else np.nan,
            "n_groups": int(len(groups)),
            "n_points": int(total_points),
            "apd_noise_fraction": float(apd_noise_frac),
            "apd_noise_min_std": float(apd_noise_min_std),
            "aggregate_mode": str(aggregate_mode_resolved),
            "aggregate_mode_requested": str(aggregate_mode),
            "back_action_coherence": float(np.clip(self.back_action_coherence, 0.0, 1.0)),
            "pulse_weight_power": float(pulse_weight_power),
            "group_shots": bool(group_shots),
            "apd_noise_applied_any": bool(apd_noise_applied_any),
            "group_metrics": group_rows,
        }

    def replay_validation_mode(
        self,
        *,
        control_omega_source: str = "measured",
        include_photon_noise: Optional[bool] = None,
        update_raman_frequency: Optional[bool] = None,
        update_rabi_frequency: bool = False,
        use_stderr: bool = True,
        tolerance_rad_s: Optional[float] = None,
        use_weighted_loss: bool = False,
        pulse_weight_power: float = 0.0,
        eps: float = 1.0e-12,
    ) -> Dict[str, object]:
        """Run fixed-omega validation-style replay and return grouped fit summary."""
        result = self.replay_measured(
            control_omega_source=control_omega_source,
            include_photon_noise=include_photon_noise,
            update_raman_frequency=update_raman_frequency,
            update_rabi_frequency=update_rabi_frequency,
            return_full_state=False,
        )

        if tolerance_rad_s is None:
            groups = self.grouped_average(result, use_stderr=use_stderr)
        else:
            groups = self.average_by_omega_group(result, use_stderr=use_stderr, tolerance_rad_s=tolerance_rad_s)

        fit_metrics = self.compute_group_fit_metrics(
            groups,
            use_weighted_loss=use_weighted_loss,
            pulse_weight_power=pulse_weight_power,
            eps=eps,
        )
        return {
            "result": result,
            "groups": groups,
            "fit": fit_metrics,
            "mode": "validation",
            "control_omega_source": str(control_omega_source),
        }

    def replay_feedback_mode(
        self,
        *,
        control_omega_source: str = "measured",
        include_photon_noise: Optional[bool] = None,
        update_raman_frequency: Optional[bool] = None,
        update_rabi_frequency: bool = False,
        return_full_state: bool = False,
        use_stderr: bool = True,
        tolerance_rad_s: Optional[float] = None,
    ) -> Dict[str, object]:
        """Run feedback-enabled replay and return posterior-ready summary payload."""
        result = self.replay_measured(
            control_omega_source=control_omega_source,
            include_photon_noise=include_photon_noise,
            update_raman_frequency=update_raman_frequency,
            update_rabi_frequency=update_rabi_frequency,
            return_full_state=return_full_state,
        )

        if tolerance_rad_s is None:
            groups = self.grouped_average(result, use_stderr=use_stderr)
        else:
            groups = self.average_by_omega_group(result, use_stderr=use_stderr, tolerance_rad_s=tolerance_rad_s)

        return {
            "result": result,
            "groups": groups,
            "mode": "feedback",
            "control_omega_source": str(control_omega_source),
            "zidx": int(result.zidx),
            "posterior_rrm": result.P0_rr,
        }

    def sweep_replay_parameter(
        self,
        parameter_name: str,
        values: Sequence[float],
        *,
        replay_kwargs: Optional[Dict[str, object]] = None,
        group_shots: bool = True,
        tolerance_rad_s: Optional[float] = None,
        include_apd_noise: Optional[bool] = None,
        apd_noise_override_fraction: Optional[float] = None,
        apd_noise_min_std: float = 0.03,
        aggregate_mode: str = "auto",
        feedback_measurement_midpoint_remap_enabled: Optional[bool] = None,
        n_jobs: int = 1,
        parallel_verbose: int = 0,
        eps: float = 1.0e-12,
        mse_smoothing_points: float = 0.0,
        pulse_weight_power: float = 0.0,
    ) -> Dict[str, object]:
        """Sweep one replay parameter and rank fits against APD data via per-omega-group metrics.

        For each parameter value, groups repeats by omega sequence similarity and computes
        per-group MSE, then returns the average MSE.

        **Automatic behavior:**
        - **Validation runs** (deterministic omega, all repeats same): 1 omega group → 1 MSE
        - **Feedback runs** (varying omega per shot): N omega groups (one per unique omega) → avg of N MSEs

        The grouping is automatic: use `tolerance_rad_s` to control tightness.
        - Small tolerance: tight grouping (feedback: closer to 1 group per shot)
        - Large tolerance: loose grouping (validation: all together)
        - None (default): uses `self.omega_group_tolerance_rad_s`

        Parameters
        ----------
        parameter_name
            Parameter to sweep (e.g., 'back_action_coherence'). Must be a
            keyword argument accepted by replay_measured(...).
        values
            Sequence of parameter values to evaluate.
        replay_kwargs
            Additional keyword arguments passed to replay_measured(...).
        group_shots
            If True, score grouped repeats. If False, score each repeat as an
            independent fit trace.
        tolerance_rad_s
            Omega grouping tolerance (rad/s). Controls how similar two omega sequences
            must be to be considered the same group. If None, uses class default.
            Tighter (smaller) → more groups. For feedback with unique omegas per shot,
            use small tolerance to get one group per shot.
        include_apd_noise
                        Global APD-noise flag for fit weighting.
                        If None (default), APD noise is enabled in principle and then filtered
                        by per-group shot count in fit evaluation.
                        If True, APD noise is enabled for singleton groups only.
                        If False, APD noise is disabled for all groups.
        apd_noise_override_fraction
            Optional override for APD noise fraction (std_photons / N_photons).
            If provided, use this value instead of extracting from calibration.
            Only used when APD noise weighting is enabled.
        apd_noise_min_std
            Minimum APD uncertainty floor on normalized APD scale for
            APD-noise weighting.
        aggregate_mode
            Group-loss aggregation mode passed to
            compute_group_fit_metrics_with_noise(...). 'auto' uses pooled
            point weighting for grouped fits and equal-shot averaging for
            per-shot fits.
        n_jobs
            Number of cores for parallel shot simulation within each replay.
            Default 1 (sequential). Use -1 for all cores.
        parallel_verbose
            Verbosity level for joblib parallel execution (0-10).
        eps
            Small positive number for numerical stability.
        mse_smoothing_points
            Gaussian smoothing width (sigma) in grid points for 1-D MSE
            traces. If > 0, best-index selection uses smoothed MSE.
        pulse_weight_power
            Exponent applied to pulse index in the coherence-derived fit weight
            profile. Default 0 gives uniform weighting.

        Returns
        -------
        dict
            Keys: parameter_name, values, losses (MSE per sweep point),
            records, best_index, best_value, best_result, best_groups, best_fit,
            replay_kwargs, fit_mode ('omega_group').
        """
        if replay_kwargs is None:
            replay_kwargs = {}

        value_list = [float(value) for value in values]
        if len(value_list) == 0:
            raise ValueError("values must contain at least one entry.")

        optimizer = _moved_class("FeedbackReplayOptimizer")(self, replay_defaults=replay_kwargs)
        optimizer.add_parameter(parameter_name, value_list)
        fit_payload = optimizer.fit(
            method="grid",
            group_shots=bool(group_shots),
            tolerance_rad_s=tolerance_rad_s,
            include_apd_noise=include_apd_noise,
            apd_noise_override_fraction=apd_noise_override_fraction,
            apd_noise_min_std=apd_noise_min_std,
            aggregate_mode=aggregate_mode,
            feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
            n_jobs=int(n_jobs),
            parallel_verbose=int(parallel_verbose),
            eps=eps,
            mse_smoothing_points=float(mse_smoothing_points),
            pulse_weight_power=float(pulse_weight_power),
        )

        records: List[Dict[str, object]] = []
        for record in fit_payload["records"]:
            value = float(record["params"][parameter_name])
            records.append(
                {
                    parameter_name: value,
                    "result": record["result"],
                    "groups": record["groups"],
                    "fit": record["fit"],
                }
            )

        losses = np.asarray([record["fit"]["overall_mse"] for record in records], dtype=float)
        smoothed_losses = np.asarray(fit_payload.get("smoothed_losses", losses), dtype=float)
        if not np.isfinite(losses).any():
            raise RuntimeError(f"All sweep losses are non-finite for parameter {parameter_name!r}.")

        best_idx = int(fit_payload["best_index"])
        best_record = records[best_idx]

        return {
            "parameter_name": str(parameter_name),
            "values": np.asarray(value_list, dtype=float),
            "losses": losses,
            "smoothed_losses": smoothed_losses,
            "records": records,
            "best_index": int(best_idx),
            "best_value": float(best_record[parameter_name]),
            "best_result": best_record["result"],
            "best_groups": best_record["groups"],
            "best_fit": best_record["fit"],
            "replay_kwargs": dict(replay_kwargs),
            "fit_mode": str(fit_payload.get("fit_mode", "omega_group")),
            "selection_metric": str(fit_payload.get("selection_metric", "raw_mse")),
            "mse_smoothing_points": float(fit_payload.get("mse_smoothing_points", 0.0)),
            "include_apd_noise": include_apd_noise,
            "apd_noise_min_std": float(apd_noise_min_std),
            "aggregate_mode": str(aggregate_mode),
            "tolerance_rad_s": tolerance_rad_s,
        }

    def plot_data_sz_vs_apd(
        self,
        *,
        grouped_average: bool = True,
        use_stderr: bool = False,
        feedback_measurement_midpoint_remap_enabled: Optional[bool] = None,
        trace_indices: Optional[Union[int, Sequence[int]]] = None,
        ax=None,
    ) -> Tuple[plt.Figure, plt.Axes]:
        """Plot saved in-run s_z against APD-derived spin values from atomdata."""
        apd_rr = self._to_repeat_step(
            self._restore_shot_step_axis(
                _require_atomdata_attr(self.ad.data, "apd", "ad.data")),
            "ad.data.apd",
        )
        sz_rr = self._to_repeat_step(
            self._restore_shot_step_axis(
                _require_atomdata_attr(self.ad.data, "s_z", "ad.data")),
            "ad.data.s_z",
        )
        t_rr = self._to_repeat_step(
            self._restore_shot_step_axis(
                _require_atomdata_attr(self.ad.data, "t", "ad.data")),
            "ad.data.t",
        )

        n_step = apd_rr.shape[1]
        sz_rr = self._trim_known_unused_trailing_column(sz_rr, "ad.data.s_z", n_step)
        t_rr = self._trim_known_unused_trailing_column(t_rr, "ad.data.t", n_step)

        if sz_rr.shape != apd_rr.shape:
            raise ValueError(
                f"saved s_z shape {sz_rr.shape} does not match APD shape {apd_rr.shape}."
            )
        if t_rr.shape != apd_rr.shape:
            raise ValueError(
                f"saved time shape {t_rr.shape} does not match APD shape {apd_rr.shape}."
            )

        apd_norm_rr = self._normalize_apd(
            apd_rr,
            feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
        )

        if ax is None:
            fig, ax = plt.subplots(figsize=(7, 4))
        else:
            fig = ax.figure


        if grouped_average:
            omega_rr = self._omega_rr_cached
            if omega_rr is not None and np.asarray(omega_rr).shape == apd_rr.shape:
                groups = self._group_repeats_by_omega(np.asarray(omega_rr, dtype=float))
            else:
                groups = [list(range(apd_rr.shape[0]))]

            selected_group_indices = self._resolve_trace_indices(
                len(groups),
                trace_indices,
                name="trace_indices",
            )

            trace_colors = _trace_color_list(len(selected_group_indices))

            for local_idx, gidx in enumerate(selected_group_indices):
                members = groups[int(gidx)]
                idx = np.asarray(members, dtype=int)
                n_members = int(idx.size)
                denom = np.sqrt(float(n_members)) if use_stderr and n_members > 1 else 1.0
                color = trace_colors[local_idx]

                t_mean = np.mean(t_rr[idx], axis=0)
                apd_mean = np.mean(apd_norm_rr[idx], axis=0)
                apd_std = (
                    np.std(apd_norm_rr[idx], axis=0, ddof=1)
                    if n_members > 1
                    else np.zeros(apd_norm_rr.shape[1], dtype=float)
                )
                sz_mean = np.mean(sz_rr[idx], axis=0)

                if n_members > 1:
                    ax.errorbar(
                        t_mean,
                        apd_mean,
                        yerr=apd_std / denom,
                        fmt="o",
                        markersize=4,
                        capsize=2,
                        elinewidth=1.0,
                        alpha=0.85,
                        color=color,
                        label=f"group {gidx} APD",
                    )
                else:
                    ax.scatter(
                        t_mean,
                        apd_mean,
                        s=18,
                        alpha=0.85,
                        color=color,
                        label=f"group {gidx} APD",
                    )

                ax.plot(
                    t_mean,
                    sz_mean,
                    "-",
                    lw=1.6,
                    alpha=0.95,
                    color=color,
                    label=f"group {gidx} saved s_z",
                )
        else:
            n_repeat = apd_rr.shape[0]
            selected_repeat_indices = self._resolve_trace_indices(
                n_repeat,
                trace_indices,
                name="trace_indices",
            )

            trace_colors = _trace_color_list(len(selected_repeat_indices))

            for local_idx, r in enumerate(selected_repeat_indices):
                t = t_rr[r]
                color = trace_colors[local_idx]
                ax.scatter(t, apd_norm_rr[r], s=12, alpha=0.55, color=color)
                ax.plot(t, sz_rr[r], "-", lw=1.3, alpha=0.8, color=color)

            ax.scatter([], [], s=18, label="APD-derived spin")
            ax.plot([], [], "-", label="saved in-run s_z")

        run_id = int(getattr(getattr(self.ad, "run_info", None), "run_id", -1))
        ax.set_title(f"run {run_id}: expt APD, $S_z$")
        ax.set_xlabel("time (s)")
        ax.set_ylabel("spin-like value")
        ax.set_ylim(-1.05, 1.05)
        ax.grid(alpha=0.25)
        return fig, ax

    def plot_sz_vs_apd(
        self,
        result: FeedbackReplayResult,
        *,
        grouped_average: bool = True,
        
        use_stderr: bool = False,
        feedback_measurement_midpoint_remap_enabled: Optional[bool] = None,
        trace_indices: Optional[Union[int, Sequence[int]]] = None,
        ax=None,
    ) -> Tuple[plt.Figure, plt.Axes]:
        """Plot simulation s_z against APD-derived spin values, grouped when appropriate."""
        if ax is None:
            fig, ax = plt.subplots(figsize=(7, 4))
        else:
            fig = ax.figure


        if grouped_average:
            groups = self.average_by_omega_group(
                result,
                use_stderr=use_stderr,
                feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
            )
            selected_group_indices = self._resolve_trace_indices(
                len(groups),
                trace_indices,
                name="trace_indices",
            )
            trace_colors = _trace_color_list(len(selected_group_indices))

            for local_idx, gidx in enumerate(selected_group_indices):
                group = groups[int(gidx)]
                t = group["t_s_z"]
                color = trace_colors[local_idx]
                apd_mean = np.asarray(group["apd_norm_mean"], dtype=float).ravel()
                apd_err = np.asarray(group["apd_norm_err"], dtype=float).ravel()
                n_members = int(np.asarray(group.get("members", []), dtype=int).size)

                if n_members > 1:
                    ax.errorbar(
                        t,
                        apd_mean,
                        yerr=apd_err,
                        fmt="o",
                        markersize=4,
                        capsize=2,
                        elinewidth=1.0,
                        alpha=0.85,
                        color=color,
                        label=f"group {gidx} APD",
                    )
                else:
                    ax.scatter(
                        t,
                        apd_mean,
                        s=18,
                        alpha=0.85,
                        color=color,
                        label=f"group {gidx} APD",
                    )
                ax.plot(
                    t,
                    group["s_z_mean"],
                    "-",
                    lw=1.6,
                    alpha=0.95,
                    color=color,
                    label=f"group {gidx} sim",
                )
        else:
            n_repeat = result.s_z_rr.shape[0]
            apd_norm_rr = self._normalize_apd(
                result.apd_rr,
                feedback_measurement_midpoint_remap_enabled=feedback_measurement_midpoint_remap_enabled,
            )
            selected_repeat_indices = self._resolve_trace_indices(
                n_repeat,
                trace_indices,
                name="trace_indices",
            )
            trace_colors = _trace_color_list(len(selected_repeat_indices))

            for local_idx, r in enumerate(selected_repeat_indices):
                t = result.t_s_z_rr[r]
                color = trace_colors[local_idx]
                ax.scatter(t, apd_norm_rr[r], s=12, alpha=0.55, color=color)
                ax.plot(t, result.s_z_rr[r], "-", lw=1.3, alpha=0.8, color=color)

            ax.scatter([], [], s=18, label="APD-derived spin")
            ax.plot([], [], "-", label="simulated s_z")

        run_id = int(result.metadata.get("run_id", -1))
        ax.set_title(f"run {run_id}: APD-derived spin vs simulated s_z")
        ax.set_xlabel("time (s)")
        ax.set_ylabel("spin-like value")
        ax.set_ylim(-1.05, 1.05)
        ax.grid(alpha=0.25)
        return fig, ax

    def plot_omega_feedback_comparison(
        self,
        result: FeedbackReplayResult,
        *,
        grouped_average: bool = True,
        control_lag_steps: int = 0,
        trace_indices: Optional[Union[int, Sequence[int]]] = None,
        group_indices: Optional[Sequence[int]] = None,
        trace_colors: Optional[Sequence[object]] = None,
        ax=None,
    ) -> Tuple[plt.Figure, plt.Axes]:
        """Compare control omega used in experiment vs recomputed omega on pulse index."""
        if ax is None:
            fig, ax = plt.subplots(figsize=(7, 4))
        else:
            fig = ax.figure

        if self.p.update_raman_frequency_bool:
            recomputed_lag_steps = 1
        else:
            recomputed_lag_steps = 0


        f0 = float(getattr(self.p, "frequency_raman_transition", 0.0))
        f_rabi = 1.0 / (2.0 * float(self.p.t_raman_pi_pulse))

        def _lag_xy(x: np.ndarray, y: np.ndarray, lag_steps: int) -> Tuple[np.ndarray, np.ndarray]:
            lag = int(lag_steps)
            if lag == 0:
                return x, y
            if abs(lag) >= len(x):
                return np.asarray([], dtype=float), np.asarray([], dtype=float)
            if lag > 0:
                return x[lag:], y[:-lag]
            return x[:lag], y[-lag:]

        if trace_indices is not None and group_indices is not None:
            raise ValueError("Pass only one of trace_indices or group_indices.")
        selected_indices = group_indices if trace_indices is None else trace_indices

        if grouped_average:
            groups = self.average_by_omega_group(result, use_stderr=True)
            selected_group_indices = self._resolve_trace_indices(
                len(groups),
                selected_indices,
                name="trace_indices",
            )

            if trace_colors is not None:
                color_overrides = list(trace_colors)
            else:
                color_overrides = []
            default_colors = _trace_color_list(len(selected_group_indices))

            for local_idx, gidx in enumerate(selected_group_indices):
                group = groups[int(gidx)]
                pulse_idx = np.arange(len(group["omega_control_mean"]), dtype=float)
                ctrl = (group["omega_control_mean"] / (2.0 * np.pi) - f0) / f_rabi
                rec = (group["omega_recomputed_mean"] / (2.0 * np.pi) - f0) / f_rabi
                if local_idx < len(color_overrides):
                    color = color_overrides[local_idx]
                else:
                    color = default_colors[local_idx]
                x_ctrl, ctrl_plot = _lag_xy(pulse_idx, np.asarray(ctrl, dtype=float), int(control_lag_steps))
                x_rec, rec_plot = _lag_xy(pulse_idx, np.asarray(rec, dtype=float), int(recomputed_lag_steps))
                ax.scatter(x_ctrl, ctrl_plot, s=18, alpha=0.85, color=color)
                ax.plot(x_rec, rec_plot, "-", lw=1.6, alpha=0.95, color=color)
        else:
            n_repeat = result.omega_control_rr.shape[0]
            selected_repeat_indices = self._resolve_trace_indices(
                n_repeat,
                selected_indices,
                name="trace_indices",
            )

            if trace_colors is not None:
                color_overrides = list(trace_colors)
            else:
                color_overrides = []
            default_colors = _trace_color_list(len(selected_repeat_indices))

            for local_idx, r in enumerate(selected_repeat_indices):
                pulse_idx = np.arange(result.omega_control_rr.shape[1], dtype=float)
                ctrl = (result.omega_control_rr[r] / (2.0 * np.pi) - f0) / f_rabi
                rec = (result.omega_recomputed_rr[r] / (2.0 * np.pi) - f0) / f_rabi
                if local_idx < len(color_overrides):
                    color = color_overrides[local_idx]
                else:
                    color = default_colors[local_idx]
                x_ctrl, ctrl_plot = _lag_xy(pulse_idx, np.asarray(ctrl, dtype=float), int(control_lag_steps))
                x_rec, rec_plot = _lag_xy(pulse_idx, np.asarray(rec, dtype=float), int(recomputed_lag_steps))
                ax.scatter(x_ctrl, ctrl_plot, s=12, alpha=0.55, color=color)
                ax.plot(x_rec, rec_plot, "-", lw=1.3, alpha=0.8, color=color)

        legend_handles = [
            plt.Line2D([], [], color="0.55", marker="o", linestyle="None", markersize=5, label="Experiment shot"),
            plt.Line2D([], [], color="0.20", linestyle="-", lw=1.8, label="Recomputed"),
        ]

        run_id = int(result.metadata.get("run_id", -1))
        ax.set_title(f"run {run_id}: omega control")
        ax.set_xlabel("pulse index")
        ax.set_ylabel("detuning / Omega")
        ymin, ymax = ax.get_ylim()
        # ax.set_ylim(min(float(ymin), -1.0), max(float(ymax), 1.0))
        ax.grid(alpha=0.25)
        ax.legend(handles=legend_handles, loc="best")
        return fig, ax

    def plot_probability_comparison(
        self,
        result: FeedbackReplayResult,
        *,
        repeat_idx: int = 0,
        log_scale: bool = True,
        normalize_after: int = 0,
        cmap: str = "viridis",
    ) -> Tuple[plt.Figure, np.ndarray]:
        """Side-by-side 2D maps: experiment probabilities vs recomputed posterior."""
        if repeat_idx < 0 or repeat_idx >= result.P0_rr.shape[0]:
            raise ValueError(f"repeat_idx {repeat_idx} out of range for N_repeat={result.P0_rr.shape[0]}.")

        def _has_probability_signal(prob_map: np.ndarray) -> bool:
            vals = np.asarray(prob_map, dtype=float)
            finite = vals[np.isfinite(vals)]
            return bool(finite.size > 0 and np.any(finite > 0.0))

        exp_probs = None
        exp_probs_label = "experiment probabilities reconstructed from measured APD"
        if hasattr(self.p, "probabilities"):
            probs = np.asarray(self.p.probabilities)
            if probs.ndim == 3:
                exp_probs = np.asarray(probs[repeat_idx], dtype=float).T
                exp_probs_label = "experiment ad.p.probabilities"
            elif probs.ndim == 2:
                exp_probs = np.asarray(probs, dtype=float).T
                exp_probs_label = "experiment ad.p.probabilities"

        # Some runs save all-zero probability maps; when that happens, rebuild
        # experiment probabilities from measured APD/omega and experiment params.
        if exp_probs is not None and not _has_probability_signal(exp_probs):
            exp_probs = None

        if exp_probs is None:
            try:
                expt_result = self.replay_measured(
                    control_omega_source="measured",
                    include_photon_noise=None,
                    update_raman_frequency=None,
                    update_rabi_frequency=False,
                    return_full_state=False,
                )
                if repeat_idx < expt_result.P0_rr.shape[0]:
                    exp_probs = np.asarray(expt_result.P0_rr[repeat_idx], dtype=float).T
                    exp_probs_label = "experiment probabilities recomputed from measured APD + measured omega"
            except Exception:
                exp_probs = None

        if exp_probs is None:
            exp_probs = np.asarray(result.P0_rr[repeat_idx], dtype=float).T

        sim_probs = np.asarray(result.P0_rr[repeat_idx], dtype=float).T

        n_omega_bins = sim_probs.shape[0]
        n_pulses = sim_probs.shape[1]

        omega_guess_hz = np.asarray(result.omega_guess_list, dtype=float) / (2.0 * np.pi)
        detuning_hz = omega_guess_hz - float(self.p.frequency_raman_transition)
        f_rabi = 1.0 / (2.0 * float(self.p.t_raman_pi_pulse))
        detuning_over_omega = detuning_hz / f_rabi

        if len(detuning_over_omega) != n_omega_bins:
            n = min(len(detuning_over_omega), n_omega_bins)
            detuning_over_omega = detuning_over_omega[:n]
            sim_probs = sim_probs[:n]
            n_omega_bins = n
            if exp_probs is not None:
                exp_probs = exp_probs[:n, :]

        if n_omega_bins == 1:
            y_edges = np.array([detuning_over_omega[0] - 0.5, detuning_over_omega[0] + 0.5], dtype=float)
        else:
            y_mid = 0.5 * (detuning_over_omega[1:] + detuning_over_omega[:-1])
            y_first = detuning_over_omega[0] - (y_mid[0] - detuning_over_omega[0])
            y_last = detuning_over_omega[-1] + (detuning_over_omega[-1] - y_mid[-1])
            y_edges = np.concatenate(([y_first], y_mid, [y_last]))

        x_edges = np.arange(n_pulses + 1)

        norm_region_sim = sim_probs[:, normalize_after:] if n_pulses > normalize_after else sim_probs
        all_for_norm = norm_region_sim if exp_probs is None else np.concatenate(
            [
                norm_region_sim.ravel(),
                np.asarray(exp_probs[:, normalize_after:] if n_pulses > normalize_after else exp_probs).ravel(),
            ]
        )

        if log_scale:
            positive = all_for_norm[all_for_norm > 0]
            vmin = float(np.min(positive)) if positive.size > 0 else 1.0e-12
            vmax = float(np.max(all_for_norm)) if all_for_norm.size > 0 else vmin * 10.0
            if vmax <= vmin:
                vmax = vmin * 10.0
            norm = mcolors.LogNorm(vmin=vmin, vmax=vmax)
            cb_label = "probability (log)"
        else:
            vmin = float(np.nanmin(all_for_norm)) if all_for_norm.size > 0 else 0.0
            vmax = float(np.nanmax(all_for_norm)) if all_for_norm.size > 0 else 1.0
            if vmax <= vmin:
                vmax = vmin + 1.0
            norm = mcolors.Normalize(vmin=vmin, vmax=vmax)
            cb_label = "probability"

        fig, axs = plt.subplots(1, 2, figsize=(12, 4), sharex=True, sharey=True, layout="constrained")

        if exp_probs is not None:
            axs[0].pcolormesh(x_edges, y_edges, exp_probs, shading="auto", cmap=cmap, norm=norm)
            axs[0].set_title(exp_probs_label)

        im1 = axs[1].pcolormesh(x_edges, y_edges, sim_probs, shading="auto", cmap=cmap, norm=norm)
        axs[1].set_title("recomputed replay posterior")

        for ax in axs:
            ax.axhline(0.0, color="red", linestyle="--", linewidth=1.0, alpha=0.7)
            if normalize_after > 0:
                ax.axvline(normalize_after, color="red", linestyle="--", linewidth=1.0, alpha=0.7)
            ax.set_xlabel("pulse index")

        axs[0].set_ylabel("detuning / Omega")

        run_id = int(result.metadata.get("run_id", -1))
        fig.suptitle(f"run {run_id}: probability comparison (repeat {repeat_idx})")
        cbar = fig.colorbar(im1, ax=axs, shrink=0.95)
        cbar.set_label(cb_label)

        return fig, axs


# Moved to the analysis repo 2026-12-01. Resolved on first use only, so importing
# this module (as experiments do) never needs the analysis repo.
_MOVED_TO_ANALYSIS = ("FeedbackReplayOptimizer", "FeedbackReplaySweep",
                      "FeedbackConvergenceOptimizer", "FeedbackPosteriorPeakOptimizer")


def _moved_class(name):
    import os
    import sys
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), *[os.pardir] * 3))   # the workspace root
    if root not in sys.path:
        sys.path.append(root)
    try:
        from analysis.feedback.base import replay_optimizer
    except ModuleNotFoundError as e:
        raise ImportError(f"{name} moved to analysis.feedback.base.replay_optimizer; the analysis repo "
                          f"was not found under {root}") from e
    return getattr(replay_optimizer, name)


def __getattr__(name):
    if name in _MOVED_TO_ANALYSIS:
        return _moved_class(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
