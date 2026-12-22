"""kexp's configuration for liveOD.

liveOD itself lives in waxx (waxx.util.live_od) and is lab-independent; this is
everything the K machine tells it. The launcher
(kexp/util/live_od/gui/main_window.py, i.e. _bat/live_od.bat) calls
``make_live_od_config()`` and hands the result to waxx.

Imports are inside the function on purpose: importing this module must stay free
of side effects. kexp.config.ip touches the data drive and executes the device
db; kexp.config.camera_id builds the camera table.
"""

# Camera bar: the buttons of the liveOD window, left to right. (Also the order of
# the camera buttons in the remote viewer, which follows the CAMERA_STATE
# broadcast. Before the move to waxx the local bar was laid out in this order and
# the broadcast listed x before z; there is now one order.)
# CAMERA_BAR_KEYS = ("xy_basler", "basler_2dmot", "z_basler", "x_basler", "andor")
# x_basler off 2026-12-19 (user): the beacon Basler server serves it, as it does the
# MOT basler, so remote viewers get its small-picture stream. Runs still take its
# diagnostic images, from that server. To use it as a run's camera, put it back.
CAMERA_BAR_KEYS = ("xy_basler", "basler_2dmot", "z_basler", "andor")
# Opened as soon as the window starts. None: every camera starts closed, as before.
CAMERAS_OPEN_ON_START = ()
# Camera host mode only (LiveODConfig.use_camera_host): opened when the host
# starts. The Andor, so that the SLM spot finder subscribes to liveOD's instead of
# opening the SDK itself (INTERFACES D-f).
CAMERA_HOST_CLAIM_ON_START = ("andor",)


def _default_roi_id_for(camera_key):
    """Saved-ROI ids (rows of roi.xlsx) liveOD starts from."""
    if "andor" in camera_key:
        return "andor_all"
    if "basler" in camera_key:
        return "basler_all"
    return None


def andor_constraints():
    """The lab's constraints on the Andor (category "andor_emccd"), beyond its
    category's own: liveOD's camera host and the Andor camera server
    (kexp.control.cameras.andor_server) refuse them alike."""
    from beacon.camera.schema import Constraint

    # The DU897's vertical clock at index 0 (0.3 us) with amplitude index 0
    # (Normal) moves no charge: the light frames of run 80708 held no image
    # (light - dark peak 38 ADU vs 9400 ADU at 0.5 us / +3 in run 80707). The
    # camera host refuses it for runs and live streaming alike (see
    # kexp.config.camera_id for the sweep).
    du897_vs = Constraint(
        when=(("vs_speed", "==", 0), ("vs_amp", "==", 0)), level="refuse",
        reason="0.3 us vertical clock with Normal amplitude transfers no charge "
               "(runs 80707/80708)")
    return (du897_vs,)


def tool_windows():
    """The toolbar's tool windows (waxx ToolWindow), for the acquisition window
    and the remote viewer alike. Each runs as its own process."""
    import sys
    from waxx.util.live_od.config import ToolWindow
    return [
        ToolWindow("Diagnostics", [sys.executable, "-m", "kexp.util.guis.diagnostic_viewer"],
                   "Diagnostic viewer: the MOT / GM / 2D-MOT fluorescence and beam frames of "
                   "each shot against a saved reference (its own window)",
                   help="Opens the Diagnostic Viewer, which shows the extra pictures taken in "
                        "each shot, such as the laser beams, and compares their brightness "
                        "with a good day."),
    ]


def make_live_od_config():
    """Build the waxx LiveODConfig for the K machine."""
    from waxa.data import DataSaver
    from waxx.util.live_od.config import LiveODConfig

    # liveOD divides integrated OD by a cross section chosen per shot from the
    # field at imaging -- the same rule the analysis applies to the saved run
    # (waxa.calibrations.cross_section, on the recorded outer-coil current).
    from waxx.util.live_od.shot_cross_section import cross_section_for_shot

    from kexp.config.ip import server_talk, PATHS
    from kexp.config.camera_id import cameras
    from kexp.config.expt_params import ExptParams

    def resolve_camera_params(camera_key):
        for value in vars(cameras).values():
            key = getattr(value, "key", None)
            if isinstance(key, bytes):
                key = key.decode()
            if key is not None and key == camera_key:
                return value
        return None

    return LiveODConfig(
        data_saver=DataSaver(*PATHS, server_talk=server_talk),
        run_id_source=server_talk,
        camera_params_list=[getattr(cameras, key) for key in CAMERA_BAR_KEYS],
        cameras_open_on_start=list(CAMERAS_OPEN_ON_START),
        resolve_camera_params=resolve_camera_params,
        default_roi_id_for=_default_roi_id_for,
        params_factory=ExptParams,
        cross_section_for_shot=cross_section_for_shot,
        # The camera host (k-jam/jpagett/camera_host/PLAN.md): liveOD owns its
        # cameras through one worker thread each and serves them to the spot
        # finder and the Camera Viewer. Off: CameraNanny opens them, as before.
        use_camera_host=True,  # flip to True after the hardware smoke (k-jam/jpagett/camera_host/PLAN.md)
        camera_host_claim_on_start=CAMERA_HOST_CLAIM_ON_START,
        # Lab PCs may snap liveOD's cameras (a diagnostic stream's probe from a
        # run launched off kong); never during a run that holds the camera.
        camera_host_snap_from=("192.168.1.",),
        camera_constraints={"andor_emccd": andor_constraints()},
        # Kept exactly as it was: the pinned taskbar button's identity.
        tool_windows=tool_windows(),
        app_user_model_id="weldlab.kexp.gui.live_od",
        window_title="LiveOD Server",
    )
