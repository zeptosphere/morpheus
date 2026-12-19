"""Read-only mail API routes for the /mail/ app."""
from __future__ import annotations

import json
import os

from flask import Blueprint, Response, jsonify, request

from .imap import (
    DEFAULT_LIST_LIMIT, MailError, get_attachment_part, get_message, get_message_part,
    is_configured, list_folders, list_messages, mail_session, mail_settings, poll_folders,
)
from .smtp import send_reply


def create_mail_api(config, writes, storage=None):
    bp = Blueprint("mail_api", __name__)

    def _error(exc):
        return jsonify({"msg": str(exc), "code": getattr(exc, "code", "MAIL_ERROR")}), \
            int(getattr(exc, "status", 502))

    @bp.route("/mail-api/status", methods=["GET"])
    @writes
    def mail_status():
        s = mail_settings(config)
        return jsonify({
            "configured": is_configured(config),
            "host": s["host"],
            "port": s["port"],
            "username": s["username"],
        }), 200

    @bp.route("/mail-api/set-password", methods=["POST"])
    @writes
    def mail_set_password():
        """Store the mail device password in the server config only.

        The value is never returned, logged or written into an object. It lives in
        the 640 morpheus config and in this process's memory.
        """
        data = request.get_json(silent=True) or {}
        password = data.get("password")
        if (not isinstance(password, str) or not password.strip()
                or len(password) > 512 or "\n" in password or "\r" in password):
            return jsonify({"msg": "A mail password is required", "code": "MAIL_INPUT"}), 400
        password = password.strip()
        path = getattr(config, "_config_path", None)
        if not path or not os.path.isfile(path):
            return jsonify({"msg": "Server configuration file is not available",
                            "code": "MAIL_CONFIG"}), 500
        try:
            with open(path, encoding="utf-8") as fh:
                raw = json.load(fh)
            raw["mail_password"] = password
            st = os.stat(path)
            tmp = "%s.tmp-%d" % (path, os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(raw, fh, indent=2)
            os.chmod(tmp, st.st_mode & 0o777)
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except PermissionError:
                pass
            os.replace(tmp, path)
        except Exception:
            return jsonify({"msg": "Could not store the mail password",
                            "code": "MAIL_CONFIG"}), 500
        config.mail_password = password
        return jsonify({"configured": True}), 200

    def _prefs_path():
        base = getattr(config, "storage_path", None)
        return os.path.join(base, "mail-preferences.json") if base else None

    def _clean_strings(value, limit, item_len=300):
        if not isinstance(value, list) or len(value) > limit:
            return None
        out = []
        for item in value:
            if not isinstance(item, str) or not item.strip() or len(item) > item_len:
                return None
            item = item.strip()
            if item not in out:
                out.append(item)
        return out

    def _read_prefs():
        prefs = {"visibleFolders": None, "hiddenMessages": [],
                 "messageCategories": ["visible"], "theme": "paper"}
        path = _prefs_path()
        if path and os.path.isfile(path):
            try:
                raw = json.load(open(path, encoding="utf-8"))
                if isinstance(raw, dict):
                    visible = raw.get("visibleFolders")
                    if isinstance(visible, list) and visible:
                        cleaned = _clean_strings(visible, 200, 200)
                        if cleaned:
                            prefs["visibleFolders"] = cleaned
                    hidden = raw.get("hiddenMessages")
                    if isinstance(hidden, list):
                        cleaned = _clean_strings(hidden, 5000)
                        if cleaned is not None:
                            prefs["hiddenMessages"] = cleaned
                    cats = raw.get("messageCategories")
                    if isinstance(cats, list):
                        cleaned = _clean_strings(cats, 20, 40)
                        if cleaned:
                            prefs["messageCategories"] = cleaned
                    theme = raw.get("theme")
                    if isinstance(theme, str) and theme.strip() and len(theme.strip()) <= 40:
                        prefs["theme"] = theme.strip()
            except Exception:
                pass
        return prefs

    @bp.route("/mail-api/preferences", methods=["GET"])
    @writes
    def mail_preferences_get():
        return jsonify(_read_prefs()), 200

    @bp.route("/mail-api/preferences", methods=["PUT"])
    @writes
    def mail_preferences_put():
        data = request.get_json(silent=True) or {}
        prefs = _read_prefs()
        if "visibleFolders" in data:
            visible = data.get("visibleFolders")
            if visible is not None:
                if not isinstance(visible, list) or not visible or len(visible) > 200:
                    return jsonify({"msg": "Select at least one folder", "code": "MAIL_INPUT"}), 400
                cleaned = _clean_strings(visible, 200, 200)
                if cleaned is None or not cleaned:
                    return jsonify({"msg": "Invalid folder name", "code": "MAIL_INPUT"}), 400
                visible = cleaned
            prefs["visibleFolders"] = visible
        if "hiddenMessages" in data:
            hidden = data.get("hiddenMessages")
            cleaned = [] if hidden in (None, []) else _clean_strings(hidden, 5000)
            if cleaned is None:
                return jsonify({"msg": "Invalid hidden message list", "code": "MAIL_INPUT"}), 400
            prefs["hiddenMessages"] = cleaned
        if "messageCategories" in data:
            cats = data.get("messageCategories")
            cleaned = _clean_strings(cats, 20, 40)
            if not cleaned:
                return jsonify({"msg": "Select at least one category", "code": "MAIL_INPUT"}), 400
            prefs["messageCategories"] = cleaned
        if "theme" in data:
            theme = data.get("theme")
            if not isinstance(theme, str) or not theme.strip() or len(theme.strip()) > 40:
                return jsonify({"msg": "Invalid theme", "code": "MAIL_INPUT"}), 400
            prefs["theme"] = theme.strip()
        path = _prefs_path()
        if not path:
            return jsonify({"msg": "No storage path configured", "code": "MAIL_CONFIG"}), 500
        try:
            tmp = "%s.tmp-%d" % (path, os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(prefs, fh, indent=2)
            os.chmod(tmp, 0o640)
            os.replace(tmp, path)
        except Exception:
            return jsonify({"msg": "Could not store folder preferences", "code": "MAIL_CONFIG"}), 500
        return jsonify(prefs), 200

    @bp.route("/mail-api/folders", methods=["GET"])
    @writes
    def mail_folders():
        try:
            with mail_session(config) as conn:
                return jsonify({"folders": list_folders(conn)}), 200
        except MailError as exc:
            return _error(exc)

    @bp.route("/mail-api/messages", methods=["GET"])
    @writes
    def mail_messages():
        folder = request.args.get("folder") or "INBOX"
        limit = request.args.get("limit", DEFAULT_LIST_LIMIT)
        before = request.args.get("before_uid")
        query = request.args.get("q") or ""
        try:
            with mail_session(config) as conn:
                result = list_messages(conn, folder, limit=limit,
                                       before_uid=before, query=query)
        except MailError as exc:
            return _error(exc)
        for item in result.get("messages", []):
            saved = False
            if storage is not None:
                try:
                    saved = storage.load(item.get("saveId")) is not None
                except Exception:
                    saved = False
            item["saved"] = saved
        return jsonify(result), 200

    @bp.route("/mail-api/poll", methods=["GET"])
    @writes
    def mail_poll():
        raw = request.args.get("folders") or request.args.get("folder") or "INBOX"
        folders = []
        for item in raw.split(","):
            item = item.strip()
            if item and item not in folders:
                folders.append(item)
        if not folders or len(folders) > 25:
            return jsonify({"msg": "Provide 1 to 25 folders", "code": "MAIL_INPUT"}), 400
        try:
            with mail_session(config) as conn:
                return jsonify({"folders": poll_folders(conn, folders)}), 200
        except MailError as exc:
            return _error(exc)

    @bp.route("/mail-api/send", methods=["POST"])
    @writes
    def mail_send():
        data = request.get_json(silent=True) or {}
        try:
            result = send_reply(
                config,
                data.get("to", ""), data.get("subject", ""), data.get("body", ""),
                cc=data.get("cc", "") or "",
                in_reply_to=data.get("inReplyTo", "") or "",
                references=data.get("references") or [],
                attachments=data.get("attachments") or [],
            )
        except MailError as exc:
            return _error(exc)
        return jsonify(result), 200

    @bp.route("/mail-api/part", methods=["GET"])
    @writes
    def mail_part():
        folder = request.args.get("folder") or "INBOX"
        uid = request.args.get("uid")
        part = request.args.get("part")
        if uid is None or part is None:
            return jsonify({"msg": "uid and part are required", "code": "MAIL_INPUT"}), 400
        try:
            with mail_session(config) as conn:
                payload, ctype = get_message_part(conn, folder, uid, part)
        except MailError as exc:
            return _error(exc)
        resp = Response(payload, mimetype=ctype)
        resp.headers["Cache-Control"] = "private, max-age=60"
        resp.headers["Content-Disposition"] = "inline"
        return resp

    @bp.route("/mail-api/attachment", methods=["GET"])
    @writes
    def mail_attachment():
        folder = request.args.get("folder") or "INBOX"
        uid = request.args.get("uid")
        part = request.args.get("part")
        if uid is None or part is None:
            return jsonify({"msg": "uid and part are required", "code": "MAIL_INPUT"}), 400
        try:
            with mail_session(config) as conn:
                payload, ctype, filename, disposition = get_attachment_part(
                    conn, folder, uid, part)
        except MailError as exc:
            return _error(exc)
        safe_name = filename.replace("\\", "_").replace('"', "_").replace("\r", "").replace("\n", "")
        resp = Response(payload, mimetype=ctype)
        resp.headers["Content-Disposition"] = '%s; filename="%s"' % (disposition, safe_name)
        resp.headers["Content-Type"] = ctype
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "private, max-age=60"
        return resp

    @bp.route("/mail-api/message", methods=["GET"])
    @writes
    def mail_message():
        folder = request.args.get("folder") or "INBOX"
        uid = request.args.get("uid")
        if uid is None:
            return jsonify({"msg": "uid is required", "code": "MAIL_INPUT"}), 400
        try:
            with mail_session(config) as conn:
                return jsonify(get_message(conn, folder, uid)), 200
        except MailError as exc:
            return _error(exc)

    return bp
