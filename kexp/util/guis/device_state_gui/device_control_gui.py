import sys
from PyQt6.QtWidgets import QApplication

from waxx.util.guis.device_control_gui import DeviceStateGUI

from kexp.config.dds_id import dds_frame, dac_frame
from kexp.util.guis.device_state_gui.monitor_panel import _composite_kwargs, _saved_defaults_kwargs

def main():
    """Main application entry point"""
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('weldlab.kexp.gui.device_control')
    from waxa.taskbar import group_console
    group_console()  # console joins the shared terminals taskbar button
    app = QApplication(sys.argv)
    
    # Set application style
    app.setStyle('Fusion')
    
    dac = dac_frame()
    dds = dds_frame(dac_frame_obj=dac)
    # Create and show main window
    window = DeviceStateGUI(dds_frame=dds,
                            dac_frame=dac,
                            **_composite_kwargs(dds, dac),
                            **_saved_defaults_kwargs())
    window.show()
    
    # Run application
    sys.exit(app.exec())

if __name__ == "__main__":
    main()