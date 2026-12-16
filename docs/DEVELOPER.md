# Building applications with Morpheus

**16 December 2026** · [Concepts](CONCEPTS.md) · [HTTP API](API.md) · [Functional design](DESIGN.md)

Build a small field notebook with two clients. A Python terminal editor
changes a note. A browser displays the same note alongside the other entries.
The notebook itself can answer a question through a hook, *how many entries
have I reviewed?*

The complete example lives in [examples/fieldbook](../examples/fieldbook/).
You can run it without an SDK, a JavaScript build step or a separate
Quickstart installation.

## 1. Run Fieldbook

From the repository root on macOS or Linux, use the Python environment
from the [README](../README.md#run-morpheus-locally). If you are starting
from a clean checkout, run these commands first.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

Start the example in that terminal.

```bash
python examples/fieldbook/fieldbook.py
```

The launcher starts its own Morpheus process on loopback port 5085.
It uses a dedicated store under `data/fieldbook/`, generates a development
key for this run and creates missing sample objects. Existing edits survive.
The launcher's log is `data/fieldbook/server.log`.

Open [the notebook](http://127.0.0.1:5085/fieldbook/) in a browser.
On a fresh run you should see *Swifts over the lake* and *At the reed bed*.
Enter these commands at the **fieldbook>** prompt, one line at a time.

```text
title 1 Swifts at dusk
review 1
summary
```

The terminal should report two entries found, one reviewed and none missing.
Click **Refresh** in the browser. The first entry now reads *Swifts at dusk*,
shows **REVIEWED** and has reached version 3. The second entry remains open.

Enter `quit` to stop the server. Run the Python command again and reload the
page. The key changed, but the note kept its identity, title and review state.

> Use this local example with trusted sample data. The page makes read
> requests without credentials. Anyone with access to the local service
> can read those public fields. The Python hook executes in the server process.

## 2. Choose the objects

Start by asking which things another application might address independently.
A field note can appear in several notebooks or on a map, so give each note
its own ID. The notebook keeps an ordered list of references.

```mermaid
flowchart TD
    T["Terminal editor"] -->|"Read entries and call summary"| B["Fieldbook"]
    W["Browser"] -->|"Read entries"| B
    B -->|"entries[0]"| N["Swifts at dusk"]
    B -->|"entries[1]"| R["At the reed bed"]
    T -->|"Update by ID"| N
```

The arrows describe logical relationships. All client requests pass through
Morpheus. The server returns the references as strings and each client decides
when to follow them.

| Object | Canonical ID | Fields the clients share |
| --- | --- | --- |
| Notebook | `urn:example:fieldbook:lake` | `title`, ordered `entries` array |
| First note | `urn:example:fieldbook:lake:swifts` | `title`, `body`, `reviewed`, `tags` |
| Second note | `urn:example:fieldbook:lake:reeds` | Same note fields |

Each object also has a type and context. This example uses `Fieldbook` and
`Note` with the illustrative context `urn:example:fieldbook:1`. Its clients
agree that `reviewed` is a Boolean. A context identifier alone cannot enforce
that convention. Introduce a type schema when other writers need validation.

The numbers 1 and 2 are positions in the current display. Persist the IDs
when creating links. For new user-created notes, generate an ID once, for
example with `uuid.uuid4().urn`, and keep it through renames and reordering.

## 3. Write a client that preserves other clients' work

Open [fieldbook.py](../examples/fieldbook/fieldbook.py). The `request`
function handles JSON, timeouts and the development credential. `read` and
`edit` work with ordinary Python dictionaries.

The essential edit is small. This excerpt uses the example's helpers and
the first note's stable ID.

```python
note = read("urn:example:fieldbook:lake:swifts")
note["title"] = "Swifts at dusk"
request("PUT", "/objects/" + note["@id"], note)
```

An ordinary PUT replaces public state. Sending only the new title can lose
the body, tags and fields added by future clients. Fetch the latest note
and preserve unfamiliar fields. In this implementation, omitting
`_private` preserves an existing private section. Sending an empty private
object would replace it.

Fieldbook has one writer. Two editors can each read the same version and
subsequently overwrite each other's changes. A version check in a client
can warn about a stale read but cannot close the race between the check
and the PUT. See [QA-06](QUALITY-ATTRIBUTES.md#qa-06--concurrent-updates--gap)
before supporting concurrent writers.

### Moving Fieldbook to PATCH

The supplied example targets the current server. When deploying against
the [draft partial-update profile](API.md#spec-6-preview--partial-updates),
keep PUT for authorised creation. Change `edit` to submit a version test
and a replacement of `/title` or `/reviewed`. For the extension below,
append a reference with `add` at `/entries/-` after checking the version
and existing membership. On conflict, reread before retrying. Update the
request helper to send the patch media type. Keep credentials out of the
browser. Avoid any automatic fallback to full replacement.

### Initialise without resetting the space

`initialise()` creates the notes before the notebook. `create_if_absent()`
writes only after a 404 and propagates other failures. This lets you rerun
the example after an interrupted first start. The check and the write are
separate requests, so use one provisioning process.

Changing a seed title or hook in the Python file will have no effect on a
record that already exists. This is deliberate. To change existing state,
write an explicit update or use a [migration](API.md#migrations). For a clean
exercise, stop Fieldbook and move its dedicated data directory aside first.

## 4. Build a second view

The [web client](../examples/fieldbook/web/index.html) is a single HTML file.
The [example configuration](../examples/fieldbook/fieldbook.json) mounts only
the `web` directory at `/fieldbook/`. Both the page and its data use the same
origin. The editor keeps the write credential in memory.

The browser reads the notebook, then follows its entries. A simplified
version of the read loop looks like this.

```javascript
async function read(id) {
  const response = await fetch('/objects/' + encodeURIComponent(id),
                               {cache: 'no-store'});
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}

const book = await read('urn:example:fieldbook:lake');
const entries = await Promise.allSettled(book.entries.map(read));
```

The page checks each result independently, preserves notebook order and
inserts user text with `textContent`. If one entry is unavailable, its
neighbour remains visible. The page uses manual refresh so you can observe
exactly when a client re-reads the space.

This design uses one request for the notebook plus one per note. For a large
collection, limit concurrent reads or retrieve a suitable filtered collection
and index its `@graph` by ID. Reapply the notebook's order and check for
missing entries. The API has no general pagination guarantee.

## 5. Let the notebook answer a question

A client that only needs the review count could download every note. Instead,
Fieldbook installs a hook named `summary` on the notebook. Any authorised
client can ask the same question with one request.

```http
POST /objects/urn:example:fieldbook:lake/hooks/summary HTTP/1.1
Host: 127.0.0.1:5085
X-API-Key: <per-run development key>
Content-Type: application/json
Content-Length: 2

{}
```

The terminal's `summary` command sends that request. Its result after the
first review is equivalent to the following JSON.

```json
{"found": 2, "reviewed": 1, "missing": 0}
```

The [hook source](../examples/fieldbook/fieldbook.py) is the string named
`SUMMARY`. The server supplies the notebook as `obj` and gives the hook
an exact-ID `load` helper. It reads each entry, counts missing references
separately and returns the aggregate. It never saves the notebook, so asking
for a summary leaves stored state unchanged.

There are two reasons to keep this operation in one place. Every client gets
the same definition of “reviewed”, and the aggregate cannot drift out of
sync with the notes between requests because it is recomputed on demand.
The reads still happen separately. A concurrent change can affect the count.

**Review access before deploying a similar hook.** Direct storage helpers
operate below normal HTTP read checks. Even a count can reveal information
about a restricted record. The example assumes one trusted operator and
public note fields. Do not put an operator key into JavaScript to make the
browser invoke the hook.

## 6. Extend the application

Try adding a third observation to a running space. The following is a
function to add to a working copy of `fieldbook.py`. Call it after
`initialise()` in `console()`. The stable ID makes the exercise repeatable.

```python
def add_heron():
    oid = BOOK + ":heron"
    create_if_absent({
        "@id": oid, "@type": "Note", "@context": CONTEXT,
        "title": "Heron at the inlet", "body": "Standing in the shallows.",
        "reviewed": False, "tags": ["fieldwork"]
    })
    book = read(BOOK)
    if oid not in book["entries"]:
        book["entries"].append(oid)
        request("PUT", "/objects/" + book["@id"], book)
```

Restart and refresh. The existing browser displays the new entry. The
existing hook now counts three notes. Run the extension again to verify
that the list still contains three distinct references. If the second
write failed, the first may already have created the note. Repeating the
function completes the link without rewriting that note.

## 7. Check the behaviour

| Exercise | Expected result |
| --- | --- |
| Type `list` after two edits | The chosen note advances two versions. Its neighbour stays unchanged. |
| Type `review 99` with the original fixture | The editor refuses the invalid position and remains available. |
| Close the browser and run `summary` | The terminal still receives the counts. |
| Restart and reload | Edited content persists. The launcher restores missing seed objects. |
| In a disposable test, make one referenced note unavailable while the server is running | Refresh keeps the other note visible. A genuinely absent record increments the hook's `missing` count. |
| Add the third note twice | The notebook contains only one reference to the new ID. |

If startup fails, check whether port 5085 is occupied and inspect
`data/fieldbook/server.log`. If a title appears unchanged, refresh the page
and check the terminal's `list` output. Verify that the browser points to
port 5085. Other local instances can hold different objects with the same IDs.

For route details use the [API reference](API.md). For hook persistence and
failure ordering see [Design](DESIGN.md). Before moving beyond a trusted
local installation, review [the execution boundary](ARCHITECTURE.md#5-trust-and-execution)
and [quality attributes](QUALITY-ATTRIBUTES.md).
