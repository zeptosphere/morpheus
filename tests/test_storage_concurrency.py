"""Two writers, one object: the store must not lose either to the other's temporary file."""
import json
import pathlib
import threading

import pytest

from app.storage.file import FileStoragePlugin


@pytest.fixture()
def store(tmp_path):
    objects = tmp_path / "objects"
    objects.mkdir()
    return FileStoragePlugin(str(objects))


def test_concurrent_saves_of_the_same_object_never_collide(store):
    errors = []
    def writer(n):
        try:
            for i in range(40):
                store.save({"@id": "urn:test:contended", "n": n, "i": i})
        except Exception as exc:                      # noqa: BLE001 - the point is that nothing escapes
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == [], errors
    stored = store.load("urn:test:contended")
    assert stored["@id"] == "urn:test:contended"
    # and no temporary files were left behind
    leftovers = [p.name for p in pathlib.Path(store.objects_path).iterdir() if p.suffix == ".tmp"]
    assert leftovers == []
