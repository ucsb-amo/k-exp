"""Overlay the 1064 and 980 tweezer clouds on the light-sheet cloud.

Reads a lightsheet_tweezer_overlay.py run (z Basler) and shows, for each
trap_mode (0 light sheet, 1 1064 tweezer, 2 980), the repeat-averaged OD, then
one overlay: the light sheet in gray, the 1064 and 980 clouds as contours.

    python overlay_traps.py <run_id>          (0 = the latest run)

The data file is only read. OD is waxa's full-frame OD (clipped at 0, never
unclipped). Peak positions come from the averaged OD smoothed by a Gaussian of
SMOOTH_PX pixels; nothing is fitted.
"""
import sys

import numpy as np
import matplotlib.pyplot as plt
from scipy.ndimage import gaussian_filter

from waxa import atomdata

SMOOTH_PX = 3.          # smoothing for the peak positions and contours, pixels
CONTOUR_LEVEL = 0.5     # contour at this fraction of each tweezer cloud's smoothed peak
HALF_WIDTH_PX = 150     # half width of the zoomed overlay around the two tweezer peaks

MODES = {0: 'light sheet', 1: '1064 tweezer', 2: '980'}


def mode_averages(ad):
    """{trap_mode: (repeat-averaged full-frame OD, number of shots)}."""
    modes = np.asarray(ad.xvars[0])
    out = {}
    for m in MODES:
        sel = modes == m
        out[m] = (ad.od_raw[sel].mean(axis=0), int(sel.sum()))
    return out


def peak(od):
    """(row, col) of the smoothed OD's maximum, and that smoothed image."""
    sm = gaussian_filter(od, SMOOTH_PX)
    r, c = np.unravel_index(np.argmax(sm), sm.shape)
    return (int(r), int(c)), sm


def main(run_id):
    ad = atomdata(run_id, roi_id='auto', lite=False)
    rid = ad.run_info.run_id
    um_per_px = ad.camera_params.pixel_size_m / ad.camera_params.magnification * 1e6

    avg = mode_averages(ad)
    peaks, smooth = {}, {}
    for m, (od, n) in avg.items():
        peaks[m], smooth[m] = peak(od)
        print(f"{MODES[m]:>13}: {n} shots, smoothed peak at row {peaks[m][0]}, "
              f"column {peaks[m][1]}, smoothed peak OD {smooth[m].max():.3f}")

    (r1, c1), (r2, c2) = peaks[1], peaks[2]
    d_px = np.hypot(r2 - r1, c2 - c1)
    print(f"1064 -> 980: {c2 - c1:+d} px horizontal, {r2 - r1:+d} px vertical, "
          f"{d_px:.1f} px = {d_px * um_per_px:.1f} um ({um_per_px:.2f} um/px from camera_params)")
    sheet = smooth[0]
    for m in (1, 2):
        r, c = peaks[m]
        print(f"light-sheet OD at the {MODES[m]} peak: {sheet[r, c]:.3f} "
              f"({sheet[r, c] / sheet.max():.0%} of the light sheet's smoothed peak)")

    # zoom window centred between the two tweezer peaks
    rc, cc = (r1 + r2) // 2, (c1 + c2) // 2
    H, W = sheet.shape
    r0, r1w = max(rc - HALF_WIDTH_PX, 0), min(rc + HALF_WIDTH_PX, H)
    c0, c1w = max(cc - HALF_WIDTH_PX, 0), min(cc + HALF_WIDTH_PX, W)
    extent = [c0, c1w, r1w, r0]     # imshow extent in full-frame pixels

    fig, axs = plt.subplots(1, 4, figsize=(16, 4.5), layout='constrained')
    for ax, m in zip(axs[:3], MODES):
        im = ax.imshow(avg[m][0][r0:r1w, c0:c1w], extent=extent, cmap='viridis')
        ax.set_title(f"{MODES[m]} ({avg[m][1]} shots)")
        fig.colorbar(im, ax=ax, shrink=0.8, label='OD')

    ax = axs[3]
    ax.imshow(sheet[r0:r1w, c0:c1w], extent=extent, cmap='gray')
    colors = {1: 'tab:red', 2: 'tab:cyan'}
    rows, cols = np.arange(r0, r1w), np.arange(c0, c1w)
    for m in (1, 2):
        sm = smooth[m]
        ax.contour(cols, rows, sm[r0:r1w, c0:c1w], levels=[CONTOUR_LEVEL * sm.max()],
                   colors=colors[m], linewidths=1.5)
        ax.plot(peaks[m][1], peaks[m][0], '+', color=colors[m], ms=12, mew=2,
                label=f"{MODES[m]} ({CONTOUR_LEVEL:.0%} contour)")
    ax.set_xlim(c0, c1w)
    ax.set_ylim(r1w, r0)
    ax.set_title("light sheet (gray) + tweezers")
    ax.legend(loc='lower right', fontsize=8)

    for ax in axs:
        ax.set_xlabel('horizontal (x, tweezer axis), px')
    axs[0].set_ylabel('vertical (y), px')
    fig.suptitle(f"Run {rid}: light sheet vs 1064 and 980 loading, z Basler, "
                 f"repeat-averaged OD; smoothing {SMOOTH_PX:g} px")
    plt.show()


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
