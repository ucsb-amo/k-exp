"""Every dashboard panel and server says what it is ("What is this?")."""
import pytest

from kexp.util.dashboard.client_registry import CLIENT_SPECS
from kexp.util.dashboard.server_registry import SERVER_SPECS

SPECS = [("server", s) for s in SERVER_SPECS] + [("client", s) for s in CLIENT_SPECS]


@pytest.mark.parametrize("kind, spec", SPECS, ids=[f"{k}-{s.id}" for k, s in SPECS])
def test_has_a_short_help_text(kind, spec):
    assert spec.help, f"give the {kind} panel '{spec.id}' a help text: two or three plain sentences"
    for text in (spec.help, getattr(spec, "server_help", "")):
        assert len(text.split()) <= 50


def test_the_apps_hand_the_text_to_the_panel():
    from kexp.util.dashboard import client_dashboard_app, server_dashboard_app

    class Panel:
        def set_help(self, text, colors="", server=""):
            self.got = (text, colors, server)

    als = next(s for s in SERVER_SPECS if s.id == "als")
    panel = Panel()
    server_dashboard_app.placement_for(als, panel, {})
    assert panel.got == (als.help, als.help_colors, als.server_help) and als.server_help
    client = CLIENT_SPECS[0]
    client_dashboard_app._placement_for(client, panel, {})
    assert panel.got[0] == client.help
