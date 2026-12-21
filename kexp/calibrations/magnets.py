from artiq.experiment import portable, TFloat
import numpy as np

# obtain calibration by running
# kexp/experiments/measurements/measure_currents_vs_setpoint_pid_and_supply.py
# analyze with
# k-jam/analysis/measurements/current_vs_setpoint_pid_and_supply.ipynb

slope_i_transducer_per_v_setpoint_supply_outer = 50.84570263249882
offset_i_transducer_per_v_setpoint_supply_outer = 0.6609996609503291

slope_i_transducer_per_v_setpoint_pid_outer  = 40.01587069690042
offset_i_transducer_per_v_setpoint_pid_outer  = -0.3520810805908351

# Inner coil supply: nominal 17 A per volt of supply setpoint, no offset --
# not a transducer calibration like the outer coil's above.  Moved here
# unchanged from the literal in kexp.base.devices (2026-09-25) so the device
# and the Device Control Composite tab read the same number.
slope_i_per_v_setpoint_supply_inner = 17.

# slope_overhead_per_i_transducer = 0.3569422
# offset_overhead_per_i_transducer = -0.04


#Older low field numbers (JK 14/9/26 thinks - to be confirmed)
# slope_overhead_per_i_transducer = 0.37548
# slope_overhead_per_i_transducer = 0.05
# offset_overhead_per_i_transducer = -1.25112

# 2025-11-11 fudged to make it work only near I=20A (LF), I=182A (LF)
slope_overhead_per_i_transducer = 0.4
offset_overhead_per_i_transducer = 0.

@portable
def compute_pid_overhead(i_pid) -> TFloat:
    """Computes current overhead such that shunt MOSFET gate voltage sits at
    a roughly fixed value (~6V).

    Numbers worked out by observing shunted current and real current over a
    range of set points, described in notes here:
    https://docs.google.com/document/d/11WCgrdBnUMHi8nWz7Vp8wVUJYQWNkQWty88WbOmQMoo/edit?tab=t.0#heading=h.b4wsdlxg4uov

    Args:
        i_pid (float): pid current (in A)

    Returns:
        float: the excess current (in A) that the keysight will run over the desired pid current
    """        
    # if i_pid > 50.:
    #     slope_overhead_per_i_transducer = slope_overhead_per_i_transducer * (  )
    keysight_overhead = i_pid * slope_overhead_per_i_transducer +  offset_overhead_per_i_transducer
    return keysight_overhead

####
# The data below data should be retaken! Very old calibration. Once retaken, the
# "transducer current" and "i_supply" thing should be eliminated, and instead
# just use the v_setpoint to transducer current calibration functions above to
# directly set the current to what we want

# obtain calibration by running
# kexp/experiments/measurements/measure_i_transducer_per_i_supply.py
# analyze with
# k-jam/analysis/measurements/i_transducer_per_i_supply.ipynb
slope_i_transducer_per_i_supply = 1.0168888389645203
offset_i_transducer_per_i_supply = 0.6426955097172109

@portable
def i_transducer_to_magnetic_field(i_transducer) -> TFloat:
    """For a given real current (measured by transducer), gives the magnetic
    field in Gauss produced by the outer coils.

    Args:
        i_supply (float): the current in A.

    Returns:
        TFloat: The magnetic field produced in Gauss (G).
    """    
    # k-jam\analysis\measurements\magnetometry_high_field.ipynb
    # run ID 10575
    i = np.asarray(i_transducer)
    i = (i - offset_i_transducer_per_i_supply ) / slope_i_transducer_per_i_supply
    slope_G_per_A, y_intercept_G = [2.84103112, 1.33805367]
    return slope_G_per_A * i + y_intercept_G

@portable
def magnetic_field_to_i_transducer(b) -> TFloat:
    """Finds the outer coil current which gives the specified magnetic field
    (G). Current is real current, as measured by the transducer.

    Args:
        b (float): the desired field in gauss.

    Returns:
        TFloat: The real current which gives the desired field.
    """    
    # k-jam\analysis\measurements\magnetometry_high_field.ipynb
    # run ID 10575
    b = np.asarray(b)
    slope_G_per_A, y_intercept_G = [2.84103112, 1.33805367]
    i = (b - y_intercept_G) / slope_G_per_A
    i = slope_i_transducer_per_i_supply * i + offset_i_transducer_per_i_supply
    return i

####
# Field vs outer-coil PID current SET POINT at high field, measured 2026-12-20 (user asked for a field vs PID current calibration).
# |1,-1> -> |2,-2> Raman line (pi pulse, absorption of |1,-1>) at 176, 178, 182, 186, 190, 193 A, runs 104828-104833; each line
# centre converted to a field with kamo's diagonalization (Potassium39.get_magnetic_field_from_ground_state_transition_frequency).
# Straight line: 2.8486 +/- 0.0036 G/A, intercept 1.92 +/- 0.66 G (errors scaled by sqrt(chi2/dof), chi2 37.2/4); residuals <= 0.10 G.
# Valid 176-193 A with the PID on, after a 20 ms ramp from 182 A and 30 ms settle. The line centres include unmeasured density and
# light shifts (kHz level, ~0.01 G). analysis: C:\lab\skynet_log\outputs\2026-12-19_22-30_tweezer_recover\scale\field_fit.py
slope_G_per_A_pid_hf = 2.8486 #104828-104833, 2026-12-20
y_intercept_G_pid_hf = 1.92 #104828-104833, 2026-12-20

@portable
def i_pid_to_magnetic_field(i_pid) -> TFloat:
    """Field (G) at the atoms for an outer-coil PID current set point (A), high field (176-193 A measured)."""
    return slope_G_per_A_pid_hf * i_pid + y_intercept_G_pid_hf

@portable
def magnetic_field_to_i_pid(b) -> TFloat:
    """Outer-coil PID current set point (A) for a field (G), high field (503-552 G measured)."""
    return (b - y_intercept_G_pid_hf) / slope_G_per_A_pid_hf
