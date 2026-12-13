from .plugin import StoragePlugin
from werkzeug.exceptions import BadRequest
from pathlib import Path
from urllib.parse import quote, unquote
import json
import logging
import contextlib
import os
import uuid

logger = logging.getLogger(__name__)


class FileStoragePlugin(StoragePlugin):
    """Objects as one JSON file each. `load` returns None when the object is absent,
    so that the file and mongo backends behave identically."""

    def __init__(self, base_path: str):
        self.base_path = Path(base_path)
        self.objects_path = self.base_path / "objects"
        self.objects_path.mkdir(parents=True, exist_ok=True)

    def _id_to_filename(self, id: str):
        return "%s.json" % quote(id, safe="")

    def _filename_to_id(self, filename: str):
        return unquote(filename[:-5]) if filename.endswith(".json") else filename

    def load(self, id: str):
        path = self.objects_path / self._id_to_filename(id)
        if not path.exists():
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def save(self, obj):
        if "@id" not in obj:
            raise BadRequest("Missing '@id'")
        path = self.objects_path / self._id_to_filename(obj["@id"])
        # One temporary file per write. A fixed "<name>.json.tmp" is shared by every writer of the same
        # object, so two writes landing together — a scheduled hook and a page, say — raced: one
        # renamed the file the other was still writing, and the loser failed with
        # "No such file or directory". The rename is what makes the write atomic; the name has to be
        # unique for it to be safe.
        tmp = path.with_name("%s.%d.%s.tmp" % (path.name, os.getpid(), uuid.uuid4().hex[:8]))
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(obj, fh, indent=2, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                with contextlib.suppress(OSError):
                    tmp.unlink()

    def delete(self, id: str):
        path = self.objects_path / self._id_to_filename(id)
        if path.exists():
            path.unlink()

    def exists(self, id: str):
        return (self.objects_path / self._id_to_filename(id)).exists()

    def list(self, filters=None):
        objs = []
        for f in self.objects_path.glob("*.json"):
            try:
                with open(f, encoding="utf-8") as fh:
                    o = json.load(fh)
            except Exception as exc:
                logger.warning("Unreadable object file %s: %s", f.name, exc)
                continue
            if filters and not all(o.get(k) == v for k, v in filters.items()):
                continue
            objs.append(o)
        return objs
