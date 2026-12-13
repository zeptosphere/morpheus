"""Storage backends. One interface, chosen by configuration."""
from .plugin import StoragePlugin


def build_storage(config):
    backend = (config.storage_backend or "file").lower()
    if backend == "file":
        from .file import FileStoragePlugin
        return FileStoragePlugin(config.storage_path)
    if backend == "mongo":
        if not config.mongo_uri:
            raise RuntimeError("storage_backend is 'mongo' but no mongo_uri/MONGO_URI is configured")
        from .mongo_storage import MongoStoragePlugin
        return MongoStoragePlugin(config.mongo_uri, config.mongo_db)
    raise ValueError("Unknown storage backend: %s" % backend)


__all__ = ["StoragePlugin", "build_storage"]
