# Operating Morpheus

**16 December 2026** · [Deployment](DEPLOYMENT.md) · [Security](../SECURITY.md) · [API](API.md)

This runbook uses the private file-backed profile from the deployment guide.
Examples use port 5011 for the source and 5091 for an isolated recovery
instance. Run commands from the repository root with its virtual environment
active. Replace the paths and ports together if your installation differs.

> **Keep the test suite away from live spaces.** The HTTP conformance harness
> deletes objects during setup. Use disposable instances for those tests.
> For a running installation, use the read-only checks below.

## Check the service

```bash
port=5011
cfg="$HOME/.morpheus/$port/config.json"
space=examples/deployment/space.py
ops=examples/operations/recovery.py
curl -fsS "http://127.0.0.1:$port/health/live"
curl -fsS "http://127.0.0.1:$port/health/ready"
python "$space" check "$cfg" --port "$port"
```

The first response should report `ok`. The second should report `ready`
and the expected backend. The final command authenticates and reads a
collection. Compare its visible count with your normal range. A count of
zero is a reason to check paths, credentials and logs before writing.

The health routes do not establish that an individual object is readable,
a hook ran or a provider accepted a request. For frequent checks, read one
known small object by ID with a monitoring client. Avoid polling the full
collection or invoking render hooks for routine health checks.

### Suggested operating rhythm

| When | Check | Escalate when |
| --- | --- | --- |
| At start and after changes | Expected instance, backend, known record, owner access and refusal of an unauthenticated protected read | Any result differs from the intended profile |
| During normal operation | Error rates, response times, disk space, growth of logs and media, oldest pending task | A trend departs from the workload's baseline or remaining capacity cannot cover the next maintenance interval |
| After a scheduled run | Last successful business result, failed or stranded tasks and provider outcomes | A due result is missing, duplicated or incomplete |
| At each backup | Source identity, count, media inventory, checkpoint completion and off-host copy | Backup age exceeds the agreed loss window or any record cannot be read |
| Before upgrades and periodically | Timed recovery in a separate space | Content, policy, behaviour or recovery time fails the agreed acceptance criteria |

Set the frequency from [quality objectives](QUALITY-ATTRIBUTES.md). If an
operator can tolerate losing at most one hour of changes, completed recovery
points must be no more than an hour apart, allowing for failed jobs. Measure
restoration time through the first usable client operation. Record failures
and the last successful recovery point separately.

### Processes and logs

For the optional Linux service, use the matching service account and paths.

```bash
sudo systemctl status morpheus@5011.service --no-pager
sudo journalctl -u morpheus@5011.service --since '1 hour ago' --no-pager
sudo -u morpheus-5011 /opt/morpheus/.venv/bin/python /opt/morpheus/examples/deployment/space.py check /etc/morpheus/5011.json --port 5011
df -h /var/lib/morpheus-5011
```

For a foreground launch, inspect the terminal output. Check especially
for unreadable files, provider timeouts and repeated hook failures.
Restrict log access and redact payloads and identifiers before sharing.
The optional metrics endpoint alone provides insufficient evidence of
request counts and latency. Confirm the instruments against a known workload.

## Pause work before maintenance

1. Record the revision, effective settings, store location, instance name
   and current background setting. Keep secrets in protected storage.
2. Quiesce editors, agents, event publishers and external writers. Let
   in-flight tasks finish. Record unfinished work and external effects.
3. If background processing is active, stop the process, set
   `"start_background": false` in its protected configuration and start
   the same instance again. For systemd use `sudo systemctl stop morpheus@5011`
   and `sudo systemctl start morpheus@5011`. For a terminal launch use
   Ctrl+C and the original `serve` command.
4. Keep other clients disconnected. Pausing the worker and scheduler
   leaves explicit calls, lifecycle hooks, rendering and events available.
   The HTTP export needs the server running.

The server has no global snapshot transaction. A stable interval across
object export and media copy is essential. If that cannot be arranged,
retain the last verified recovery point and plan a maintenance window.

## Capture a recovery point

The supplied [backup CLI](../backup.py) exports object state over HTTP.
It does not copy media bytes. The optional [recovery helper](../examples/operations/recovery.py)
uses the same backup library and adds local filesystem checks. It is for the
private file profile only. Run it on the server host as an account with
access to the configuration, store and checkpoint directory. It reads the key
from the configuration. Use the exact configuration loaded by that process.

The following commands continue the local example. For a service installation
use its protected configuration, an appropriate service account and a separate
private backup directory. Never place checkpoints inside a live or mounted
directory.

```bash
umask 077
checkpoint="$HOME/.morpheus-backups/5011/$(date -u +%Y%m%dT%H%M%SZ)"
python "$ops" export "$cfg" "$port" "$checkpoint"
python "$ops" check "$cfg" "$port" "$checkpoint"
```

On success, record the absolute checkpoint path, counts, timestamp and
source revision. Keep these files together.

| Item | Purpose |
| --- | --- |
| `space.json` | Standard Morpheus bundle with full objects, IDs, private definitions and execution inventory |
| `media/` | Copy of the media files in the configured store |
| `checkpoint.json` | SHA-256 inventory of copied media, written last during export |

The helper compares the HTTP collection against on-disk JSON records.
The backend can skip an unreadable file when producing a collection, so
a successful HTTP listing alone may hide a loss. The helper also checks
standard media records with filenames and hashes against the files. A
failed export can leave a partial directory. Investigate the error and
use a new path for the next export. Do not mark a partial run as current.

**Preserve separately** the code revision, package versions, configuration,
type schemas, mounted applications, external dependencies and access to
required secrets. Retain protected, encrypted copies off the server. Keep
at least one known-good prior recovery point until its replacement has been
restored and checked. A checksum stored alongside its data cannot establish
who created it. Verify the source and integrity of the copy before import.

## Restore into an empty space

Use a separate port, data directory and credentials. Review the bundle as
executable material using the [security checklist](../SECURITY.md#restore-executable-content-safely).
Keep external integrations disconnected. Restore any required schemas before
import. For strict validation, reproduce the intended schema configuration.

In a second terminal at the repository root, start an empty recovery instance.
Use a fresh directory for every rehearsal.

```bash
. .venv/bin/activate
target="$HOME/.morpheus/rehearsal-5091"
python examples/deployment/space.py init "$target/config.json" --store "$target/data"
python examples/deployment/space.py serve "$target/config.json" --port 5091
```

If initialisation reports that the configuration already exists, stop and
choose a new path. Back in the first terminal, confirm the destination and
use the checkpoint from the export step.

```bash
target_cfg="$HOME/.morpheus/rehearsal-5091/config.json"
python "$space" check "$target_cfg" --port 5091
python "$ops" restore "$target_cfg" 5091 "$checkpoint"
python "$ops" check "$target_cfg" 5091 "$checkpoint"
```

The helper refuses a populated destination. It copies media, imports
objects with PUT lifecycle suppression, runs the standard verifier and
compares IDs, object digests and media hashes. It ignores regenerated
top-level `version` and `lastModified`. It rejects unexpected objects and
content growth that the ordinary verifier may accept. Run this comparison
**before** resuming writers or schedules.

If import fails, preserve the diagnostic output and inspect the partial
target. Resolve the cause and start with another empty target. Imports
write records individually. The standard CLI's `import --clean` can delete
unrelated target records and is unsuitable for routine recovery.

### Decide whether the recovered space is usable

- Read a known object by ID and slug. Follow a link and open a representative
  media URL. Compare its bytes with the expected digest.
- Check an allowed and a denied operation with appropriate test identities.
  Confirm the new instance uses its own credentials.
- Review shared hook targets and background tasks. Invoke a trusted,
  side-effect-free hook and compare its return value with a known result.
- Check that the restored applications understand the current object shapes.
  Reconcile interrupted external operations before allowing new calls.
- Record elapsed time, latest recoverable change, discrepancies and the
  cutover decision. For a rehearsal, stop the target and keep it isolated.

## Preparing for the SPEC-6 write transition

Before enabling strict replacement, inventory partial editors and verify
their PATCH support against a disposable space with both private hooks and
unfamiliar public fields. Follow the [transition plan](SPEC-REVIEW.md#transition-plan).
Restore the previous client and server combination together if required.
The file checks in this runbook are specific to this installation. Other
backends can satisfy the same observable contract with different tools.

## Upgrade and roll back

1. Rehearse the new revision in a separate environment using a verified
   recovery point. Check dependencies, schemas, API compatibility and the
   behaviour of existing clients. Run conformance tests only on separate
   disposable fixtures.
2. Pause production activity and capture a final checkpoint. Keep the
   previous revision, configuration and compatible data together. Restore
   the final checkpoint to the replacement with background work paused.
3. Stop the old instance before transferring ownership. Switch client
   routing only after the recovery checks pass. Restore the original
   background policy deliberately and watch the first scheduled cycle.
   A restart resets the in-memory timing record.
4. If checks fail before new writes, stop the replacement and return to the
   previous matched installation. If writes or external effects occurred,
   freeze both sides and reconcile them first. Restoring an older bundle
   could otherwise discard accepted changes or duplicate an external action.

## Troubleshooting

| Symptom | First action |
| --- | --- |
| Health responds but the space looks empty | Check port, backend, absolute store path, actor policy and unreadable-file warnings before creating anything. |
| Store lock is held | Identify the owning process. Stop it through its normal supervisor if appropriate. Leave the lock file in place. |
| Media metadata exists but download fails | Check the file at the recorded name and its digest against the same recovery point. |
| A scheduled counter is static | Check `start_background`, the interval, `onTick` logs and whether the hook saved its state. |
| A task remains `working` after restart | Check the provider's record of the operation before retrying. The worker does not automatically reclaim it. |
| A task is `failed` | Review its error and completion time privately. Correct the cause and determine whether an external action already succeeded. |
| Rollback reports a migration conflict | Preserve the plan, inspect later edits and reconcile the affected record. Undo can only reverse eligible changes. |
| Unexpected access, executable content or data disclosure | Follow [incident response](../SECURITY.md#respond-to-a-suspected-incident) before routine recovery. |

### Exercise scope

A local rehearsal used two temporary file stores, a linked media record
and a note carrying a Python hook. The restored hook returned the expected
title and the HTTP download matched its SHA-256 digest. Negative checks
covered unreadable JSON, repeated export to an existing path, a populated
target, missing media and an unexpected record. This exercise did not
test MongoDB, a live systemd deployment, provider recovery or host failure.
