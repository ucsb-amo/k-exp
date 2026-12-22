"""Ethernet Relay panel - embeds EthernetRelayGUI."""

from __future__ import annotations

from waxx.util.dashboard.embed_helpers import WidgetPanelBase, embed_main_window


class EthernetRelayPanel(WidgetPanelBase):
    def __init__(self, parent=None):
        super().__init__(parent)
        from kexp.util.guis.ethernet_relay.ethernet_relay_gui import EthernetRelayGUI  # noqa: PLC0415

        self._gui = EthernetRelayGUI()
        embed_main_window(self, self._gui)
        self._gui.magnets_inhibited_changed.connect(self._on_magnets_inhibited)

    def _on_magnets_inhibited(self, inhibited: bool) -> None:
        self.set_alert("The magnets are inhibited by the ethernet relay." if inhibited else "")

    def cleanup(self) -> None:
        self._gui.stop()
        super().cleanup()


__all__ = ["EthernetRelayPanel"]
