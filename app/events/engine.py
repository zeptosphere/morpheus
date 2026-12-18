import json
import logging

from ..sym.context import get_context, make_context

logger = logging.getLogger(__name__)

class EventEngine:
    # A hook may emit a follow-up event; a chain is allowed this many hops so a
    # hook that always emits the same event stops instead of looping for ever.
    MAX_CASCADE = 4

    def __init__(self, storage, hook_engine, observer=None):
        self.storage = storage
        self.hook_engine = hook_engine
        self.observer = observer

    def _observe_event(self, subscriber, obj):
        if self.observer is None:
            return
        ctx = get_context()
        if ctx is None:
            ctx = make_context(principal="operator", source="internal",
                               observation_actor="internal",
                               actor_attribution="runtime-established")
        self.observer.record_operation("event", subscriber, ctx, success=True, entity=obj)

    def start(self):
        logger.info("Event engine started")

    def publish(self, event, depth=0):
        logger.info(f"[EVENT] Publishing event: {event}")
        event_type = event.get('eventType')
        if not event_type:
            logger.warning("[EVENT] Missing eventType in event, skipping.")
            return

        # only keep the actual payload—don't inject hook_engine into it
        payload = event.get('payload', {})

        for obj in self.storage.list():
            obj_id = obj.get('@id', '<no-id>')
            subs = obj.get('_private', {}).get('subscriptions', [])
            logger.info(f"[EVENT] Checking subscriptions for {obj_id}: {subs}")

            for sub in subs:
                # only structured (dict) subscriptions supported
                if not isinstance(sub, dict):
                    continue
                if sub.get('eventType') != event_type:
                    continue

                filter_ = sub.get('filter', {})
                match = all(payload.get(k) == v for k, v in filter_.items())
                logger.info(f"[EVENT] Filter for {obj_id}: {filter_}, Match: {match}")
                if not match:
                    continue

                hooks = obj.get('_private', {}).get('hooks', {})
                if 'onEvent' not in hooks:
                    logger.info(f"[EVENT] No onEvent hook for {obj_id}, skipping.")
                    continue

                logger.info(f"[EVENT] Triggering onEvent for {obj_id}")
                self._observe_event(obj_id, obj)
                try:
                    result = self.hook_engine.execute_hook(
                        obj,
                        'onEvent',
                        {'payload': payload, 'eventType': event_type},
                        self.storage.save,
                        self.storage.load,
                        self.storage.delete
                    )

                    logger.info(f"[EVENT] Raw onEvent hook result for {obj_id}: {result}")

                    if not result:
                        logger.warning(f"[EVENT] onEvent hook for {obj_id} returned None")
                        continue

                    if isinstance(result, dict):
                        updated = result.get('updatedObject')
                        if not updated:
                            inner = result.get('result')
                            if isinstance(inner, dict):
                                updated = inner.get('updatedObject')

                        if updated:
                            self.storage.save(updated)
                            logger.info(f"[EVENT] Saved updated object from onEvent: {obj_id}")

                        trigger = result.get('trigger_event')
                        if isinstance(trigger, dict):
                            if depth < self.MAX_CASCADE:
                                logger.info("[EVENT] %s caused %s (hop %d)", obj_id, trigger.get('eventType'), depth + 1)
                                self.publish(trigger, depth + 1)
                            else:
                                logger.warning("[EVENT] cascade stopped at %d hops, dropping %s from %s",
                                               depth, trigger.get('eventType'), obj_id)

                except Exception as e:
                    logger.error(f"[EVENT] Error executing 'onEvent' for {obj_id}: {e}")

    def inject_event(self, event_data):
        logger.info(f"Injected event: {event_data}")
        self._process_event(event_data)

    def _process_event(self, event_data):
        event_type = event_data.get('eventType')
        # again, just use the raw payload
        payload = event_data.get('payload', {})

        for obj in self.storage.list():
            obj_id = obj.get('@id', '<no-id>')
            subscriptions = obj.get('_private', {}).get('subscriptions', [])

            for sub in subscriptions:
                # only structured subscriptions supported
                if not isinstance(sub, dict):
                    continue
                if sub.get('eventType') != event_type:
                    continue

                filter_ = sub.get('filter', {})
                match = all(payload.get(k) == v for k, v in filter_.items())
                logger.debug(f"[PROCESS] Checking subscription for {obj_id} with filter {filter_}: Match={match}")
                if not match:
                    continue

                hooks = obj.get('_private', {}).get('hooks', {})
                if 'onEvent' not in hooks:
                    logger.debug(f"[PROCESS] No onEvent hook for {obj_id}, skipping.")
                    continue

                logger.info(f"[PROCESS] Triggering onEvent for {obj_id}")
                self._observe_event(obj_id, obj)
                try:
                    result = self.hook_engine.execute_hook(
                        obj,
                        'onEvent',
                        {'payload': payload, 'eventType': event_type},
                        self.storage.save,
                        self.storage.load,
                        self.storage.delete
                    )

                    logger.debug(f"[PROCESS] Raw onEvent hook result for {obj_id}: {result}")

                    if isinstance(result, dict):
                        updated = result.get('updatedObject')
                        if not updated:
                            inner = result.get('result')
                            if isinstance(inner, dict):
                                updated = inner.get('updatedObject')

                        if updated:
                            self.storage.save(updated)
                            logger.info(f"[PROCESS] Saved updated object from onEvent: {obj_id}")

                except Exception as e:
                    logger.error(f"[PROCESS] Error executing 'onEvent' for {obj_id}: {e}")
