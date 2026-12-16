# Morpheus concepts

A note editor and a map tell you different things about the same note.
The editor shows what you wrote. The map shows where the note sits among
other ideas. If you replace the editor tomorrow, what must its successor
understand to pick up where you left off?

This guide follows one note through that change. It then looks at a second
object that keeps working after both applications close.

## One entity, several views

An **entity** is the thing you want to keep track of. In this example it is
a decision to retain field recordings. An **object** is how Morpheus represents
that entity. An **object space** is the collection of objects a Morpheus
instance manages.

The distinction matters when you design a client. The decision has one
identity even when you see it as a paragraph in an editor, a node on a map
or an item on a project page. Each client chooses what to display.

Here is a simplified object as a client might read it. The field names
for the note and its position follow the conventions used by the companion
Quickstart. The identifiers and content are illustrative.

```json
{
  "@id": "urn:example:note:decision",
  "@context": "urn:example:context:1",
  "@type": "Note",
  "slug": "notes/recordings",
  "title": "Keep the original recordings",
  "body": "Store the unedited audio alongside each transcript.",
  "parents": ["urn:example:note:fieldwork"],
  "x": 260,
  "y": 120
}
```

The editor understands `title` and `body`. The map uses `title`, `parents`,
`x` and `y`. Both read the same stored state. After one client saves a new
title, the other sees it on its next read. An already open window may still
show the old value until it refreshes.

## Identity, names and location

Suppose you change the title to *Keep the original audio*. A project that
refers to the decision by ID can continue to find it.

| Value | What it tells a client |
| --- | --- |
| `urn:example:note:decision` | Which object the reference means |
| `notes/recordings` | A readable name, called a slug, for looking it up |
| `http://127.0.0.1:5010` | Where this example server accepts requests |
| `Keep the original audio` | What to display to a reader |

On that server, `GET /objects/notes/recordings` and
`GET /objects/urn:example:note:decision` resolve to the same object.
Use the returned `@id` for stored references and writes. The ordinary read
path can also resolve old names and IDs when aliases have been recorded.

The ID alone gives a client no route to a server. If you move the space to
another host and preserve the IDs, the relationships can survive the move.
Clients still need to learn the new address. This version of Morpheus has
no built-in federation or cross-server discovery.

## What applications must agree on

The base schema requires `@id`, `@type` and `@context` on the stored object.
On an ordinary PUT, Morpheus takes the ID from the request path. The type
identifies the kind of object. The context can identify the vocabulary in
which the fields have meaning.

A context identifier by itself cannot tell an editor whether `body` contains
plain text or Markdown. The clients need a shared convention. Equally,
the README's small API example uses `text`, while this example uses `body`.
Both can pass base validation. An editor looking only for `body` would show
the first note as empty.

A **relationship** is another such agreement. Here, `parents` contains the ID
of a fieldwork note. A map can follow that ID and draw an edge. If the
parent also stores a `children` list, the application or a hook must keep
the two directions consistent. A client should handle a missing or
inaccessible parent gracefully.

When several clients rely on a common shape, the operator can supply a
JSON Schema such as `note.json` in the configured schema directory. Ordinary
PUT requests then have to satisfy it. By default an unknown type falls back
to the base schema. Strict mode rejects types with no matching schema.
Storing a `Class` object alone does not activate validation or inheritance.

## Editing one field under SPEC-6

A map owns the interaction that positions a note. An editor owns the
interaction that changes its title. Neither needs to send a complete
representation to perform that task. The [SPEC-6 draft](SPEC-6-DRAFT.md)
assigns these edits to PATCH and reserves PUT for authorised complete
replacement. The following workaround describes the current server.

## Replacing the editor

Imagine the new editor recognises the title and body but knows nothing
about maps. If it sends back just the fields it understands, the note may
disappear from its place on the map. **An ordinary PUT replaces the public
state of the object.**

A client changing the title should therefore follow three steps.

1. Read the current object and retain the fields it does not display.
2. Change `title` in that representation.
3. PUT the complete public representation to the object's ID.

Ordinary reads omit the top-level `_private` field, which can hold hooks,
schedules and access rules. On an update, Morpheus preserves that field
when the client omits it. Supplying `_private` replaces it as a whole.

This pattern preserves unfamiliar fields, but a second writer can still
change the note between steps 1 and 3. Morpheus does not check an expected
version on PUT. Applications that need to prevent lost updates must
coordinate their writes.

## When an object acts

Consider a second object, a **heartbeat**. It has a counter called `ticks`,
a schedule with a five-second interval and a Python **hook** called `onTick`.
A hook is a piece of code attached to an object. The server runs it when
the corresponding trigger occurs.

The heartbeat's hook is small enough to show in full.

```python
def run(obj, params, save, load, delete):
    obj["ticks"] = int(obj.get("ticks") or 0) + 1
    save(obj)
    return {"ticks": obj["ticks"]}
```

The scheduler decides when to call the hook. The hook decides what to
change. The call to `save(obj)` makes the new count persist. Returning the
count alone would leave the stored value unchanged in this Python example.
JavaScript hooks use a different convention and can return `updatedObject`
for the execution engine to save.

Close the browser and the count continues to advance while the scheduler
runs. Stop the server and execution stops. On restart, the object retains
its saved count, but the scheduler has lost its in-memory record of the
last run. The count measures completed increments, not elapsed time.

Other hooks can respond to a client request, a write or a published event.
For example, an `onUpdate` hook could notify another object after a decision
changes. The original write has already been saved when that hook runs.
A failed notification leaves the edited decision in place.

> **Trust boundary.** Python hooks execute in the server process and can
> access other objects. Treat permission to supply hooks as permission to
> run code on the host. Hiding hook source from ordinary reads provides
> no execution isolation.

## What survives?

| Change | What remains, and what needs attention |
| --- | --- |
| Replace the editor | The note and its ID remain. The new editor must understand the fields it uses and preserve the rest. |
| Rename the note | References by ID still work. A saved title may need refreshing. |
| Restart Morpheus with the same store | Saved objects and hook definitions remain. In-memory scheduling state is lost. |
| Overwrite the note | The latest state is available. The version number alone cannot recover the previous text. |
| Restore an object export elsewhere | Restore media files separately and check the new server's configuration before resuming execution. |

A normal PUT records a version and modification time. A hook's direct save
can change state without incrementing that version. The server's
`/objects/<id>/history` route retrieves market data for supported instruments.
If the decision needs an audit trail, design and retain that record explicitly.

## Try it and read further

- [Run the local example](../README.md#run-morpheus-locally) to write a note and retrieve it after a restart.
- [Explore the optional Quickstart](https://github.com/zeptosphere/quickstart) to edit a note in Notes, reload Map and watch the separate heartbeat object on the launchpad.
- [Architecture](ARCHITECTURE.md) explains the responsibilities of the server and its clients.
- [Design](DESIGN.md) follows reads, writes, hooks and recovery through the implementation.
- [SPEC-5](SPEC.md) defines observable behaviour and the rules for judging compatibility.
