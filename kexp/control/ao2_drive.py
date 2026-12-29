"""AO2's RF drive that corrects itself from shot to shot (mixed into kexp.control.awg_tweezer.tweezer).

AO2 (the low-power servo's AO) gets less RF than at rest while PID2 holds the power down. So it cools while the machine
runs, light is lost and the trap weakens over minutes. Here every shot adds up the RF that PID2 took away, and the next
shots give it back while the tweezer is off, by an amplitude above AO2_REF.

    on:   Base.pre_scan, after the warm-up shots     (ao2_drive_start)
    shot: Base.cleanup_scan_kernel                   (ao2_drive_shot_done; the first shot runs at AO2_REF)
    off:  Base.post_scan, cleanup_abort_kernel, and after every failed shot: back to AO2_REF

The drive is AO2_REF from tweezer.on() to the end of the shot, so the light in the load does not change, and it is never
above AO2_CAP. Switch: p.ao2_self_correct (0: AO2 stays at AO2_REF). Record: data.ao2_drive.

Tested with the standard BEC sequence, 105635-105642 (2026-12-28): from minute 8 on 7.6 +/- 2.0 % more atoms and a
5.7 +/- 1.4 % higher trap frequency than at .45. That AO2's temperature is the reason is inferred, not measured.

A normal BEC shot needs about .48. Drives above .50 come only with longer holds under PID2 (105651, .45 s more light under
PID2 in every shot, 2026-12-28): trap frequency 7.8 +/- 1.5 % higher with a cap of .625 than with .50, about half of the
fall left. AO2 got .65 +/- .09 of the extra RF that the square of the drive gives (inferred from the trap). So above
AO2_SQUARE only RF_ABOVE of the square's further increase is counted.
"""
from artiq.experiment import kernel, portable, TFloat
from artiq.language.core import now_mu
import numpy as np

from kexp.calibrations.tweezer import tweezer_vpd1_to_vpd2

AO2_REF = .45           # DDS amplitude the correction is calibrated for (p.amp_tweezer_pid2)
AO2_CAP = .625          # never above this (user, 2026-12-28; .50 before)
AO2_SQUARE = .50        # up to here the RF is counted as the square of the drive
RF_ABOVE = .5           # above it, this share of the square's increase (105651: .5 +/- .13; light in 105649: .45 to .55; both inferred)
T_FADE = 60.            # s, the balance of missing RF fades with this time
RAMP_START = .237       # RF share, mean over an exponential ramp (tau = t / 3): this much of the start, the rest of the end
P_LIGHT = [.623816, .192156, -.0723961, .55169, -.712751, .416588]      # RF share / light share, by powers of the light share (105546)
N_LOW = 8               # ramps and holds under PID2 counted one by one in a shot
N_BOOK = 6              # length of data.ao2_drive


class AO2Drive:
    """needs ao2_dds, pid1_dac, pid2_dac, pid2_enable_ttl, params and core"""

    def _init_ao2_drive(self):
        self.ao2_counting = False       # only inside a scan; False: nothing here does anything
        self.ao2_dark = AO2_REF         # drive while the tweezer is off
        self.ao2_balance = 0.           # s of full RF still missing
        self.ao2_t_dark = .6            # s, tweezer off in the last shot
        self.ao2_t_last_mu = np.int64(0)    # end of the last count
        self.ao2_t_on_mu = np.int64(0)      # the shot's first tweezer.on() (0: none yet)
        self.ao2_lit = False            # between tweezer.on() and tweezer.off()
        self.ao2_low = False            # PID2 has the light
        self.ao2_t_mark_mu = np.int64(0)
        self.ao2_v_mark = 0.
        self.ao2_v_full = 1.
        self.ao2_n_low = 0
        self.ao2_low_t = [0.] * N_LOW   # s, every ramp and hold under PID2
        self.ao2_low_v0 = [0.] * N_LOW  # V, set point at its start
        self.ao2_low_v1 = [0.] * N_LOW  # and at its end
        self.ao2_p_light = P_LIGHT
        self.ao2_book = [-1.] * N_BOOK

    # ---- called by the tweezer's own methods. No output while the drive is at AO2_REF
    @kernel
    def _ao2_on(self):
        """tweezer.on(): the load gets AO2_REF"""
        self.ao2_lit = True
        if self.ao2_counting:
            self._ao2_low_end()
            if self.ao2_t_on_mu == 0:
                self.ao2_t_on_mu = now_mu()
            if abs(self.ao2_dds.amplitude - self.ao2_dark) < 1.e-3:     # else the experiment has set its own
                self._ao2_write(AO2_REF)

    @kernel
    def _ao2_off(self):
        """tweezer.off(), and wherever PID2 is switched off"""
        if self.ao2_counting:
            self._ao2_low_end()

    @kernel
    def _ao2_ramp_begin(self, v_start, low_power):
        if self.ao2_counting:
            if low_power:
                if self.ao2_low:
                    self._ao2_low_add(self.pid2_dac.v, self.pid2_dac.v)
                else:
                    self.ao2_low = True
                    self.ao2_t_mark_mu = now_mu()
                    self.ao2_v_full = tweezer_vpd1_to_vpd2(self.pid1_dac.v)     # PD2 without PID2
                self.ao2_v_mark = v_start
            else:
                self._ao2_low_end()     # back to PID1

    @kernel
    def _ao2_ramp_end(self, v_end, low_power):
        if self.ao2_counting and low_power and self.ao2_low:
            self._ao2_low_add(self.ao2_v_mark, v_end)

    @kernel
    def _ao2_low_end(self):
        """PID2 lets go"""
        if self.ao2_low:
            self._ao2_low_add(self.pid2_dac.v, self.pid2_dac.v)
            self.ao2_low = False

    @kernel
    def _ao2_low_add(self, v0, v1):
        """the time since the last mark, as one more piece"""
        t = now_mu()
        k = self.ao2_n_low
        if k >= N_LOW:
            k = N_LOW - 1               # more pieces than places: the last one grows
            self.ao2_low_t[k] += self.core.mu_to_seconds(t - self.ao2_t_mark_mu)
        else:
            self.ao2_low_t[k] = self.core.mu_to_seconds(t - self.ao2_t_mark_mu)
            self.ao2_low_v0[k] = v0
            self.ao2_n_low = k + 1
        self.ao2_low_v1[k] = v1
        self.ao2_t_mark_mu = t

    # ---- the drive
    @portable
    def _ao2_rf_share(self, v) -> TFloat:
        """AO2's RF while PID2 holds PD2 at v, over the RF at AO2_REF"""
        x = 1.
        if self.ao2_v_full > .1:
            x = v / self.ao2_v_full
        if x > 1.:
            x = 1.
        if not x >= 0.:
            x = 0.
        s = 0.
        for k in range(5, -1, -1):
            s = s * x + self.ao2_p_light[k]
        return s * x

    @portable
    def _ao2_rf_more(self, a) -> TFloat:
        """the RF power at amplitude a over that at AO2_REF, minus 1. The inverse of _ao2_drive_for"""
        if a > AO2_SQUARE:
            a = (AO2_SQUARE**2 + RF_ABOVE * (a**2 - AO2_SQUARE**2))**.5
        return (a / AO2_REF)**2 - 1.

    @portable
    def _ao2_drive_for(self, more) -> TFloat:
        """the amplitude with this much more RF power than AO2_REF (share), from AO2_REF to AO2_CAP"""
        a = AO2_REF
        if more > 0.:
            a = AO2_REF * (1. + more)**.5
        if a > AO2_SQUARE:
            a = (AO2_SQUARE**2 + (a**2 - AO2_SQUARE**2) / RF_ABOVE)**.5
        if a > AO2_CAP:
            a = AO2_CAP
        if not a >= AO2_REF:
            a = AO2_REF
        return a

    @kernel
    def _ao2_write(self, a):
        if abs(self.ao2_dds.amplitude - a) > 1.e-4:     # the DDS keeps the amplitude in steps of 6e-5
            self.ao2_dds.set_dds(amplitude=a)

    @kernel
    def _ao2_set_dark(self, a):
        self.ao2_dark = a
        self.ao2_dds._amplitude_default = a     # reset_devices writes every channel's default at the start of a shot
        self._ao2_write(a)

    @kernel
    def _ao2_clear(self):
        """an empty balance and a new start of the count"""
        self.ao2_balance = 0.
        self.ao2_low = False
        self.ao2_n_low = 0
        self.ao2_t_on_mu = np.int64(0)
        self.ao2_t_last_mu = now_mu()
        for j in range(N_BOOK):
            self.ao2_book[j] = -1.

    # ---- called by Base. They need slack
    @kernel
    def ao2_drive_start(self):
        """before the first shot. Stays off if AO2's default amplitude is not AO2_REF"""
        self._ao2_clear()
        self.ao2_dark = AO2_REF
        self.ao2_counting = abs(self.ao2_dds._amplitude_default - AO2_REF) < 1.e-3

    @kernel
    def ao2_drive_reset(self):
        """after a failed shot: AO2_REF, and the count starts again"""
        self._ao2_clear()
        if self.ao2_counting:
            self._ao2_set_dark(AO2_REF)

    @kernel
    def ao2_drive_stop(self):
        """end of the scan, on every way out"""
        counting = self.ao2_counting
        self.ao2_counting = False       # first, so that it holds even if the write fails
        self._ao2_clear()
        if counting:
            self._ao2_set_dark(AO2_REF)

    @kernel
    def ao2_drive_shot_done(self):
        """after a shot that returned normally: the RF that was missing, the balance, the drive until the next tweezer.on()"""
        if self.ao2_counting:
            now = self.ao2_dds.amplitude
            own_default = abs(self.ao2_dds._amplitude_default - self.ao2_dark) > 1.e-3
            if own_default or (abs(now - AO2_REF) > 1.e-3 and abs(now - self.ao2_dark) > 1.e-3):
                # the experiment sets AO2 itself: leave it alone for the rest of the run
                if not own_default:
                    self.ao2_dds._amplitude_default = AO2_REF
                self._ao2_clear()
                self.ao2_counting = False
            else:
                self._ao2_count()

    @kernel
    def ao2_drive_save(self, container):
        """this shot's record"""
        for j in range(N_BOOK):
            container.put_data(self.ao2_book[j], j)

    @kernel
    def _ao2_count(self):
        held = self.ao2_lit or self.pid2_enable_ttl.state != 0      # the tweezer is still on, or PID2 still has AO2
        self._ao2_low_end()
        t = now_mu()
        total = self.core.mu_to_seconds(t - self.ao2_t_last_mu)
        low = 0.
        miss = 0.
        for k in range(self.ao2_n_low):
            p = self._ao2_rf_share(self.ao2_low_v1[k])
            p += RAMP_START * (self._ao2_rf_share(self.ao2_low_v0[k]) - p)
            low += self.ao2_low_t[k]
            miss += self.ao2_low_t[k] * (1. - p)
        lit = 0.
        if self.ao2_t_on_mu > 0:
            lit = self.core.mu_to_seconds(t - self.ao2_t_on_mu) - low
        dark = total - lit - low
        paid = self._ao2_rf_more(self.ao2_dark) * dark
        was = self.ao2_dark
        balance = 0.
        a = AO2_REF
        if self.params.ao2_self_correct == 1 and not held:
            balance = self.ao2_balance * np.exp(-total / T_FADE) + miss - paid
            if self.ao2_t_on_mu > 0:        # a shot with the tweezer
                self.ao2_t_dark = max(dark, .2)
            a = self._ao2_drive_for(balance / self.ao2_t_dark)
        self._ao2_clear()
        self.ao2_t_last_mu = t
        self.ao2_balance = balance
        self.core.break_realtime()      # the calculation took slack
        self._ao2_set_dark(a)
        self.ao2_book[0] = was
        self.ao2_book[1] = low
        self.ao2_book[2] = miss
        self.ao2_book[3] = paid
        self.ao2_book[4] = balance
        self.ao2_book[5] = a
