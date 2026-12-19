"""Bounded read-only projection API for the Horizon calendar app."""
from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Blueprint, jsonify, request

from .. import access
from .projection import parse_date, project
from .extract import ExtractionError, build_entities, extract_with_llm, normalize_images
from .photos import apply_event_photo, apply_journey_photo

TYPES = ("CalendarEvent", "Journey", "Possibility", "Place", "Person", "CalendarProfile")


def create_horizon_api(storage, writes, request_context, llm=None, validator=None, observation=None, photo_dir=None):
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

    def _now_iso():
        return datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z")

    @bp.route("/horizon-api/from-email", methods=["POST"])
    @writes
    def horizon_from_email():
        """Extract meeting/trip details from a mail message and create Horizon entities.

        The model only proposes JSON; every field is validated here and IDs, types,
        provenance and writes are owned by this endpoint.
        """
        data = request.get_json(silent=True) or {}
        subject = str(data.get("subject") or "").strip()[:500]
        body = str(data.get("body") or "")
        if not subject and not body.strip():
            return jsonify({"msg": "subject or body is required", "code": "HORIZON_INPUT"}), 400
        if body and len(body) > 16000:
            body = body[:16000]
        sender = str(data.get("from") or "").strip()[:300]
        message_id = str(data.get("messageId") or "").strip()[:500]
        received = str(data.get("receivedAt") or "").strip()[:80]
        if llm is None:
            return jsonify({"msg": "LLM is not configured on the server", "code": "HORIZON_LLM"}), 503
        ctx = request_context()
        actor = ctx.actor
        if ctx.admin and actor in (None, "apps/horizon", "apps/mail"):
            actor = "owner"

        def objs(typ):
            try:
                return [o for o in storage.list({"@type": typ})
                        if isinstance(o, dict) and access.visible(o, actor)]
            except Exception:
                return []

        profiles = objs("CalendarProfile")
        home_tz = "Europe/Paris"
        if profiles and isinstance(profiles[0].get("homeTimeZone"), str) and profiles[0]["homeTimeZone"]:
            home_tz = profiles[0]["homeTimeZone"]
        try:
            ZoneInfo(home_tz)
        except (ZoneInfoNotFoundError, ValueError):
            home_tz = "Europe/Paris"
        now_local = datetime.datetime.now(ZoneInfo(home_tz)).strftime("%Y-%m-%d %H:%M %Z (%A)")
        email = {"subject": subject, "body": body, "from": sender,
                 "messageId": message_id, "receivedAt": received}
        images, image_warnings = normalize_images(data.get("images") or [])
        try:
            if images:
                extraction, usage = extract_with_llm(llm, email, now_local, home_tz, images=images)
            else:
                extraction, usage = extract_with_llm(llm, email, now_local, home_tz)
        except ExtractionError as exc:
            return jsonify({"msg": str(exc), "code": exc.code}), exc.status
        result = build_entities(extraction, objs("Place"), objs("Person"), objs("CalendarEvent"), email, objs("Journey"))
        if photo_dir:
            places_map = {p.get("@id"): p for p in objs("Place") if isinstance(p, dict) and p.get("@id")}
            journeys_map = {j.get("@id"): j for j in objs("Journey") if isinstance(j, dict) and j.get("@id")}
            for o in result["objects"]:
                if o.get("@type") == "Place" and o.get("@id"):
                    places_map[o["@id"]] = o
                elif o.get("@type") == "Journey" and o.get("@id"):
                    journeys_map[o["@id"]] = o
            for o in result["objects"]:
                if o.get("@type") == "CalendarEvent":
                    try:
                        apply_event_photo(o, places_map, journeys_map, photo_dir)
                    except Exception:
                        pass
                elif o.get("@type") == "Journey":
                    try:
                        apply_journey_photo(o, places_map, photo_dir)
                    except Exception:
                        pass
        if not result["objects"] and not result["skipped"] and not (result["journey"] or {}).get("reused"):
            return jsonify({"msg": "No new calendar details were created", "code": "HORIZON_NO_DETAILS"}), 422
        for obj in result["objects"]:
            try:
                if validator is not None:
                    validator.validate(obj)
            except Exception as exc:
                return jsonify({"msg": "The extracted details did not pass validation: %s" % str(exc)[:200],
                                "code": "HORIZON_EXTRACTION"}), 422
        now = _now_iso()
        for obj in result["objects"]:
            obj["version"] = 1
            obj["lastModified"] = now
            storage.save(obj)
            if observation is not None:
                try:
                    observation.record_operation("create", obj["@id"], ctx,
                                                 success=True, new=obj, entity=obj)
                except Exception:
                    pass
        return jsonify({
            "created": {
                "journey": result["journey"],
                "events": result["events"],
                "places": result["places"],
                "persons": result["persons"],
                "skipped": result["skipped"],
            },
            "usage": usage,
            "imagesUsed": len(images),
            "imageWarnings": image_warnings,
        }), (201 if result["objects"] else 200)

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
