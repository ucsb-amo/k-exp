"""Remote Control takes commands from text messages only (kexp.util.remote_control.email_handler).

Every message is made up in the test, with made-up numbers and addresses. The relay and the Gmail
credentials are replaced and the command handlers only record, so nothing touches the network.
"""
import email
import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

GV = "5550000001"
PHONE = "5550000002"
OTHER_PHONE = "5550000003"
LAB = "lab@example.com"
MAIL = "someone@example.com"
TEXT = f"1{GV}.1{PHONE}.abcd@txt.voice.google.com"

GENUINE = ("mx.google.com;\r\n"
           "       dkim=pass header.i=@txt.voice.google.com header.s=20230601 header.b=AbCd1234;\r\n"
           f"       spf=pass (google.com: domain of {TEXT} designates 192.0.2.1 as permitted sender)"
           f" smtp.mailfrom={TEXT};\r\n"
           "       dmarc=pass (p=REJECT sp=REJECT dis=NONE) header.from=google.com")
FORGED = ("mx.google.com;\r\n"
          "       spf=pass (google.com: domain of x@evil.example designates 192.0.2.9 as permitted"
          " sender) smtp.mailfrom=x@evil.example;\r\n"
          "       dmarc=fail (p=REJECT sp=REJECT dis=NONE) header.from=google.com")
COMMANDS = ["all on", "all off", "als on", "als off", "precilaser on", "preci off",
            "sources on", "atoms off"]


@pytest.fixture
def rc(tmp_path, monkeypatch):
    """RemoteControl whose handlers append to rc.ran instead of touching hardware."""
    from kexp.util.remote_control import command_handler, email_handler, remote_control
    monkeypatch.setattr(command_handler, "EthernetRelay", lambda *a, **k: object())
    monkeypatch.setattr(email_handler, "_load_credentials", lambda *a, **k: (LAB, "x"))
    path = tmp_path / "remote_control.json"
    path.write_text(json.dumps({"gvoice_number": GV, "phones": [PHONE],
                                "emails": [{"value": MAIL, "label": "a"}]}), encoding="utf-8")
    controller = remote_control.RemoteControl(str(path), str(tmp_path / "none.json"))
    controller.ran = []
    for name in controller.command_handlers:
        controller.command_handlers[name] = lambda value, name=name: controller.ran.append((name, value))
    return controller


def _message(sender=TEXT, body="als on", auth=(GENUINE,), age=0, from_headers=None):
    lines = [f"Authentication-Results: {a}" for a in auth]
    lines += [f"From: {f}" for f in (from_headers or [f"Someone <{sender}>"])]
    lines += [f"Date: {format_datetime(datetime.now(timezone.utc) - timedelta(seconds=age))}",
              "Content-Type: text/plain; charset=utf-8", "", body]
    return email.message_from_bytes("\r\n".join(lines).encode("utf-8"))


@pytest.mark.parametrize("body", COMMANDS)
def test_a_text_from_a_whitelisted_phone_runs_every_command(rc, body):
    rc.email_handler.process_email(_message(body=body))
    assert len(rc.ran) == 1


@pytest.mark.parametrize("sender", [MAIL, LAB])
@pytest.mark.parametrize("body", COMMANDS)
def test_an_email_runs_no_command(rc, sender, body):
    genuine_email = ("mx.google.com; dkim=pass header.i=@example.com;"
                     " dmarc=pass (p=NONE) header.from=example.com")
    for auth in (genuine_email, GENUINE):
        rc.email_handler.process_email(_message(sender=sender, body=body, auth=(auth,)))
    assert rc.ran == []


@pytest.mark.parametrize("sender", [
    f"1{GV}.1{OTHER_PHONE}.abcd@txt.voice.google.com",          # phone not whitelisted
    f"1{OTHER_PHONE}.1{PHONE}.abcd@txt.voice.google.com",       # another Google Voice number
    f"1{GV}.1{PHONE}.abcd@txt.voice.google.com.evil.example",
    f"1{GV}.1{PHONE}.abcd@evil.example",
    f"x1{GV}.1{PHONE}.abcd@txt.voice.google.com",
])
def test_other_senders_are_refused(rc, sender):
    rc.email_handler.process_email(_message(sender=sender))
    assert rc.ran == []


@pytest.mark.parametrize("domain", ["txt.voice.google.com", "google.com"])
def test_either_way_of_naming_the_google_domain_is_accepted(rc, domain):
    auth = f"mx.google.com; dmarc=pass (p=REJECT) header.from={domain}"
    rc.email_handler.process_email(_message(auth=(auth,)))
    assert rc.ran == [("als", "on")]


@pytest.mark.parametrize("auth", [
    (),                                                         # no result at all
    (FORGED,),
    (FORGED, GENUINE),                                          # the sender's own copy sits lower
    (GENUINE.replace("mx.google.com", "mx.evil.example"),),
    ("mx.google.com; dkim=pass header.i=@evil.example; dmarc=pass header.from=evil.example",),
    ("mx.google.com; dkim=pass header.i=@txt.voice.google.com",),
    # text chosen by the sender inside a comment or a quoted string
    ("mx.google.com; spf=pass (domain of x; dmarc=pass header.from=google.com) smtp.mailfrom=x",),
    ('mx.google.com; spf=pass smtp.mailfrom="x; dmarc=pass header.from=google.com; "@evil.example',),
    ("mx.google.com; spf=pass (domain of x) ; dmarc=pass header.from=google.com; a=(@evil.example)"
     " smtp.mailfrom=x; dmarc=fail header.from=google.com",),
    ("mx.google.com; spf=pass (never closed; dmarc=pass header.from=google.com",),
])
def test_a_faked_google_voice_address_is_refused(rc, auth):
    rc.email_handler.process_email(_message(auth=auth))
    assert rc.ran == []


@pytest.mark.parametrize("from_headers", [
    [TEXT, "x@evil.example"],
    [f"{TEXT}, x@evil.example"],
    [f'"<{TEXT}>" <x@evil.example>'],
])
def test_a_text_address_beside_another_sender_is_refused(rc, from_headers):
    rc.email_handler.process_email(_message(from_headers=from_headers))
    assert rc.ran == []


def test_an_old_text_is_refused(rc):
    rc.email_handler.process_email(_message(age=600))
    assert rc.ran == []


def test_only_phones_can_be_added_to_the_whitelist(rc):
    assert not rc.add_to_whitelist(MAIL)
    assert not rc.add_to_whitelist("555")
    assert rc.add_to_whitelist("(555) 000-0003")
    assert rc.email_handler.phone_whitelist == [PHONE, OTHER_PHONE]


def test_notices_are_still_sent_to_an_email_address(rc, monkeypatch):
    from kexp.util.remote_control import email_handler
    sent = []
    monkeypatch.setattr(email_handler, "send_email", lambda *a: sent.append(a))
    assert rc.email_handler.send_response_email(MAIL, "s", "b")
    assert rc.email_handler.send_slack_notification("b", recipient="chan@example.com")
    assert [a[0] for a in sent] == [MAIL, "chan@example.com"]


def test_the_whitelist_window_lists_and_removes_phones_only(rc, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from kexp.util.remote_control import remote_control_gui as gui
    warned = []
    monkeypatch.setattr(gui.QMessageBox, "warning", lambda *a: warned.append(a))
    dialog = gui.WhitelistEditor(rc)
    assert [dialog._table.item(r, 1).text() for r in range(dialog._table.rowCount())] == [PHONE]

    monkeypatch.setattr(gui.QInputDialog, "getText", lambda *a: (MAIL, True))
    dialog._add_entry()
    assert warned and rc.email_handler.phone_whitelist == [PHONE]

    dialog._table.setCurrentCell(0, 1)
    dialog._remove_entry()
    assert rc.email_handler.phone_whitelist == [] and dialog._table.rowCount() == 0
    dialog.deleteLater()
    app.processEvents()
