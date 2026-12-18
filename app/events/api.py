from flask import Blueprint, request, jsonify

from ..sym.context import bind as bind_sym_context


def create_events_api(event_engine, auth, request_context=None):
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
        if request_context is not None:
            ctx = request_context()
            with bind_sym_context(ctx):
                event_engine.publish(event)
        else:
            event_engine.publish(event)
        return {"status": "accepted", "event": event}

    return bp
