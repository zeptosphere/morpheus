from flask import Blueprint, request, jsonify


def create_events_api(event_engine, auth):
    """POST /events — accept an event and fan it out to subscribers.

    Protected by the same authentication as every other write path.
    """
    bp = Blueprint("events_api", __name__)

    @bp.route("/events", methods=["POST"])
    @auth
    def inject_event():
        event = request.get_json(force=True, silent=True) or {}
        if "eventType" not in event:
            return jsonify({"msg": "Missing 'eventType' in event"}), 400
        event_engine.publish(event)
        return {"status": "accepted", "event": event}

    return bp
