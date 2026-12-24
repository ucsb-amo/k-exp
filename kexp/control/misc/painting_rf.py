"""Tweezer painting RF chain: recorded settings, a read-only check, and the painting-waveform upload.

Chain: painting DAC (``tweezer.paint_amp_dac``) -> Keysight 33512B rear Modulation In (AM, external, 100 % depth:
-5 V -> zero output, +5 V -> full) -> Keysight CH1 arbitrary trajectory ``ZTRAJ`` -> BNC 835 external FM input -> painting AO.

User 2026-12-20: "DO NOT change the settings. it is very important that the amplitude is not changed above that value."
So:
- ``check()`` only queries the instruments; nothing here ever writes to the BNC.
- ``upload()`` writes the Keysight waveform and its settings, but only the recorded values below, refuses any amplitude above
  ``KEYSIGHT_VPP_MAX``, and does nothing unless called with ``confirm=True`` (the command line needs ``upload --yes``).

Command line (from the workspace root, with the venv's python):

    python -m kexp.control.misc.painting_rf                 # read-only check of BNC and Keysight against the record
    python -m kexp.control.misc.painting_rf upload          # dry run: builds the waveform and prints what would be sent
    python -m kexp.control.misc.painting_rf upload --yes    # uploads the waveform and the recorded Keysight settings

Moved here 2026-12-20 from k-jam/mbl/keysight_tweezer_paint_33500b.py (same waveform, same settings; no gated burst).
Recorded values: BNC from the user's screenshots of BNC's Signal Source GUI 2.148; Keysight read over SCPI (both 2026-12-20).
The BNC answers remote queries only while its Signal Source GUI is closed (the GUI holds the instrument's remote links).
"""
import socket

import numpy as np

# ---- BNC 835-4, painting AO RF source (LAN 192.168.1.123): record only, never written from code ------------------
BNC_IP = "192.168.1.123"
BNC_FREQUENCY = 70.0e6              # Hz, CW
BNC_POWER_DBM = -1.03               # dBm. Never raise it (user 2026-12-20)
BNC_OUTPUT = True
BNC_FM_STATE = True
BNC_FM_SOURCE = "EXT"
BNC_FM_COUPLING = "AC"
BNC_FM_SENSITIVITY = 2.8875e6       # Hz per volt PEAK at the FM input (BNC manual). Input impedance not documented

# ---- Keysight 33512B, painting trajectory (LAN 192.168.1.122) ---------------------------------------------------
KEYSIGHT_IP = "192.168.1.122"
KEYSIGHT_VISA = f"TCPIP0::{KEYSIGHT_IP}::inst0::INSTR"
KEYSIGHT_CHANNEL = 1
KEYSIGHT_ARB_NAME = "ZTRAJ"         # <= 12 characters
KEYSIGHT_ARB_FREQUENCY = 70.0e3     # Hz, one full trajectory period (= sample rate / points). FREQ? may read another value
                                    # (the standard-function setting), which arbitrary playback ignores
KEYSIGHT_TARGET_SRATE = 150.0e6     # Sa/s; the point count is solved from this, the rate is then frequency x points
KEYSIGHT_ARB_POINTS = 2142
KEYSIGHT_ARB_SRATE = KEYSIGHT_ARB_FREQUENCY * KEYSIGHT_ARB_POINTS      # 149.94 MSa/s
KEYSIGHT_VPP = 1.0                  # V peak-to-peak at full painting, output load setting High Z
KEYSIGHT_VPP_MAX = 1.0              # hard cap: upload() refuses anything above this
KEYSIGHT_LOAD = "INF"
KEYSIGHT_OFFSET = 0.0
KEYSIGHT_FILTER = "NORM"
KEYSIGHT_AM_SOURCE = "EXT"
KEYSIGHT_AM_DEPTH = 100.0           # %

# Peak FM deviation at full painting, if the BNC FM input is high impedance (half if it is 50 ohm).
PAINT_DEVIATION_MAX = KEYSIGHT_VPP / 2 * BNC_FM_SENSITIVITY     # 1.444 MHz


def paint_fraction(v_paint_dac):
    """Fraction of the full painting amplitude for a painting DAC voltage (linear AM, 100 % depth)."""
    return min(max((v_paint_dac + 5.) / 10., 0.), 1.)


# ---- waveform ----------------------------------------------------------------------------------------------------
def build_waveform(frequency=KEYSIGHT_ARB_FREQUENCY, target_srate=KEYSIGHT_TARGET_SRATE):
    """One period of the painting trajectory as int16 DAC codes (-32767..32767), and the sample rate that makes the period
    exactly 1/frequency. Cubic trajectory, so the time-averaged density of positions is parabolic; built as a sweep up and its
    mirror image down (from siglent_waveform.ipynb via the old k-jam upload script)."""
    half = int(round(target_srate / frequency / 2))
    h0 = 3.6e-6 * 0.75
    wM = 2 * np.pi * 300.e3
    v0 = 4 / 3 * wM * h0 / np.pi
    T = 2 * np.pi / wM
    v1 = np.linspace(-h0, h0, 100)
    t1 = -(v1**3 / (3 * h0**2) - v1) / v0
    v = np.interp(np.linspace(-T / 4, T / 4, half), t1, v1)
    y = np.concatenate([v, np.flip(v)])
    y = y - 0.5 * (y.max() + y.min())
    y = y / np.abs(y).max()
    dac = np.clip(np.round(y * 32767), -32767, 32767).astype(np.int16)
    return dac, frequency * dac.size


# ---- read-only check ---------------------------------------------------------------------------------------------
def _ask_keysight(queries, timeout=4.):
    s = socket.create_connection((KEYSIGHT_IP, 5025), timeout=timeout)
    f = s.makefile('rwb')
    try:
        out = {}
        for q in queries:
            s.sendall((q + '\n').encode())
            out[q] = f.readline().decode().strip()
        return out
    finally:
        s.close()


def check():
    """Compare the live instruments with the recorded values. Queries only. Returns a list of differences."""
    diffs = []
    try:
        from waxx.control.misc.bnc835 import BNC835
        state = BNC835(BNC_IP).read_state()
        want = {'frequency': BNC_FREQUENCY, 'power_dbm': BNC_POWER_DBM, 'output': BNC_OUTPUT, 'fm_state': BNC_FM_STATE,
                'fm_sensitivity': BNC_FM_SENSITIVITY}
        for k, v in want.items():
            got = state.get(k)
            if (abs(got - v) > 1e-6 * max(abs(v), 1.)) if isinstance(v, float) else (got != v):
                diffs.append(f"BNC {k}: {got} (recorded {v})")
    except Exception as e:
        diffs.append(f"BNC not read ({e!r}); close BNC's Signal Source GUI and retry")
    c = KEYSIGHT_CHANNEL
    q = _ask_keysight([f'SOUR{c}:FUNC:ARB?', f'SOUR{c}:FUNC:ARB:SRAT?', f'SOUR{c}:FUNC:ARB:POIN?', f'SOUR{c}:VOLT?',
                       f'SOUR{c}:VOLT:OFFS?', f'SOUR{c}:AM:STAT?', f'SOUR{c}:AM:SOUR?', f'SOUR{c}:AM:DEPT?',
                       f'SOUR{c}:BURS:STAT?', f'OUTP{c}?', f'OUTP{c}:LOAD?'])
    def num(k):
        return float(q[k])
    if q[f'SOUR{c}:FUNC:ARB?'].strip('"') != KEYSIGHT_ARB_NAME:
        diffs.append(f"Keysight arb {q[f'SOUR{c}:FUNC:ARB?']} (recorded {KEYSIGHT_ARB_NAME})")
    for k, v in ((f'SOUR{c}:FUNC:ARB:SRAT?', KEYSIGHT_ARB_SRATE), (f'SOUR{c}:FUNC:ARB:POIN?', KEYSIGHT_ARB_POINTS),
                 (f'SOUR{c}:VOLT?', KEYSIGHT_VPP), (f'SOUR{c}:VOLT:OFFS?', KEYSIGHT_OFFSET), (f'SOUR{c}:AM:DEPT?', KEYSIGHT_AM_DEPTH)):
        if abs(num(k) - v) > 1e-6 * max(abs(v), 1.):
            diffs.append(f"Keysight {k} {num(k)} (recorded {v})")
    if num(f'SOUR{c}:VOLT?') > KEYSIGHT_VPP_MAX + 1e-9:
        diffs.append(f"Keysight amplitude {num(f'SOUR{c}:VOLT?')} Vpp ABOVE the {KEYSIGHT_VPP_MAX} Vpp cap")
    if q[f'SOUR{c}:AM:STAT?'] not in ('1', 'ON') or q[f'SOUR{c}:AM:SOUR?'] != KEYSIGHT_AM_SOURCE:
        diffs.append(f"Keysight AM {q[f'SOUR{c}:AM:STAT?']} {q[f'SOUR{c}:AM:SOUR?']} (recorded on, {KEYSIGHT_AM_SOURCE})")
    if q[f'SOUR{c}:BURS:STAT?'] in ('1', 'ON'):
        diffs.append("Keysight burst is ON (recorded off: continuous playback)")
    if q[f'OUTP{c}?'] not in ('1', 'ON'):
        diffs.append("Keysight CH1 output is off")
    if float(q[f'OUTP{c}:LOAD?']) < 1e6:
        diffs.append(f"Keysight output load {q[f'OUTP{c}:LOAD?']} (recorded High Z)")
    return diffs


# ---- upload ------------------------------------------------------------------------------------------------------
def upload(confirm=False, vpp=KEYSIGHT_VPP):
    """Upload the painting waveform and the recorded Keysight settings. Without confirm=True it only prints the plan.
    Refuses any amplitude above KEYSIGHT_VPP_MAX. Never touches the BNC."""
    if not (0. < vpp <= KEYSIGHT_VPP_MAX):
        raise ValueError(f"{vpp} Vpp refused: the painting amplitude must stay at or below {KEYSIGHT_VPP_MAX} Vpp (user rule)")
    dac, srate = build_waveform()
    c = KEYSIGHT_CHANNEL
    plan = [f"arb {KEYSIGHT_ARB_NAME}: {dac.size} points at {srate/1e6:.3f} MSa/s = {srate/dac.size/1e3:.3f} kHz",
            f"filter {KEYSIGHT_FILTER}, output load {KEYSIGHT_LOAD}, {vpp} Vpp, offset {KEYSIGHT_OFFSET} V",
            f"AM {KEYSIGHT_AM_SOURCE} at {KEYSIGHT_AM_DEPTH:g} %, burst untouched (expected off), CH{c} output on"]
    print("painting waveform upload, Keysight " + KEYSIGHT_IP + ":\n  " + "\n  ".join(plan))
    if not confirm:
        print("dry run: nothing sent (upload --yes to send)")
        return plan
    import pyvisa
    inst = pyvisa.ResourceManager().open_resource(KEYSIGHT_VISA)
    inst.timeout = 30000
    try:
        print(inst.query("*IDN?").strip())
        inst.write("*CLS")
        srate_max = float(inst.query(f"SOUR{c}:FUNC:ARB:SRAT? MAX"))
        if srate > srate_max:
            raise ValueError(f"{srate/1e6:.3f} MSa/s exceeds this model's {srate_max/1e6:.1f} MSa/s")
        inst.write(f"SOUR{c}:DATA:VOL:CLE")
        inst.write("FORM:BORD SWAP")
        inst.write_binary_values(f"SOUR{c}:DATA:ARB:DAC {KEYSIGHT_ARB_NAME},", dac, datatype="h", is_big_endian=False)
        inst.query("*OPC?")
        inst.write(f"SOUR{c}:FUNC:ARB {KEYSIGHT_ARB_NAME}")
        inst.write(f"SOUR{c}:FUNC ARB")
        inst.write(f"SOUR{c}:FUNC:ARB:SRAT {srate}")
        inst.write(f"SOUR{c}:FUNC:ARB:FILT {KEYSIGHT_FILTER}")
        inst.write(f"OUTP{c}:LOAD {KEYSIGHT_LOAD}")
        inst.write(f"SOUR{c}:VOLT {vpp}")
        inst.write(f"SOUR{c}:VOLT:OFFS {KEYSIGHT_OFFSET}")
        inst.write(f"SOUR{c}:AM:SOUR {KEYSIGHT_AM_SOURCE}")
        inst.write(f"SOUR{c}:AM:DEPT {KEYSIGHT_AM_DEPTH}")
        inst.write(f"SOUR{c}:AM:DSSC OFF")
        inst.write(f"SOUR{c}:AM:STAT ON")
        inst.write(f"OUTP{c} ON")
        volt = float(inst.query(f"SOUR{c}:VOLT?"))
        if volt > KEYSIGHT_VPP_MAX + 1e-9:
            inst.write(f"SOUR{c}:VOLT {KEYSIGHT_VPP_MAX}")
            raise RuntimeError(f"read back {volt} Vpp above the cap; set back to {KEYSIGHT_VPP_MAX} Vpp")
        errs = []
        while True:
            e = inst.query("SYST:ERR?").strip()
            if e.startswith("+0"):
                break
            errs.append(e)
        print("uploaded; instrument errors: " + ("; ".join(errs) if errs else "none"))
    finally:
        inst.close()
    d = check()
    print("check: " + ("matches the record (Keysight)" if not [x for x in d if x.startswith("Keysight")] else "; ".join(d)))
    return plan


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "upload":
        upload(confirm="--yes" in sys.argv[2:])
    else:
        d = check()
        print("painting RF chain matches the record" if not d else "\n".join(d))
