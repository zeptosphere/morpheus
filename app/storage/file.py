from .plugin import StoragePlugin
from werkzeug.exceptions import BadRequest
from pathlib import Path
from urllib.parse import quote, unquote
import json
import logging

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
        tmp = path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, ensure_ascii=False)
        tmp.replace(path)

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
