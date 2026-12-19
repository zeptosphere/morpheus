"""Independent statistics storage for OBSERVATION-01.

Statistics records are separate from versioned entity documents: the same backend
family as entity storage is used, but the entity document store is never touched.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import uuid
from pathlib import Path
from urllib.parse import quote

logger = logging.getLogger("morpheus.observation")


class StatisticsStore:
    def load(self, entity_id):
        raise NotImplementedError

    def save(self, entity_id, record):
        raise NotImplementedError

    def exists(self, entity_id):
        return self.load(entity_id) is not None

    def records(self):
        """Return all statistics records keyed by entity id."""
        raise NotImplementedError

    def flush(self):
        return None

    def close(self):
        return None


class FileStatisticsStore(StatisticsStore):
    """One JSON file per entity under <storage_path>/statistics."""

    def __init__(self, storage_path):
        self.base = Path(storage_path) / "statistics"

    def _path(self, entity_id):
        return self.base / ("%s.json" % quote(entity_id, safe=""))

    def load(self, entity_id):
        path = self._path(entity_id)
        if not path.exists():
            return None
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else None
        except Exception as exc:
            logger.warning("observation: unreadable statistics file %s: %s", path, exc)
            return None

    def records(self):
        result = {}
        if not self.base.exists():
            return result
        for path in sorted(self.base.glob("*.json")):
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                if not isinstance(data, dict):
                    continue
                entity_id = data.get("@id")
                if not isinstance(entity_id, str) or not entity_id:
                    from urllib.parse import unquote
                    entity_id = unquote(path.stem)
                result[entity_id] = data
            except Exception as exc:
                logger.warning("observation: unreadable statistics file %s: %s", path, exc)
        return result

    def save(self, entity_id, record):
        self.base.mkdir(parents=True, exist_ok=True)
        path = self._path(entity_id)
        tmp = path.with_name("%s.%d.%s.tmp" % (path.name, os.getpid(), uuid.uuid4().hex[:8]))
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(record, fh, indent=2, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                with contextlib.suppress(OSError):
                    tmp.unlink()


class MongoStatisticsStore(StatisticsStore):
    """Statistics in a separate Mongo collection beside existing entity storage."""

    def __init__(self, db, collection_name="entity_statistics"):
        self.collection = db[collection_name]

    def load(self, entity_id):
        data = self.collection.find_one({"_id": entity_id})
        if not data:
            return None
        data.pop("_id", None)
        return data

    def save(self, entity_id, record):
        doc = dict(record)
        doc["_id"] = entity_id
        self.collection.replace_one({"_id": entity_id}, doc, upsert=True)

    def exists(self, entity_id):
        return self.collection.find_one({"_id": entity_id}, {"_id": 1}) is not None

    def records(self):
        result = {}
        for data in self.collection.find({}):
            data = dict(data)
            data.pop("_id", None)
            entity_id = data.get("@id")
            if isinstance(entity_id, str) and entity_id:
                result[entity_id] = data
        return result


def build_statistics_store(config, storage):
    backend = config["storage"]["backend"]
    if backend == "auto":
        backend = "mongo" if hasattr(storage, "db") else "file"
    if backend == "mongo":
        if hasattr(storage, "db"):
            return MongoStatisticsStore(storage.db)
        from pymongo import MongoClient
        from ..config import Config
        raise ObservationStoreError("observation.storage.backend is 'mongo' but entity storage has no Mongo database")
    # file backend uses the same storage path as entity storage
    path = getattr(storage, "base_path", None)
    if path is None:
        raise ObservationStoreError("the file statistics store needs FileStoragePlugin storage")
    return FileStatisticsStore(str(path))


class ObservationStoreError(RuntimeError):
    pass
