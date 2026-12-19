"""Read-only IMAP access for the mail app.

The mailbox is read with SELECT ... readonly=True and every body/header fetch
uses BODY.PEEK so the app never marks a message as \\Seen and never changes
mailbox state.  Credentials come from the server config and are never returned
to the browser.
"""
from __future__ import annotations

import base64
import contextlib
import email
import email.header
import email.utils
import hashlib
import html
import imaplib
import re
import ssl
from html.parser import HTMLParser
from urllib.parse import quote

MAX_BODY_CHARS = 400000
MAX_LIST_LIMIT = 50
DEFAULT_LIST_LIMIT = 30


class MailError(RuntimeError):
    status = 502
    code = "MAIL_UPSTREAM"

    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        if status is not None:
            self.status = status
        if code is not None:
            self.code = code


class MailNotConfigured(MailError):
    status = 503
    code = "MAIL_NOT_CONFIGURED"


class MailInputError(MailError):
    status = 400
    code = "MAIL_INPUT"


def mail_settings(config):
    return {
        "host": (getattr(config, "mail_imap_host", "") or "mail.infomaniak.com").strip(),
        "port": int(getattr(config, "mail_imap_port", 993) or 993),
        "username": (getattr(config, "mail_username", "") or "").strip(),
        "password": getattr(config, "mail_password", "") or "",
        "timeout": float(getattr(config, "mail_timeout", 20.0) or 20.0),
    }


def is_configured(config):
    s = mail_settings(config)
    return bool(s["host"] and s["username"] and s["password"])


@contextlib.contextmanager
def mail_session(config):
    """Open a logged-in IMAP-over-TLS connection, closed on exit."""
    s = mail_settings(config)
    if not is_configured(config):
        raise MailNotConfigured("Mail is not configured on the server")
    try:
        conn = imaplib.IMAP4_SSL(
            s["host"], s["port"], ssl_context=ssl.create_default_context(),
            timeout=s["timeout"])
    except Exception as exc:
        raise MailError("Could not connect to %s:%s (%s)" % (
            s["host"], s["port"], type(exc).__name__))
    try:
        try:
            conn.login(s["username"], s["password"])
        except imaplib.IMAP4.error:
            raise MailError("IMAP login failed — check the mail account and app password",
                            status=401, code="MAIL_AUTH")
        yield conn
    finally:
        with contextlib.suppress(Exception):
            conn.logout()


def _quote(value):
    value = str(value)
    if "\r" in value or "\n" in value:
        raise MailInputError("Invalid mailbox name or search value")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _decode_utf7(name):
    """Decode IMAP modified UTF-7 folder names when they contain & sequences."""
    if "&" not in name:
        return name
    out = []
    i = 0
    while i < len(name):
        if name[i] != "&":
            out.append(name[i])
            i += 1
            continue
        j = name.find("-", i + 1)
        if j < 0:
            out.append(name[i])
            i += 1
            continue
        chunk = name[i + 1:j]
        if not chunk:
            out.append("&")
        else:
            try:
                raw = base64.b64decode(chunk.replace(",", "/") + "===")
                out.append(raw.decode("utf-16-be"))
            except Exception:
                out.append(name[i:j + 1])
        i = j + 1
    return "".join(out)


def _unquote_mailbox(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        value = value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return _decode_utf7(value)


def _folder_names(conn):
    typ, data = conn.list()
    if typ != "OK":
        raise MailError("IMAP LIST failed")
    names = []
    for item in data or []:
        if not item:
            continue
        text = item.decode("utf-8", "replace") if isinstance(item, bytes) else str(item)
        m = re.match(r"^\([^)]*\)\s+(?:\"[^\"]*\"|NIL)\s+(.*)$", text)
        raw = m.group(1).strip() if m else text.strip()
        name = _unquote_mailbox(raw)
        if name and name not in names:
            names.append(name)
    return names


def _ensure_folder(conn, folder):
    if not isinstance(folder, str) or not folder.strip():
        raise MailInputError("A folder is required")
    if "\r" in folder or "\n" in folder:
        raise MailInputError("Invalid folder name")
    names = _folder_names(conn)
    if folder not in names:
        raise MailInputError("Unknown folder: %s" % folder)
    return folder


def list_folders(conn):
    names = _folder_names(conn)
    rows = []
    for name in names:
        row = {"name": name, "messages": None, "unseen": None}
        try:
            typ, data = conn.status(_quote(name), "(MESSAGES UNSEEN)")
            if typ == "OK":
                text = " ".join(
                    (x.decode("utf-8", "replace") if isinstance(x, bytes) else str(x))
                    for x in data if x is not None)
                mm = re.search(r"MESSAGES\s+(\d+)", text)
                mu = re.search(r"UNSEEN\s+(\d+)", text)
                if mm:
                    row["messages"] = int(mm.group(1))
                if mu:
                    row["unseen"] = int(mu.group(1))
        except Exception:
            pass
        rows.append(row)
    rows.sort(key=lambda r: (0 if r["name"].upper() == "INBOX" else 1,
                             r["name"].lower()))
    return rows


def poll_folders(conn, folders):
    """Cheap read-only status for a handful of folders (SELECT is not changed)."""
    names = set(_folder_names(conn))
    rows = []
    for folder in folders:
        if not isinstance(folder, str) or folder not in names:
            continue
        row = {"folder": folder, "messages": None, "unseen": None,
               "uidNext": None, "latestUid": None}
        typ, data = conn.status(_quote(folder), "(MESSAGES UNSEEN UIDNEXT)")
        if typ == "OK":
            text = " ".join(
                (x.decode("utf-8", "replace") if isinstance(x, bytes) else str(x))
                for x in data if x is not None)
            mm = re.search(r"MESSAGES\s+(\d+)", text)
            mu = re.search(r"UNSEEN\s+(\d+)", text)
            mn = re.search(r"UIDNEXT\s+(\d+)", text)
            if mm:
                row["messages"] = int(mm.group(1))
            if mu:
                row["unseen"] = int(mu.group(1))
            if mn:
                row["uidNext"] = int(mn.group(1))
                row["latestUid"] = int(mn.group(1)) - 1
        rows.append(row)
    return rows


def select_readonly(conn, folder):
    typ, data = conn.select(_quote(folder), readonly=True)
    if typ != "OK":
        raise MailError("IMAP SELECT failed for %s" % folder)
    return data


def search_uids(conn, folder, query=None):
    _ensure_folder(conn, folder)
    select_readonly(conn, folder)
    if query:
        q = str(query).strip()
        if len(q) > 200:
            q = q[:200]
        if q:
            typ, data = conn.uid("SEARCH", None, "TEXT", _quote(q))
        else:
            typ, data = conn.uid("SEARCH", None, "ALL")
    else:
        typ, data = conn.uid("SEARCH", None, "ALL")
    if typ != "OK":
        raise MailError("IMAP SEARCH failed")
    uids = []
    for chunk in data or []:
        if not chunk:
            continue
        for token in chunk.split():
            try:
                uids.append(int(token))
            except Exception:
                continue
    return sorted(set(uids))


def _decode_hdr(value):
    if value is None:
        return ""
    try:
        return str(email.header.make_header(email.header.decode_header(value)))
    except Exception:
        return str(value)


def _addresses(values):
    raw = []
    for value in values or []:
        if value:
            raw.append(_decode_hdr(value))
    out = []
    for name, addr in email.utils.getaddresses(raw):
        name = (name or "").strip()
        addr = (addr or "").strip()
        if name and addr:
            out.append("%s <%s>" % (name, addr))
        elif addr or name:
            out.append(addr or name)
    return out


def _iso_date(value):
    if not value:
        return ""
    try:
        return email.utils.parsedate_to_datetime(value).isoformat()
    except Exception:
        return str(value)


def _flags_from_meta(meta):
    if isinstance(meta, bytes):
        meta = meta.decode("utf-8", "replace")
    m = re.search(r"FLAGS \(([^)]*)\)", meta or "")
    if not m:
        return []
    return [part for part in m.group(1).split() if part]


def _parse_fetch(data):
    """Return (flags, payload_bytes) from an imaplib FETCH response."""
    flags = []
    payload = b""
    for item in data or []:
        if isinstance(item, tuple):
            meta, chunk = item[0], item[1]
            f = _flags_from_meta(meta)
            if f:
                flags = f
            if isinstance(chunk, bytes):
                payload = chunk
            elif isinstance(chunk, str):
                payload = chunk.encode("utf-8", "replace")
        elif isinstance(item, bytes):
            f = _flags_from_meta(item)
            if f:
                flags = f
    return flags, payload


def _header_summary(raw):
    msg = email.message_from_bytes(raw or b"")
    message_id = (msg.get("Message-ID") or "").strip()
    if message_id.startswith("<") and message_id.endswith(">"):
        message_id = message_id[1:-1]
    return {
        "subject": _decode_hdr(msg.get("Subject") or ""),
        "from": (_addresses(msg.get_all("From") or []) or [""])[0],
        "to": _addresses(msg.get_all("To") or []),
        "cc": _addresses(msg.get_all("Cc") or []),
        "date": _iso_date(msg.get("Date")),
        "dateRaw": msg.get("Date") or "",
        "messageId": message_id,
    }


def list_messages(conn, folder, limit=DEFAULT_LIST_LIMIT, before_uid=None, query=None):
    folder = _ensure_folder(conn, folder)
    try:
        limit = int(limit)
    except Exception:
        limit = DEFAULT_LIST_LIMIT
    limit = max(1, min(MAX_LIST_LIMIT, limit))
    if before_uid in ("", None):
        before_uid = None
    else:
        try:
            before_uid = int(before_uid)
        except Exception:
            raise MailInputError("before_uid must be an integer")
    uids = search_uids(conn, folder, query)
    total = len(uids)
    if before_uid is not None:
        uids = [u for u in uids if u < before_uid]
    selected = uids[-limit:]
    selected.reverse()
    messages = []
    for uid in selected:
        typ, data = conn.uid(
            "FETCH", str(uid),
            "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM TO CC SUBJECT DATE MESSAGE-ID)])")
        if typ != "OK":
            continue
        flags, raw = _parse_fetch(data)
        if not raw:
            continue
        item = _header_summary(raw)
        item["uid"] = uid
        item["folder"] = folder
        item["flags"] = flags
        item["unseen"] = not any(f.lower() == "\\seen" for f in flags)
        item["saveId"] = save_id_for(item.get("messageId"), folder, uid)
        messages.append(item)
    return {
        "folder": folder,
        "total": total,
        "returned": len(messages),
        "beforeUid": min(selected) if selected else None,
        "messages": messages,
    }


class _HTMLText(HTMLParser):
    BLOCKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
              "blockquote", "pre", "table", "section", "article", "header", "footer"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag == "br":
            self.parts.append("\n")
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _html_to_text(markup):
    parser = _HTMLText()
    try:
        parser.feed(markup or "")
        parser.close()
    except Exception:
        return re.sub(r"<[^>]+>", " ", markup or "")
    text = "".join(parser.parts)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return html.unescape(text).strip()


def _decode_part(part, payload):
    charset = (part.get_content_charset() or "utf-8").strip().lower()
    if charset in ("unknown-8bit", "x-unknown", "default"):
        charset = "utf-8"
    try:
        return payload.decode(charset, "replace")
    except (LookupError, UnicodeError):
        try:
            return payload.decode("utf-8", "replace")
        except Exception:
            return payload.decode("latin-1", "replace")


def _sanitize_html(markup):
    """Remove active content before an HTML mail is shown in a sandboxed frame."""
    markup = re.sub(r"<!--.*?-->", "", markup or "", flags=re.S)
    for tag in ("script", "iframe", "object", "embed", "applet", "form",
                "template", "noscript"):
        markup = re.sub(r"<\s*%s\b[^>]*>.*?<\s*/\s*%s\s*>" % (tag, tag),
                        "", markup, flags=re.I | re.S)
    markup = re.sub(r"<\s*(meta|link|base|input|button|select|textarea|frame|frameset)\b[^>]*>",
                    "", markup, flags=re.I)
    markup = re.sub(r"<\s*/?\s*(html|head|body)\b[^>]*>", "", markup, flags=re.I)
    markup = re.sub(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", markup, flags=re.I)
    markup = re.sub(r"((?:href|src|srcset|background)\s*=\s*[\"'])\s*javascript:[^\"']*([\"'])",
                    r"\1#\2", markup, flags=re.I)
    markup = re.sub(r"<img\b(?![^>]*\breferrerpolicy=)",
                    '<img referrerpolicy="no-referrer"', markup, flags=re.I)
    return markup


def _body_and_attachments(msg):
    text_parts, html_parts, attachments, inline_images = [], [], [], []
    for idx, part in enumerate(msg.walk()):
        if part.is_multipart():
            continue
        ctype = (part.get_content_type() or "application/octet-stream").lower()
        disp = (part.get_content_disposition() or "").lower()
        filename = part.get_filename()
        payload = part.get_payload(decode=True)
        if payload is None:
            raw = part.get_payload()
            payload = raw.encode("utf-8", "replace") if isinstance(raw, str) else b""
        cid = (part.get("Content-ID") or "").strip()
        if cid.startswith("<") and cid.endswith(">"):
            cid = cid[1:-1]
        if ctype.startswith("image/") and disp != "attachment":
            inline_images.append({
                "part": idx,
                "cid": cid,
                "contentType": ctype,
                "filename": _decode_hdr(filename) if filename else "",
                "bytes": len(payload),
            })
            continue
        if filename or disp == "attachment":
            attachments.append({
                "part": idx,
                "filename": _decode_hdr(filename) if filename else "attachment",
                "contentType": ctype,
                "bytes": len(payload),
            })
            continue
        if ctype == "text/plain":
            text_parts.append(_decode_part(part, payload))
        elif ctype == "text/html":
            html_parts.append(_decode_part(part, payload))
        elif disp != "inline":
            attachments.append({
                "part": idx,
                "filename": _decode_hdr(filename) if filename else ctype,
                "contentType": ctype,
                "bytes": len(payload),
            })
    return ("\n\n".join(text_parts), "\n\n".join(html_parts), attachments, inline_images)


def save_id_for(message_id, folder, uid):
    basis = (message_id or ("%s:%s" % (folder, uid)))
    return "mail/" + hashlib.sha1(basis.encode("utf-8", "replace")).hexdigest()[:16]


def get_message(conn, folder, uid):
    try:
        uid = int(uid)
    except Exception:
        raise MailInputError("uid must be an integer")
    folder = _ensure_folder(conn, folder)
    select_readonly(conn, folder)
    typ, data = conn.uid("FETCH", str(uid), "(FLAGS BODY.PEEK[])")
    if typ != "OK":
        raise MailError("IMAP FETCH failed")
    flags, raw = _parse_fetch(data)
    if not raw:
        raise MailError("Message %s was not found in %s" % (uid, folder), status=404,
                        code="MAIL_NOT_FOUND")
    msg = email.message_from_bytes(raw)
    summary = _header_summary(raw)
    text_body, html_body, attachments, inline_images = _body_and_attachments(msg)
    if text_body:
        body = text_body
    elif html_body:
        body = _html_to_text(html_body)
    else:
        body = ""
    if html_body:
        for img in inline_images:
            if img.get("cid"):
                url = "/mail-api/part?folder=%s&uid=%s&part=%s" % (
                    quote(folder, safe=""), uid, img["part"])
                html_body = re.sub(r"(?i)cid:" + re.escape(img["cid"]), url, html_body)
        html_body = _sanitize_html(html_body)
        if len(html_body) > 600000:
            html_body = html_body[:600000]
    truncated = len(body) > MAX_BODY_CHARS
    if truncated:
        body = body[:MAX_BODY_CHARS]
    message_id = summary.get("messageId") or ""
    save_id = save_id_for(message_id, folder, uid)
    refs = msg.get("References") or ""
    return {
        "uid": uid,
        "folder": folder,
        "subject": summary["subject"],
        "from": summary["from"],
        "to": summary["to"],
        "cc": summary["cc"],
        "date": summary["date"],
        "dateRaw": summary["dateRaw"],
        "messageId": message_id,
        "replyTo": (_addresses(msg.get_all("Reply-To") or []) or [""])[0],
        "inReplyTo": (msg.get("In-Reply-To") or "").strip(),
        "references": refs.split() if refs else [],
        "flags": flags,
        "unseen": not any(f.lower() == "\\seen" for f in flags),
        "bodyText": body,
        "bodyHtml": html_body or "",
        "bodyTruncated": truncated,
        "bodyChars": len(body),
        "attachments": attachments,
        "inlineImages": inline_images,
        "sizeBytes": len(raw),
        "saveId": save_id,
    }


def _fetch_part(conn, folder, uid, part_index):
    try:
        uid = int(uid)
        idx = int(part_index)
    except Exception:
        raise MailInputError("uid and part must be integers")
    folder = _ensure_folder(conn, folder)
    select_readonly(conn, folder)
    typ, data = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
    if typ != "OK":
        raise MailError("IMAP FETCH failed")
    flags, raw = _parse_fetch(data)
    if not raw:
        raise MailError("Message %s was not found in %s" % (uid, folder),
                        status=404, code="MAIL_NOT_FOUND")
    msg = email.message_from_bytes(raw)
    parts = list(msg.walk())
    if idx < 0 or idx >= len(parts) or parts[idx].is_multipart():
        raise MailError("Part not found", status=404, code="MAIL_NOT_FOUND")
    return parts[idx]


def get_message_part(conn, folder, uid, part_index):
    """Return the decoded bytes and content type of an inline image part."""
    part = _fetch_part(conn, folder, uid, part_index)
    ctype = (part.get_content_type() or "").lower()
    if not ctype.startswith("image/"):
        raise MailError("Only image parts can be displayed", status=404,
                        code="MAIL_NOT_FOUND")
    payload = part.get_payload(decode=True) or b""
    return payload, ctype


_ACTIVE_TYPES = {
    "text/html", "application/xhtml+xml", "image/svg+xml", "text/xml",
    "application/xml", "application/javascript", "text/javascript",
    "application/x-javascript", "text/xsl",
}


def get_attachment_part(conn, folder, uid, part_index):
    """Return (bytes, content_type, filename, disposition) for an attachment."""
    part = _fetch_part(conn, folder, uid, part_index)
    ctype = (part.get_content_type() or "application/octet-stream").lower()
    disp = (part.get_content_disposition() or "").lower()
    filename = part.get_filename()
    # A message body text part is not an attachment.
    if not filename and disp != "attachment" and ctype in ("text/plain", "text/html"):
        raise MailError("Not an attachment", status=404, code="MAIL_NOT_FOUND")
    payload = part.get_payload(decode=True)
    if payload is None:
        raw = part.get_payload()
        payload = raw.encode("utf-8", "replace") if isinstance(raw, str) else b""
    filename = _decode_hdr(filename) if filename else {
        "application/pdf": "attachment.pdf",
        "image/png": "attachment.png",
        "image/jpeg": "attachment.jpg",
    }.get(ctype, "attachment")
    disposition = "attachment" if ctype in _ACTIVE_TYPES else "inline"
    return payload, ctype, filename, disposition
