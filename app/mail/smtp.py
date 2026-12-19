"""Send mail through Infomaniak's SMTP, with threading headers and a Sent copy."""
from __future__ import annotations

import base64
import contextlib
import email.utils
import imaplib
import re
import smtplib
import ssl
import time
from email.message import EmailMessage

from .imap import (
    MailError, MailInputError, _folder_names, _quote, mail_session, mail_settings,
)


def smtp_settings(config):
    return {
        "host": (getattr(config, "mail_smtp_host", "") or "mail.infomaniak.com").strip(),
        "port": int(getattr(config, "mail_smtp_port", 587) or 587),
        "username": (getattr(config, "mail_username", "") or "").strip(),
        "password": getattr(config, "mail_password", "") or "",
        "timeout": float(getattr(config, "mail_timeout", 20.0) or 20.0),
    }


def _header_value(value, name, max_len=500):
    if not isinstance(value, str) or len(value) > max_len:
        raise MailInputError("%s is missing or too long" % name)
    if "\r" in value or "\n" in value or "\x00" in value:
        raise MailInputError("%s contains invalid characters" % name)
    return value.strip()


def _clean_addresses(value, name):
    if not isinstance(value, str):
        raise MailInputError("%s must be a string" % name)
    value = _header_value(value, name, 2000)
    if not value:
        return []
    addresses = [addr for _display, addr in email.utils.getaddresses([value]) if addr]
    bad = [addr for addr in addresses if "@" not in addr or any(c.isspace() for c in addr)]
    if not addresses or bad:
        raise MailInputError("%s contains an invalid email address" % name)
    return addresses


def build_reply(config, to, subject, body, cc="", in_reply_to="", references=None,
                attachments=None):
    s = smtp_settings(config)
    if not s["username"] or not s["password"]:
        raise MailError("Mail sending is not configured on the server", status=503,
                        code="MAIL_NOT_CONFIGURED")
    to_list = _clean_addresses(to, "To")
    cc_list = _clean_addresses(cc, "Cc") if cc else []
    if not to_list:
        raise MailInputError("A recipient is required")
    subject = _header_value(subject or "", "Subject", 1000) or "(no subject)"
    if not isinstance(body, str) or not body.strip() or len(body) > 2 * 1024 * 1024:
        raise MailInputError("The message body is empty or too long")
    msg = EmailMessage()
    msg["From"] = s["username"]
    msg["To"] = ", ".join(to_list)
    if cc_list:
        msg["Cc"] = ", ".join(cc_list)
    msg["Subject"] = subject
    msg["Date"] = email.utils.formatdate(localtime=True)
    domain = s["username"].split("@")[-1] if "@" in s["username"] else "localhost"
    msg["Message-ID"] = email.utils.make_msgid(domain=domain)
    if in_reply_to:
        in_reply_to = _header_value(in_reply_to, "In-Reply-To", 1000)
        msg["In-Reply-To"] = in_reply_to
    refs = references
    if isinstance(refs, str):
        refs = refs.split()
    if isinstance(refs, list):
        clean_refs = []
        for ref in refs:
            if isinstance(ref, str) and ref.strip() and "\r" not in ref and "\n" not in ref:
                clean_refs.append(ref.strip())
        if clean_refs:
            msg["References"] = " ".join(clean_refs[-20:])
    msg.set_content(body)
    if attachments:
        if not isinstance(attachments, list) or len(attachments) > 10:
            raise MailInputError("Too many attachments")
        total = 0
        for att in attachments:
            if not isinstance(att, dict):
                raise MailInputError("Invalid attachment")
            filename = _header_value(str(att.get("filename") or ""), "Attachment filename", 200)
            if not filename:
                filename = "attachment"
            ctype = str(att.get("contentType") or "application/octet-stream").split(";")[0].strip().lower()
            if not re.match(r"^[a-z0-9.+-]+/[a-z0-9.+-]+$", ctype):
                ctype = "application/octet-stream"
            data = att.get("data")
            if not isinstance(data, str) or not data:
                raise MailInputError("Attachment data is missing")
            try:
                raw = base64.b64decode(data, validate=True)
            except Exception:
                raise MailInputError("Attachment data is not valid base64")
            total += len(raw)
            if len(raw) > 20 * 1024 * 1024 or total > 20 * 1024 * 1024:
                raise MailInputError("Attachments exceed the 20 MiB limit")
            maintype, subtype = ctype.split("/", 1)
            msg.add_attachment(raw, maintype=maintype, subtype=subtype,
                               filename=filename)
    return msg, to_list, cc_list


def _smtp_session(s):
    if s["port"] == 465:
        return smtplib.SMTP_SSL(s["host"], s["port"],
                                context=ssl.create_default_context(), timeout=s["timeout"])
    conn = smtplib.SMTP(s["host"], s["port"], timeout=s["timeout"])
    conn.ehlo()
    if conn.has_extn("starttls"):
        conn.starttls(context=ssl.create_default_context())
        conn.ehlo()
    return conn


def _append_sent_copy(config, raw):
    """Keep a copy in the server's Sent folder; a failure here never unsends."""
    try:
        with mail_session(config) as conn:
            names = _folder_names(conn)
            folder = next((n for n in names if n.lower() == "sent"), None)
            if not folder:
                folder = next((n for n in names if n.lower().startswith("sent")), None)
            if not folder:
                return None
            typ, _ = conn.append(_quote(folder), "(\\Seen)",
                                 imaplib.Time2Internaldate(time.time()), raw)
            return folder if typ == "OK" else None
    except Exception:
        return None


def send_reply(config, to, subject, body, cc="", in_reply_to="", references=None,
               attachments=None):
    msg, to_list, cc_list = build_reply(config, to, subject, body, cc=cc,
                                        in_reply_to=in_reply_to, references=references,
                                        attachments=attachments)
    s = smtp_settings(config)
    try:
        conn = _smtp_session(s)
    except Exception as exc:
        raise MailError("Could not connect to the SMTP server (%s)" % type(exc).__name__)
    try:
        try:
            conn.login(s["username"], s["password"])
        except smtplib.SMTPAuthenticationError:
            raise MailError("SMTP login failed — check the mail account and device password",
                            status=401, code="MAIL_AUTH")
        except Exception as exc:
            raise MailError("SMTP connection failed (%s)" % type(exc).__name__)
        try:
            conn.send_message(msg)
        except smtplib.SMTPRecipientsRefused:
            raise MailError("The SMTP server refused the recipient", status=400,
                            code="MAIL_INPUT")
        except Exception as exc:
            raise MailError("Sending failed (%s)" % type(exc).__name__)
    finally:
        with contextlib.suppress(Exception):
            conn.quit()
    sent_copy = _append_sent_copy(config, msg.as_bytes())
    return {
        "sent": True,
        "messageId": (msg.get("Message-ID") or "").strip("<>"),
        "to": to_list,
        "cc": cc_list,
        "subject": str(msg.get("Subject") or ""),
        "sentCopy": sent_copy,
    }
