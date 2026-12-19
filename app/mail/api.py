"""Read-only mail API routes for the /mail/ app."""
from __future__ import annotations

import json
import os

from flask import Blueprint, jsonify, request

from .imap import (
    DEFAULT_LIST_LIMIT, MailError, get_message, is_configured, list_folders,
    list_messages, mail_session, mail_settings,
)


def create_mail_api(config, writes):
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
                return jsonify(list_messages(conn, folder, limit=limit,
                                             before_uid=before, query=query)), 200
        except MailError as exc:
            return _error(exc)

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
