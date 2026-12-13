import logging
import time
import threading

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, storage, hook_engine, event_engine):
        self.storage = storage
        self.hook_engine = hook_engine
        self.event_engine = event_engine
        self.last_run = {}  # Stores last execution time for each object

    def start(self):
        threading.Thread(target=self._run_scheduler, daemon=True).start()

    def _run_scheduler(self):
        while True:
            now = time.time()
            for obj in self.storage.list():
                # One bad object must not take the scheduler down with it: an object
                # with a schedule but no onTick hook used to raise here and kill this
                # thread for the life of the process.
                try:
                    self._tick_object(obj, now)
                except Exception as exc:
                    logger.error("onTick for %s failed: %s", obj.get("@id"), exc)
                    self.last_run[obj.get("@id")] = now
            time.sleep(0.1)  # Small sleep to prevent tight loop CPU usage

    def _tick_object(self, obj, now):
        schedule = (obj.get("_private") or {}).get("schedule")
        if not schedule:
            return

        interval_sec = self._parse_interval(schedule.get("interval", "1s"))
        obj_id = obj["@id"]
        last_exec = self.last_run.get(obj_id, 0)
        if now - last_exec < interval_sec:
            return

        result = self.hook_engine.execute_hook(
            obj, "onTick", {},
            self.storage.save, self.storage.load, self.storage.delete
        )
        self.last_run[obj_id] = now
        if isinstance(result, dict) and "trigger_event" in result:
            self.event_engine.publish(result["trigger_event"])
    
    def _parse_interval(self, interval_str):
        units = {'ms': 1/1000, 's': 1, 'm': 60, 'h': 3600}
        interval_str = str(interval_str).strip().lower()

        # Extract numeric and unit parts
        num_part = ''.join(c for c in interval_str if c.isdigit() or c == '.')
        unit_part = ''.join(c for c in interval_str if c.isalpha())

        if not num_part:
            return 1  # Default to 1 second if no number

        try:
            number = float(num_part)
        except ValueError:
            return 1  # Fallback to 1 second if badly formatted

        multiplier = units.get(unit_part, 1)  # Default to seconds if no unit

        return number * multiplier
