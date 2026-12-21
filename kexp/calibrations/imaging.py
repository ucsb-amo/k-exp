import numpy as np
from artiq.experiment import portable, TFloat

# values from k-jam\analysis\measurements\imaging_frequency_vs_iouter.ipynb

# currents set using transducer (not supply set point)

I_LF_HF_THRESHOLD = 45.

######

# Ramsey phase-jump light-shift calibration.
# Source notebook: k-jam/analysis/artisinal/lightshift_via_ramsey_phase_jump_vs_img_amp.ipynb
# Model: frequency_lightshift(amp_imaging) = m * amp_imaging + b
@portable
def imaging_lightshift(amp_imaging) -> TFloat:
   # source run id: 64264
   # lightshift_slope_Hz_per_amp = 60236.37824283179
   # lightshift_intercept_Hz = -3369.647852307185
   # source run id: 64467
   lightshift_slope_Hz_per_amp = 54079.54114287742
   lightshift_intercept_Hz = -2294.634001231111
   return lightshift_slope_Hz_per_amp * amp_imaging + lightshift_intercept_Hz

######

# source notebook; k-jam\analysis\measurements\integrated_apd_calibration_vs_state.ipynb
def integrator_calibration(amp_imaging, t_imaging):

   # notes: https://docs.google.com/document/d/11tzbmMhPQ-lycEPc1OWHo9MnWyrR9bsQly9bz8DF_WQ/edit?tab=t.cvj0bnjp2og4#heading=h.9wxppk5x5p7x

   # source atomdata run_ids: ad_time=64477, ad_amp=64478
   # Voltage model (state-index keyed)
   _VOLTAGE_MODEL_BY_STATE = {
      0: {'b': -0.217435329861, 'k_t': -2873.67724868, 'k_a': 0.0175223214286},
      1: {'b': -0.283308060516, 'k_t': 9161.04497354, 'k_a': 0.147723214286},
   }
   # Photon-rate model (state-index keyed)
   _PHOTON_RATE_MODEL_BY_STATE = {
      0: {'b': -7.083754699, 'k_t': 1784743.18252, 'k_a': 50.16702638},
      1: {'b': -61.1782628347, 'k_t': 10805536.7256, 'k_a': 443.85915639},
   }
   # Photon-number STD model (state-index keyed)
   _PHOTON_NUMBER_STD_MODEL_BY_STATE = {
      0: {'b': -17.6948995401, 'k_t': 10720699.4008, 'k_a': 27.9319571481},
      1: {'b': -3.60664397109, 'k_t': 14649434.1488, 'k_a': 5.2848037042},
   }

   def integrated_imaging_voltage(amp_imaging, t_imaging, state):
      st = int(state)
      p = _VOLTAGE_MODEL_BY_STATE[st]
      return p["b"] + p["k_t"] * t_imaging + p["k_a"] * amp_imaging


   def integrated_imaging_photon_rate_us(amp_imaging, t_imaging, state):
      st = int(state)
      p = _PHOTON_RATE_MODEL_BY_STATE[st]
      return p["b"] + p["k_t"] * t_imaging + p["k_a"] * amp_imaging


   def integrated_imaging_photon_number(amp_imaging, t_imaging, state):
      return integrated_imaging_photon_rate_us(amp_imaging, t_imaging, state) * (t_imaging * 1e6)


   def integrated_imaging_photon_number_std(amp_imaging, t_imaging, state):
      st = int(state)
      p = _PHOTON_NUMBER_STD_MODEL_BY_STATE[st]
      return p["b"] + p["k_t"] * t_imaging + p["k_a"] * amp_imaging

   # Requested convention: up = state 1, down = state 0
   v_all_up = integrated_imaging_voltage(amp_imaging, t_imaging, 1)
   v_all_down = integrated_imaging_voltage(amp_imaging, t_imaging, 0)

   photons_up = integrated_imaging_photon_number(amp_imaging, t_imaging, 1)
   photons_down = integrated_imaging_photon_number(amp_imaging, t_imaging, 0)
   delta_photons = photons_up - photons_down

   std_photons_up = integrated_imaging_photon_number_std(amp_imaging, t_imaging, 1)
   std_photons_down = integrated_imaging_photon_number_std(amp_imaging, t_imaging, 0)

   return delta_photons, v_all_up, v_all_down, std_photons_up, std_photons_down

######

# with PID, valid for 174-182 A from run 74714
# slope_imaging_frequency_per_i_transducer_hf_pid = -4.093511e6
# yintercept_imaging_frequency_per_i_transducer_hf_pid = 1.79155e8 - 7.2e6
# with PID, valid for 176-193 A: #104826, 2026-12-20 (user asked for this update). |1,-1> F=1 HF BEC, PID set point ramped from 182 A,
# 30 ms settle, 3 ms TOF, Andor absorption; Lorentzian centres at 176-193 A (FWHM 6-8.5 MHz), line fit slope -4.1708 +- 0.0246 MHz/A,
# intercept 191.35 +- 4.48 MHz (errors scaled by sqrt(chi2/dof), chi2 24.6/5). At 182 A: -567.75 MHz (library frequency_detuned_hf_f1m1 -568).
slope_imaging_frequency_per_i_transducer_hf_pid = -4.1708e6 #104826, 2026-12-20
yintercept_imaging_frequency_per_i_transducer_hf_pid = 1.9135e8 #104826, 2026-12-20

# no pid, taken over 184 - 220 (rough evap currents)
slope_imaging_frequency_per_i_transducer_hf = -4.173950e+06
yintercept_imaging_frequency_per_i_transducer_hf = 1.887097e+08

@portable
def high_field_imaging_detuning(i_transducer) -> TFloat:
    detuning = slope_imaging_frequency_per_i_transducer_hf * i_transducer \
      + yintercept_imaging_frequency_per_i_transducer_hf
    return detuning

# run 23527
a2_imaging_frequency_per_i_transducer_lf = 53030.29454330852
a1_imaging_frequency_per_i_transducer_lf = -10615151.158501664
a0_imaging_frequency_per_i_transducer_lf = 468981814.71528655

@portable
def low_field_imaging_detuning(i_transducer) -> TFloat:
   a0 = a0_imaging_frequency_per_i_transducer_lf
   a1 = a1_imaging_frequency_per_i_transducer_lf
   a2 = a2_imaging_frequency_per_i_transducer_lf
   i = i_transducer
   detuning = a2 * i**2 + a1 * i + a0
   return detuning


# run 23397
# all shims set to zero during feshbach field
slope_imaging_frequency_per_i_transducer_lf_pid = -8888888.888888888
yintercept_imaging_frequency_per_i_transducer_lf_pid = 458222222.2222222

@portable
def low_field_pid_imaging_detuning(i_pid) -> TFloat:
  detuning = slope_imaging_frequency_per_i_transducer_lf_pid * i_pid \
      + yintercept_imaging_frequency_per_i_transducer_lf_pid
  return detuning

@portable
def high_field_pid_imaging_detuning(i_pid) -> TFloat:
  detuning = slope_imaging_frequency_per_i_transducer_hf_pid * i_pid \
      + yintercept_imaging_frequency_per_i_transducer_hf_pid
  return detuning

# 2026-01-19 imaging power measurement.
# https://docs.google.com/document/d/11tzbmMhPQ-lycEPc1OWHo9MnWyrR9bsQly9bz8DF_WQ/edit?tab=t.2mlzqbhu1zh6#heading=h.xza8o2nc0hj
slope_imaging_x_power_per_vpd = 5.55e-06 # W/V
yintercept_imaging_x_power_vs_vpd = -2.12e-07 # W
@portable
def imaging_x_pid_vpd_to_power(v_pid) -> TFloat:
   return slope_imaging_x_power_per_vpd * v_pid + yintercept_imaging_x_power_vs_vpd

@portable
def imaging_x_pid_power_to_vpd(power) -> TFloat:
   return (power - yintercept_imaging_x_power_vs_vpd)/slope_imaging_x_power_per_vpd

# @portable 
# def apd_abs_image_vpd