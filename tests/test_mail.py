"""Read-only mail API tests using a fake IMAP connection."""
import contextlib
import email.message

from app.api import create_app
from app.config import Config
from app.mail import api as mail_api


KEY = "dev-key-123"
HDR = {"X-API-Key": KEY, "Content-Type": "application/json"}


def _app(root):
    cfg = Config()
    cfg.storage_path = str(root)
    cfg.schema_path = str(root) + "/schemas"
    cfg.start_background = False
    cfg.dev_api_key = KEY
    cfg.mail_username = "user@example.com"
    cfg.mail_password = "app-password"
    cfg.observation = {"enabled": True, "storage": {"flushIntervalSeconds": 0}}
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app


def _raw_message():
    msg = email.message.EmailMessage()
    msg["From"] = "Alice Example <alice@example.com>"
    msg["To"] = "Henk <mulder@skystrategy.com>"
    msg["Cc"] = "Bob <bob@example.com>"
    msg["Subject"] = "A test subject"
    msg["Date"] = "Fri, 19 Dec 2026 08:00:00 +0100"
    msg["Message-ID"] = "<abc123@example.com>"
    msg.set_content("Hello Henk,\n\nThis is the body.")
    msg.add_attachment(b"attachment bytes", maintype="application",
                       subtype="pdf", filename="invoice.pdf")
    return msg.as_bytes()


class FakeIMAP:
    def __init__(self):
        self.selects = []
        self.fetches = []

    def list(self):
        return ("OK", [b'(\\HasNoChildren) "/" "INBOX"',
                       b'(\\HasNoChildren) "/" "Archive"'])

    def status(self, mailbox, items):
        name = mailbox.strip('"')
        if name == "INBOX":
            return ("OK", [b'"INBOX" (MESSAGES 2 UNSEEN 1 UIDNEXT 3)'])
        return ("OK", [b'"Archive" (MESSAGES 0 UNSEEN 0 UIDNEXT 1)'])

    def select(self, mailbox, readonly=False):
        self.selects.append((mailbox, readonly))
        return ("OK", [b"2"])

    def uid(self, command, *args):
        if command.upper() == "SEARCH":
            return ("OK", [b"1 2"])
        if command.upper() == "FETCH":
            uid, spec = args[0], args[1]
            self.fetches.append((uid, spec))
            if "HEADER.FIELDS" in spec:
                if uid == "1":
                    raw = b"From: Alice <alice@example.com>\r\nTo: mulder@skystrategy.com\r\nSubject: Older\r\nDate: Thu, 18 Dec 2026 08:00:00 +0100\r\nMessage-ID: <old@example.com>\r\n\r\n"
                    meta = b"1 (FLAGS (\\Seen) BODY[HEADER.FIELDS (FROM TO CC SUBJECT DATE MESSAGE-ID)] {%d}" % len(raw)
                else:
                    raw = b"From: Alice <alice@example.com>\r\nTo: mulder@skystrategy.com\r\nSubject: A test subject\r\nDate: Fri, 19 Dec 2026 08:00:00 +0100\r\nMessage-ID: <abc123@example.com>\r\n\r\n"
                    meta = b"2 (FLAGS () BODY[HEADER.FIELDS (FROM TO CC SUBJECT DATE MESSAGE-ID)] {%d}" % len(raw)
                return ("OK", [(meta, raw)])
            raw = _raw_message()
            meta = b"2 (FLAGS () BODY[] {%d}" % len(raw)
            return ("OK", [(meta, raw)])
        return ("OK", [b""])

    def logout(self):
        pass


def test_mail_requires_config(tmp_path):
    app = _app(tmp_path)
    app.config["MORPHEUS"].mail_password = ""
    c = app.test_client()
    r = c.get("/mail-api/status", headers=HDR)
    assert r.status_code == 200 and r.get_json()["configured"] is False
    r = c.get("/mail-api/folders", headers=HDR)
    assert r.status_code == 503 and r.get_json()["code"] == "MAIL_NOT_CONFIGURED"


def test_mail_read_only_and_message_detail(tmp_path, monkeypatch):
    app = _app(tmp_path)
    fake = FakeIMAP()

    @contextlib.contextmanager
    def fake_session(config):
        yield fake

    monkeypatch.setattr(mail_api, "mail_session", fake_session)
    c = app.test_client()

    r = c.get("/mail-api/status", headers=HDR)
    assert r.status_code == 200
    assert r.get_json()["configured"] is True
    assert "password" not in r.get_data(as_text=True).lower()

    r = c.get("/mail-api/folders", headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    folders = r.get_json()["folders"]
    assert [f["name"] for f in folders] == ["INBOX", "Archive"]
    assert folders[0]["messages"] == 2 and folders[0]["unseen"] == 1

    r = c.get("/mail-api/messages?folder=INBOX&limit=10", headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()
    assert data["total"] == 2 and data["returned"] == 2
    assert data["messages"][0]["uid"] == 2
    assert data["messages"][0]["subject"] == "A test subject"
    assert data["messages"][0]["unseen"] is True
    assert data["messages"][1]["uid"] == 1 and data["messages"][1]["unseen"] is False
    assert all(readonly for _, readonly in fake.selects)
    assert all("PEEK" in spec for _, spec in fake.fetches)

    r = c.get("/mail-api/message?folder=INBOX&uid=2", headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    msg = r.get_json()
    assert msg["subject"] == "A test subject"
    assert msg["from"] == "Alice Example <alice@example.com>"
    assert "This is the body." in msg["bodyText"]
    assert msg["attachments"][0]["filename"] == "invoice.pdf"
    assert msg["messageId"] == "abc123@example.com"
    assert msg["saveId"].startswith("mail/")
    assert all("PEEK" in spec for _, spec in fake.fetches)

    # invalid folder is refused
    r = c.get("/mail-api/messages?folder=Nope", headers=HDR)
    assert r.status_code == 400

    # the frontend's save action writes an Email object through the normal API
    object_id = msg["saveId"]
    saved = {
        "@context": "https://sodea.org/context/1", "@type": "Email",
        "@id": object_id, "slug": object_id,
        "title": msg["subject"], "from": msg["from"], "to": msg["to"],
        "cc": msg["cc"], "mailDate": msg["date"], "messageId": msg["messageId"],
        "folder": msg["folder"], "uid": msg["uid"],
        "body": msg["bodyText"], "attachments": msg["attachments"], "tags": ["email"],
    }
    r = c.put("/objects/" + object_id, json=saved,
              headers={**HDR, "X-Actor": "apps/mail"})
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    r = c.get("/objects/" + object_id, headers={"X-API-Key": KEY})
    assert r.status_code == 200
    stored = r.get_json()
    assert stored["@type"] == "Email" and stored["title"] == "A test subject"
    assert stored["body"] == msg["bodyText"]


def test_set_password_writes_config_only(tmp_path):
    import json
    import os
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"mail_username": "user@example.com",
                                    "mail_password": ""}))
    os.chmod(cfg_path, 0o640)
    app = _app(tmp_path)
    config = app.config["MORPHEUS"]
    config.mail_password = ""
    config._config_path = str(cfg_path)
    c = app.test_client()

    r = c.post("/mail-api/set-password", json={"password": "device-secret-123456"},
               headers=HDR)
    assert r.status_code == 200
    assert r.get_json() == {"configured": True}
    assert "device-secret-123456" not in r.get_data(as_text=True)
    saved = json.loads(cfg_path.read_text())
    assert saved["mail_password"] == "device-secret-123456"
    assert config.mail_password == "device-secret-123456"
    assert (os.stat(cfg_path).st_mode & 0o777) == 0o640
    r = c.get("/mail-api/status", headers=HDR)
    assert r.get_json()["configured"] is True
    assert "device-secret" not in r.get_data(as_text=True)
    # missing password is refused
    r = c.post("/mail-api/set-password", json={"password": " "}, headers=HDR)
    assert r.status_code == 400
    # not in any object
    from app.storage import build_storage
    storage = build_storage(config)
    assert storage.list() == []


def test_folder_visibility_preferences(tmp_path):
    app = _app(tmp_path)
    c = app.test_client()
    r = c.get("/mail-api/preferences", headers=HDR)
    assert r.status_code == 200 and r.get_json()["visibleFolders"] is None
    r = c.put("/mail-api/preferences", json={"visibleFolders": ["INBOX", "Sent", "INBOX"]}, headers=HDR)
    assert r.status_code == 200
    assert r.get_json()["visibleFolders"] == ["INBOX", "Sent"]
    r = c.get("/mail-api/preferences", headers=HDR)
    assert r.get_json()["visibleFolders"] == ["INBOX", "Sent"]
    # empty selection refused
    r = c.put("/mail-api/preferences", json={"visibleFolders": []}, headers=HDR)
    assert r.status_code == 400
    # null restores all
    r = c.put("/mail-api/preferences", json={"visibleFolders": None}, headers=HDR)
    assert r.status_code == 200 and r.get_json()["visibleFolders"] is None
    # hidden messages + categories persist and merge
    r = c.put("/mail-api/preferences", json={"hiddenMessages": ["abc@example.com", "INBOX:2", "abc@example.com"]}, headers=HDR)
    assert r.status_code == 200
    assert r.get_json()["hiddenMessages"] == ["abc@example.com", "INBOX:2"]
    r = c.put("/mail-api/preferences", json={"messageCategories": ["visible", "hidden"]}, headers=HDR)
    assert r.status_code == 200
    prefs = r.get_json()
    assert prefs["hiddenMessages"] == ["abc@example.com", "INBOX:2"]
    assert prefs["messageCategories"] == ["visible", "hidden"]
    r = c.put("/mail-api/preferences", json={"hiddenMessages": []}, headers=HDR)
    assert r.get_json()["hiddenMessages"] == []
    r = c.put("/mail-api/preferences", json={"messageCategories": []}, headers=HDR)
    assert r.status_code == 400
    r = c.put("/mail-api/preferences", json={"theme": "midnight"}, headers=HDR)
    assert r.status_code == 200 and r.get_json()["theme"] == "midnight"
    r = c.get("/mail-api/preferences", headers=HDR)
    assert r.get_json()["theme"] == "midnight"


def _raw_html_message():
    import base64
    from email.mime.image import MIMEImage
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    root = MIMEMultipart("related")
    root["From"] = "News <news@example.com>"
    root["To"] = "Henk <mulder@skystrategy.com>"
    root["Subject"] = "HTML with an image"
    root["Date"] = "Fri, 19 Dec 2026 09:00:00 +0100"
    root["Message-ID"] = "<html1@example.com>"
    html = MIMEText('<p>Hello<br><img src="cid:logo@x"><script>alert(1)</script></p>', "html")
    root.attach(html)
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    img = MIMEImage(png, "png")
    img.add_header("Content-ID", "<logo@x>")
    img.add_header("Content-Disposition", "inline", filename="logo.png")
    root.attach(img)
    return root.as_bytes()


class FakeIMAPHtml(FakeIMAP):
    def uid(self, command, *args):
        if command.upper() == "SEARCH":
            return ("OK", [b"3"])
        if command.upper() == "FETCH":
            self.fetches.append((args[0], args[1]))
            raw = _raw_html_message()
            meta = b"3 (FLAGS () BODY[] {%d}" % len(raw)
            return ("OK", [(meta, raw)])
        return ("OK", [b""])


def test_mail_html_images_and_part_endpoint(tmp_path, monkeypatch):
    app = _app(tmp_path)
    fake = FakeIMAPHtml()

    @contextlib.contextmanager
    def fake_session(config):
        yield fake

    monkeypatch.setattr(mail_api, "mail_session", fake_session)
    c = app.test_client()
    r = c.get("/mail-api/message?folder=INBOX&uid=3", headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    msg = r.get_json()
    assert "img" in msg["bodyHtml"]
    assert "/mail-api/part?folder=INBOX&uid=3&part=" in msg["bodyHtml"]
    assert "<script" not in msg["bodyHtml"].lower()
    assert msg["inlineImages"][0]["cid"] == "logo@x"
    assert msg["saveId"] == "mail/" + __import__("hashlib").sha1(
        b"html1@example.com").hexdigest()[:16]
    part = msg["inlineImages"][0]["part"]
    r = c.get(f"/mail-api/part?folder=INBOX&uid=3&part={part}", headers={"X-API-Key": KEY})
    assert r.status_code == 200
    assert r.headers["Content-Type"].startswith("image/png")
    assert r.data.startswith(b"\x89PNG")
    # non-image part (the html text) is refused
    r = c.get("/mail-api/part?folder=INBOX&uid=3&part=1", headers={"X-API-Key": KEY})
    assert r.status_code == 404


def test_attachment_endpoint_serves_file(tmp_path, monkeypatch):
    app = _app(tmp_path)
    fake = FakeIMAP()

    @contextlib.contextmanager
    def fake_session(config):
        yield fake

    monkeypatch.setattr(mail_api, "mail_session", fake_session)
    c = app.test_client()
    msg = c.get("/mail-api/message?folder=INBOX&uid=2", headers=HDR).get_json()
    assert msg["attachments"], "expected attachment metadata"
    att = msg["attachments"][0]
    assert att["filename"] == "invoice.pdf"
    r = c.get(f"/mail-api/attachment?folder=INBOX&uid=2&part={att['part']}",
              headers={"X-API-Key": KEY})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.headers["Content-Type"].startswith("application/pdf")
    assert r.data.startswith(b"attachment bytes")
    assert 'filename="invoice.pdf"' in r.headers["Content-Disposition"]
    assert r.headers["Content-Disposition"].startswith("inline")
    # a body text part is not served as an attachment
    r = c.get("/mail-api/attachment?folder=INBOX&uid=2&part=1",
              headers={"X-API-Key": KEY})
    assert r.status_code == 404


def test_saved_email_references_pdf_uploaded_as_media(tmp_path, monkeypatch):
    app = _app(tmp_path)

    @contextlib.contextmanager
    def fake_session(config):
        yield FakeIMAP()

    monkeypatch.setattr(mail_api, "mail_session", fake_session)
    c = app.test_client()
    msg = c.get("/mail-api/message?folder=INBOX&uid=2", headers=HDR).get_json()
    att = msg["attachments"][0]
    raw = c.get(f"/mail-api/attachment?folder=INBOX&uid=2&part={att['part']}",
                headers={"X-API-Key": KEY})
    assert raw.status_code == 200
    up = c.post("/media", data=raw.data, headers={
        "X-API-Key": KEY, "Content-Type": "application/pdf",
        "X-Filename": att["filename"], "X-Actor": "apps/mail"})
    assert up.status_code == 201, up.get_data(as_text=True)
    media = up.get_json()
    assert media["slug"].startswith("media/")
    assert media["url"].startswith("/media/") and media["url"].endswith(".pdf")
    email = {
        "@context": "https://sodea.org/context/1", "@type": "Email",
        "@id": msg["saveId"], "slug": msg["saveId"],
        "title": msg["subject"], "body": msg["bodyText"],
        "attachments": [{**att, "media": media["slug"], "mediaUrl": media["url"]}],
        "media": [media["slug"]], "tags": ["email"],
    }
    r = c.put("/objects/" + msg["saveId"], json=email,
              headers={**HDR, "X-Actor": "apps/mail"})
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    saved = c.get("/objects/" + msg["saveId"], headers={"X-API-Key": KEY}).get_json()
    assert saved["media"] == [media["slug"]]
    assert saved["attachments"][0]["media"] == media["slug"]
    served = c.get(media["url"], headers={"X-API-Key": KEY})
    assert served.status_code == 200 and served.data == raw.data
    listing = c.get("/mail-api/messages?folder=INBOX&limit=10", headers=HDR).get_json()
    by_uid = {m["uid"]: m for m in listing["messages"]}
    assert by_uid[2]["saved"] is True and by_uid[2]["saveId"] == msg["saveId"]
    assert by_uid[1]["saved"] is False


def test_send_reply_builds_threaded_message_and_sends(tmp_path, monkeypatch):
    from app.mail import smtp as mail_smtp
    app = _app(tmp_path)
    config = app.config["MORPHEUS"]
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent["host"] = host; sent["port"] = port
        def ehlo(self): pass
        def has_extn(self, name): return name == "starttls"
        def starttls(self, context=None): sent["tls"] = True
        def login(self, user, password): sent["login"] = (user, password)
        def send_message(self, msg): sent["msg"] = msg
        def quit(self): sent["quit"] = True

    monkeypatch.setattr(mail_smtp.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mail_smtp, "_append_sent_copy", lambda config, raw: "Sent")
    c = app.test_client()
    r = c.post("/mail-api/send", json={
        "to": "Alice <alice@example.com>",
        "cc": "Bob <bob@example.com>",
        "subject": "Re: A test subject",
        "body": "Thanks, noted.",
        "inReplyTo": "<abc123@example.com>",
        "references": ["<abc123@example.com>"],
    }, headers={**HDR, "X-Actor": "apps/mail"})
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["sent"] is True and body["sentCopy"] == "Sent"
    assert body["to"] == ["alice@example.com"]
    assert body["cc"] == ["bob@example.com"]
    msg = sent["msg"]
    assert sent["login"] == ("user@example.com", "app-password")
    assert msg["In-Reply-To"] == "<abc123@example.com>"
    assert msg["References"] == "<abc123@example.com>"
    assert msg["Subject"] == "Re: A test subject"
    assert "Thanks, noted." in msg.get_content()
    # header injection / empty recipient are refused
    r = c.post("/mail-api/send", json={"to": "a@b.com\r\nBcc: x@y.com", "subject": "x",
                                       "body": "x"}, headers=HDR)
    assert r.status_code == 400
    r = c.post("/mail-api/send", json={"to": "", "subject": "x", "body": "x"},
               headers=HDR)
    assert r.status_code == 400


def test_send_new_email_with_attachment(tmp_path, monkeypatch):
    from app.mail import smtp as mail_smtp
    app = _app(tmp_path)
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): pass
        def ehlo(self): pass
        def has_extn(self, name): return False
        def login(self, user, password): pass
        def send_message(self, msg): sent["msg"] = msg
        def quit(self): pass

    monkeypatch.setattr(mail_smtp.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mail_smtp, "_append_sent_copy", lambda config, raw: "Sent")
    import base64
    c = app.test_client()
    r = c.post("/mail-api/send", json={
        "to": "alice@example.com", "subject": "New note", "body": "See attached.",
        "attachments": [{"filename": "note.pdf", "contentType": "application/pdf",
                         "data": base64.b64encode(b"%PDF-1.4 test").decode()}],
    }, headers={**HDR, "X-Actor": "apps/mail"})
    assert r.status_code == 200, r.get_data(as_text=True)
    msg = sent["msg"]
    parts = list(msg.iter_attachments())
    assert len(parts) == 1
    assert parts[0].get_filename() == "note.pdf"
    assert parts[0].get_content_type() == "application/pdf"
    assert parts[0].get_payload(decode=True) == b"%PDF-1.4 test"
    # malformed attachment is refused before SMTP
    r = c.post("/mail-api/send", json={
        "to": "alice@example.com", "subject": "x", "body": "x",
        "attachments": [{"filename": "x.pdf", "contentType": "application/pdf",
                         "data": "not base64!!"}],
    }, headers=HDR)
    assert r.status_code == 400


def test_poll_folders_status(tmp_path, monkeypatch):
    app = _app(tmp_path)
    monkeypatch.setattr(mail_api, "mail_session", lambda config: contextlib.nullcontext(FakeIMAP()))
    c = app.test_client()
    r = c.get("/mail-api/poll?folders=INBOX,Archive,Nope", headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    rows = {row["folder"]: row for row in r.get_json()["folders"]}
    assert set(rows) == {"INBOX", "Archive"}
    assert rows["INBOX"]["messages"] == 2 and rows["INBOX"]["unseen"] == 1
    assert rows["INBOX"]["latestUid"] == 2 and rows["INBOX"]["uidNext"] == 3
    assert rows["Archive"]["messages"] == 0
