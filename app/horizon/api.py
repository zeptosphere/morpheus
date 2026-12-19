"""Bounded read-only projection API for the Horizon calendar app."""
from __future__ import annotations

import datetime

from flask import Blueprint, jsonify, request

from .. import access
from .projection import parse_date, project

TYPES = ("CalendarEvent", "Journey", "Possibility", "Place", "Person", "CalendarProfile")


def create_horizon_api(storage, writes, request_context):
    bp = Blueprint("horizon_api", __name__)

    def _objects_of_type(typ, actor):
        try:
            rows = storage.list({"@type": typ})
        except Exception:
            rows = []
        return [o for o in rows if isinstance(o, dict) and access.visible(o, actor)]

    @bp.route("/horizon-api/projection", methods=["GET"])
    @writes
    def horizon_projection():
        try:
            from_date = parse_date(request.args.get("from"), "from")
            to_date = parse_date(request.args.get("to"), "to")
        except ValueError as exc:
            return jsonify({"msg": str(exc), "code": "HORIZON_INPUT"}), 400
        if to_date < from_date:
            return jsonify({"msg": "to must not be before from", "code": "HORIZON_INPUT"}), 400
        if (to_date - from_date).days > 4000:
            return jsonify({"msg": "window is too large", "code": "HORIZON_INPUT"}), 400
        tz = (request.args.get("tz") or "Europe/Paris").strip()
        ctx = request_context()
        actor = ctx.actor
        if ctx.admin and actor in (None, "apps/horizon"):
            actor = "owner"
        try:
            events = _objects_of_type("CalendarEvent", actor)
            journeys = _objects_of_type("Journey", actor)
            possibilities = _objects_of_type("Possibility", actor)
            places_raw = _objects_of_type("Place", actor)
            persons_raw = _objects_of_type("Person", actor)
            profiles = _objects_of_type("CalendarProfile", actor)
            # Resolve only references that are actually used and are visible. An ACL-
            # restricted reference is omitted rather than leaked through the projection.
            wanted = set()
            for o in events + journeys + possibilities:
                for key in ("place",):
                    if isinstance(o.get(key), str) and o[key]:
                        wanted.add(o[key])
                for key in ("participants", "destinations"):
                    if isinstance(o.get(key), list):
                        wanted.update(x for x in o[key] if isinstance(x, str) and x)
            places = {p["@id"]: p for p in places_raw
                      if isinstance(p.get("@id"), str) and p["@id"] in wanted}
            persons = {p["@id"]: p for p in persons_raw
                       if isinstance(p.get("@id"), str) and p["@id"] in wanted}
            payload = project(events, journeys, possibilities, places, persons,
                              profiles[0] if profiles else None, from_date, to_date, tz)
        except ValueError as exc:
            return jsonify({"msg": str(exc), "code": "HORIZON_INPUT"}), 400
        payload["generatedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z")
        return jsonify(payload), 200

    @bp.route("/horizon-api/demo/reset", methods=["POST"])
    @writes
    def horizon_demo_reset():
        """Remove only the fictional demo scenario; personal Horizon data is untouched."""
        deleted = 0
        for typ in TYPES:
            try:
                rows = storage.list({"@type": typ})
            except Exception:
                rows = []
            for obj in rows:
                oid = obj.get("@id") if isinstance(obj, dict) else None
                if (isinstance(oid, str) and oid.startswith("horizon/demo/")
                        and obj.get("demo") is True):
                    try:
                        storage.delete(oid)
                        deleted += 1
                    except Exception:
                        pass
        return jsonify({"deleted": deleted}), 200

    return bp
