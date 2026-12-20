# Deploying Morpheus

**16 December 2026** · Experimental Python server · [Security policy](../SECURITY.md) · [API](API.md)

Choose a deployment according to who can reach the space and who can
install executable objects. The examples below assume one trusted operator
and a private, file-backed space. They leave the public website independent.

| Goal | Start here |
| --- | --- |
| Explore the API with disposable data | [Local evaluation](#local-evaluation) |
| Keep a private space on a Mac or Linux host | [Private instance](#private-instance) |
| Run two or three spaces on one machine | [Multiple instances](#multiple-instances) |
| Start automatically on a Linux VPS | [Linux service](#linux-service) |
| Connect from a laptop over an existing SSH connection | [Private remote access](#private-remote-access) |

**Keep the service private.** Python hooks run inside the server process.
Anyone allowed to supply executable hooks must be trusted with the privileges
of that process. The examples provide no isolation for untrusted authors.
Review [SECURITY.md](../SECURITY.md) before introducing real data.

## Local evaluation

Use macOS or Linux with Python 3, venv and pip. Python 3.12 was used for the
local checks. Both launchers use Unix file locking. Run from the repository
root, which contains `server.py` and `requirements.txt`.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

For a temporary development session, use the [README walkthrough](../README.md#run-morpheus-locally).
It uses Flask's development listener on loopback port 5010 and a demonstration
key. Use only disposable data there. The [Fieldbook example](DEVELOPER.md)
starts its own local server on port 5085.

## Private instance

The optional [space.py](../examples/deployment/space.py) launcher runs one
Waitress process per space. It binds to `127.0.0.1`, holds the same storage
lock as `server.py` and uses four HTTP threads. Threads can still overwrite
one another's edits. See [QA-06](QUALITY-ATTRIBUTES.md#qa-06--concurrent-updates--gap).

Install the extra dependency in the active environment. Version 3.0.2 is
the version exercised with this example. The main requirements file stays
unchanged.

```bash
python -m pip install waitress==3.0.2
space=examples/deployment/space.py
home="$HOME/.morpheus/5011"
python "$space" init "$home/config.json" --store "$home/data"
python "$space" serve "$home/config.json" --port 5011
```

Run `init` once. It creates a private configuration file and refuses to
replace an existing one. The file contains a generated API key, owner password
and session signing secret. Keep it outside the checkout and all mounted
directories. Protect the file and its backups as credentials.

Leave the process running. In another terminal, from the repository root,
verify that it answers and accepts its own key.

```bash
.venv/bin/python examples/deployment/space.py check "$HOME/.morpheus/5011/config.json" --port 5011
curl -sS -H 'Accept: application/json' -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5011/objects
```

Expect `ok`, `ready`, server metadata and a visible object count. The
second command should print **401** because it supplies no credential.
The check reads the collection and prints only its count. On a large space,
use the two health routes for routine polling and a known small record for
an authenticated smoke test.

For the owner interface, open [the local login](http://127.0.0.1:5011/login?next=/iris/).
Use the `auth_password` value from your private configuration. The owner
session can authorise writes. Scripts use `dev_api_key` as described in
[API access](API.md#access). Never paste either value into a shared document.

Stop with Ctrl+C. Restart using the same `serve` command and configuration.
Restarting with a different storage path can make an intact space look empty.

### Review before enabling activity

The generated profile sets `start_background` to false. Schedules and pending
work remain paused. Explicit hooks, lifecycle hooks, rendering and synchronous
events can still execute. Review imported definitions and pending tasks
before invoking them. To start the scheduler and work processor, stop the
instance, edit the configuration to set `"start_background": true`, then
restart. A due schedule can run immediately on startup.

| Setting | Effect in this profile |
| --- | --- |
| `storage_path` | Absolute directory containing `objects/`, media when present and the launcher lock. |
| `schema_path` | Defaults in this example to `schemas/` under the store. Supply reviewed type schemas separately. |
| `strict_schemas` | False permits types without a matching schema. Existing type schemas still apply. |
| `auth_mode`, `auth_password` | Development API key and a password gate for this single-operator installation. |
| `session_secret`, `session_days` | Unique signing secret and one-day owner sessions. A password change alone leaves signed sessions valid. |
| `cors_enabled`, `shell_private`, `debug` | All false. The private launcher refuses to start with any of these enabled. |
| `public_prefixes`, `mounts` | Empty. Bundled client routes are separate from configurable mounts. |

The standard [configuration loader](../app/config.py) applies defaults, JSON
and then recognised environment overrides. The private launcher refuses
`MORPHEUS_STORAGE`, `MORPHEUS_DEV_KEY`, `MONGO_URI`, `AUTH0_DOMAIN` and
`AUTH0_AUDIENCE` in its environment to prevent accidental profile changes.
Use a clean shell or service environment. The standard launcher accepts
these overrides and can select MongoDB when `MONGO_URI` is set.

## Multiple instances

Use one process, one configuration, one store and one set of credentials
per space. These port assignments are examples.

| Space | Loopback port | Linux service account | Linux state directory |
| --- | --- | --- | --- |
| Personal | 5011 | `morpheus-5011` | `/var/lib/morpheus-5011` |
| Experiments | 5012 | `morpheus-5012` | `/var/lib/morpheus-5012` |
| Integration tests | 5013 | `morpheus-5013` | `/var/lib/morpheus-5013` |

For a local rehearsal, repeat the private instance commands in separate
terminals, replacing every occurrence of 5011 with the new port. Generate
fresh configurations. Processes running under one user share that user's
filesystem permissions. Use separate service accounts on a shared host.

Each instance can hold a different object with the same ID. A client must
know which server to contact. There is no automatic federation, replication
or failover. Opening another port on the same store does not add capacity.
Multiple worker processes could also duplicate background activity.

Browser cookies are scoped by host and path. Ports alone do not separate
sessions. Use separate browser profiles for simultaneous owner logins to
different instances on the same hostname.

## Linux service

The optional [systemd template](../examples/deployment/morpheus@.service)
uses the port number as the instance name. These examples assume a Linux
host with systemd, `useradd`, `/usr/sbin/nologin` and an administrator
with sudo access. Adapt paths to the host before enabling a service.

### Prepare a trusted checkout

Place a clean copy of the selected revision at `/opt/morpheus`. Keep the
code and virtual environment under administrator control, readable but
unwritable by the service accounts. Do not copy a workstation's virtual
environment, credentials or live data into the checkout. As the account
responsible for installing that code, run the following there.

```bash
cd /opt/morpheus
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt waitress==3.0.2
sudo install -d -o root -g root -m 0755 /etc/morpheus
sudo install -m 0644 examples/deployment/morpheus@.service /etc/systemd/system/morpheus@.service
sudo systemctl daemon-reload
```

### Provision one space

The following is a first-install example for a new service account. If
the account or configuration exists, inspect it before proceeding. The
service account needs read access to its configuration. systemd creates
its writable state directory when the service starts.

```bash
cd /opt/morpheus
port=5011
account="morpheus-$port"
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$account"
sudo .venv/bin/python examples/deployment/space.py init "/etc/morpheus/$port.json" --store "/var/lib/$account"
sudo chown "root:$account" "/etc/morpheus/$port.json"
sudo chmod 0640 "/etc/morpheus/$port.json"
sudo systemd-analyze verify /etc/systemd/system/morpheus@.service
sudo systemctl enable --now "morpheus@$port.service"
sudo systemctl status "morpheus@$port.service" --no-pager
sudo -u "$account" .venv/bin/python examples/deployment/space.py check "/etc/morpheus/$port.json" --port "$port"
```

Repeat the provisioning block with `port=5012` or `port=5013` for additional
spaces. The unit uses a private temporary directory and a read-only system
filesystem with a writable state directory. Review any extra filesystem
or network access needed by your hooks. These controls do not isolate
hooks from other objects in their own space.

For an existing service, review logs before restarting. Logs may contain
private information.

```bash
sudo journalctl -u morpheus@5011.service -n 50 --no-pager
sudo systemctl restart morpheus@5011.service
```

To stop automatic startup as well as the running process, use
`sudo systemctl disable --now morpheus@5011.service`. This leaves the
configuration and state in place.

## Private remote access

Keep the VPS listener on loopback. With SSH access already configured,
run the following on your laptop. Substitute your login and the host's
existing SSH address. A private network address or a Tailscale hostname
can serve as that address when reachable.

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:15011:127.0.0.1:5011 user@your-host
```

Leave SSH open. Browse to [the forwarded login](http://127.0.0.1:15011/login?next=/iris/).
The laptop accepts local connections on 15011 and SSH forwards them to
5011 on the VPS. Add another `-L` argument for each additional instance,
using a distinct laptop port. Stop the tunnel with Ctrl+C.

No public DNS record or public inbound rule for the Morpheus ports is
needed for this arrangement. If the VPS also hosts a public website, keep
its web root, accounts, credentials and routing separate. Do not publish
the object API through the site's reverse proxy. For phone access, use a
client capable of private forwarding or design a separately reviewed
private gateway. Merely joining the private network does not expose a
loopback listener.

## Optional capabilities

| Capability | Additional deployment work |
| --- | --- |
| JavaScript hooks | Install Node.js and verify that `node` is on the service process's PATH. |
| MongoDB | The standard backend needs `pymongo`, a URI and a database name. Use distinct databases and local state paths. The optional private launcher supports files only. |
| Auth0 | The standard authentication adapter uses `python-jose` and `requests`. Configure domain and audience and review actor binding before relying on per-user access. |
| Metrics | Install `prometheus-client` for the optional route. Verify actual instrumentation before using it for service objectives. |
| SYM (server-to-server exchange) | Opt-in and disabled by default. Configure `sym` with unique serverId values, HTTPS endpoints or loopback HTTP, per-peer scope and environment-held peer secrets (never in config or git). See [SYM.md](SYM.md), the [SYM-02 Revision 2 specification](SYM-02-REV2.md), and the sample `examples/sym02/*.config.json`. Generic entity introductions use peer-policy `targets: ["*"]` or exact ID lists. |
| External providers | Review outgoing information, credentials, permissions and failure handling before enabling calls. |

## Commissioning and rollback

1. Record the revision, Python version, installed package versions, storage
   path and intended access profile. Exclude secrets from the record.
2. Run the health and credential checks. In a disposable space, write and
   read a known note, restart and verify the same ID and fields. Confirm
   that each instance rejects credentials issued for another space.
3. Before moving a live installation, pause writers and background activity.
   Preserve an object export, media, schemas, configuration and the previous
   code revision. Protect credentials separately. Rehearse a restore into
   an empty, isolated space using the [recovery guidance](../SECURITY.md#restore-executable-content-safely).
4. During cutover, keep the old instance stopped. Validate the new copy
   before enabling schedules or admitting writers. If validation fails,
   stop the new instance and return to the previous matched code and data.
   If new writes have occurred, reconcile them before reverting.

| Symptom | First check |
| --- | --- |
| Address in use | Confirm the intended instance and port. |
| Store already in use | Find the process holding the directory lock. Leave the lock file in place. |
| Empty space after restart | Compare absolute storage paths and the effective backend. |
| Owner session unexpectedly lost | Check browser profile, hostname, signing secret and session expiry. |
| No scheduled activity | Check `start_background`, hook dependencies and service logs. |
| Health works but object calls fail | Check the correct instance's credentials, object policy and store permissions. |

### Validation scope

Three local Waitress instances on ports 5011–5013 were exercised with
separate temporary file stores. The checks covered authenticated reads,
anonymous refusal, cross-instance credential refusal, distinct content at
the same ID and duplicate-store locking. The systemd unit was syntax-checked
with a local Python executable path. Live VPS provisioning, SSH forwarding,
MongoDB, Auth0 and sustained load remain deployment-specific checks.

Further references include [Flask on Waitress](https://flask.palletsprojects.com/en/stable/deploying/waitress/),
[OpenSSH local forwarding](https://man.openbsd.org/ssh.1) and the
[systemd execution environment](https://man7.org/linux/man-pages/man5/systemd.exec.5.html).
