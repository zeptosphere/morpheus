from jsonschema import validate
from pathlib import Path
import json
import logging

logger = logging.getLogger(__name__)

BASE_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["@context", "@id", "@type"],
    "properties": {
        "@context": {"oneOf": [{"type": "string"}, {"type": "object"}, {"type": "array"}]},
        "@id": {"type": "string"},
        "@type": {"type": "string"},
        "version": {"type": "integer"},
        "lastModified": {"type": "string"},
        "_private": {"type": "object"},
    },
    "additionalProperties": True,
}


class SchemaValidator:
    """Validates every object against the base schema, and against <type>.json when it exists.

    With strict=False (the default) a missing type schema falls back to the base schema and says so.
    With strict=True an unknown @type is rejected — a typo must not silently disable checking.
    """

    def __init__(self, schema_path: str, strict: bool = False):
        self.schema_path = Path(schema_path) if schema_path else None
        self.strict = strict
        self.cache = {"__base__": BASE_SCHEMA}

    def load_schema(self, type_name: str):
        key = type_name.lower()
        if key in self.cache:
            return self.cache[key]
        if self.schema_path is None:
            if self.strict:
                raise ValueError("No schema_path configured and strict schemas are on")
            return BASE_SCHEMA
        path = self.schema_path / ("%s.json" % key)
        if not path.exists():
            if self.strict:
                raise ValueError("No schema for @type '%s' (%s missing)" % (type_name, path))
            logger.debug("No schema for @type '%s' — using the base schema", type_name)
            self.cache[key] = BASE_SCHEMA
            return BASE_SCHEMA
        with open(path, encoding="utf-8") as fh:
            schema = json.load(fh)
        self.cache[key] = schema
        return schema

    def validate(self, obj: dict):
        validate(instance=obj, schema=BASE_SCHEMA)
        validate(instance=obj, schema=self.load_schema(obj.get("@type", "")))
