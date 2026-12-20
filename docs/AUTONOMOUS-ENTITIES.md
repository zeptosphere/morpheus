# Autonomous entities experiment — 20 December 2026

`examples/autonomous_entities.py` was run live across m1 and m2: DemoSensor and
DemoAlarm on m1, DemoMonitor on m2. No client process remained running after `start`
and `arm`; the two servers' schedulers drove the whole sequence.

## Identities

- DemoSensor `urn:uuid:fcd699c0-4f8b-49a9-a55b-01a59e684775` (m1)
- DemoAlarm `urn:uuid:d30dbe0c-6738-44bd-a2cf-cfe459d54d2b` (m1)
- DemoMonitor `urn:uuid:2dbd451e-c4a3-419e-a953-8772dd1fd062` (m2)

## Required server configuration

- m2 `sym.routes`: sensor and alarm → m1 server id (`280de09d-…`).
- m2 peer m1 `outbound`: targets sensor/alarm; hooks include `raiseAlarm`.
- m1 peer m2 `inbound`: targets sensor/alarm; hooks include `raiseAlarm`.
- m2 `start_background: true` (the scheduler was disabled there previously).
- Backups: `m1/backups/config-before-autonomous-20261220.json`,
  `m2/backups/config-before-autonomous-20261220.json`.

## Result after 32 s (and still unchanged 6 s later)

- Sensor: `temperature: 28`, `samples: 5`, `complete: true`, `running: false`.
- Alarm: `raised: true`, `raises: 1`, `observedTemperature: 24`,
  `raisedAt: 2026-12-20T15:16:13.325788`.
- Monitor: `state: complete`, `observations: 8`, `lastTemperature: 24`,
  `alarmConfirmed: true`, `readFailures: 0`, `lastError: null`.

The Monitor stopped ticking once `state` became `complete`; observations remained 8.
No scheduler/hook errors appeared in either service journal.

## Panel (20 December 2026)

A live control panel is mounted on m1 at `https://m1.zeptosphere.org/autonomous/`
(source `~/Dropbox/zeptosphere/autonomous-panel/`, deployed to
`/srv/morpheus/m1/mounts/autonomous`). It polls the three objects each second while visible
and shows the Sensor → Monitor → Alarm flow. Controls: threshold (applied to both monitor
and alarm), Start demo (reset + arm + start), and Reset (idle, 18 °C; threshold preserved).

To let the m1 page read and reset the m2 Monitor, m1 got a static SYM route to the Monitor
(m1 route + outbound target; m2 inbound target). Backups:
`m1/backups/config-before-monitor-route-20261220.json`,
`m2/backups/config-before-monitor-route-20261220.json`,
`m1/backups/config-before-autonomous-panel-20261220.json`.

