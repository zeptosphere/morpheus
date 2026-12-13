# CONFORMANCE — judging an implementation

The tests in `tests/` are the arbiter. They speak HTTP when `MORPHEUS_TARGET` is set, so they
judge any implementation, in any language, that behaves as `SPEC.md` says.

## What to start

Two instances, both **empty**, both with a dev key:

| | open space | guarded space |
|---|---|---|
| purpose | objects, hooks, slugs, migrations, media | the login gate |
| configuration | `auth_mode: none` | `auth_mode: password` |
| | `dev_api_key: dev-key-123` | `auth_password: a-long-password-for-the-test` |
| | `storage_backend: file` | `dev_api_key: dev-key-123` |
| | `start_background: false` | `start_background: false` |

## Then

```sh
MORPHEUS_TARGET=http://127.0.0.1:5011 \
MORPHEUS_GUARDED=http://127.0.0.1:5012 \
python -m pytest -q tests -m "not local"
```

Each test empties the space before it runs, by listing `/objects` with the key and deleting
what it finds. The implementation must therefore allow that listing and those deletions, and
must not refuse them for an object it created itself.

## What the run means

`58 passed, 10 skipped` against this code base, and 68 passed in-process. The ten skips are
the tests that reach into the application or the disk, and each names what it checks:

- `test_tick_fires_on_schedule`, `test_scheduler_survives_an_object_with_schedule_but_no_hook`
  — timers. Check by hand: an object with `schedule: {"every": "1s"}` gets `onTick` called,
  and one broken object does not stop the others.
- `test_backup_round_trip_into_an_empty_instance` and its two neighbours — the bundle format.
  Check by hand: `build_bundle` → `import_bundle` into an empty instance restores ids, links,
  schedules and access rules.
- `test_history_asks_the_source_and_caches`, `test_an_object_without_a_symbol_has_no_history`
  — price history and its cache. Check by hand: a second request inside the cache window does
  not go to the network.
- `test_an_expired_cookie_is_refused` — signs a cookie with the server's own key, which needs
  the key. Check by hand: a cookie past its expiry is refused.
- `test_a_static_app_is_mounted_under_its_prefix` — writes files into the package. Check by
  hand: `GET /<app>/` serves `index.html` and `GET /<app>/x.js` serves the asset, both
  `Cache-Control: no-store`.
- `test_history_refuses_an_unknown_range` — calls the history module directly. Check by hand:
  `GET /objects/<id>/history?range=since-1999` is refused `400`.

## What passing does not mean

The suite tests behaviour on the HTTP surface. It does not test throughput, the layout of the
storage document, the quality of the notes renderer, or that a backup is taken nightly. Those
are the requirements register's business, not the suite's.
