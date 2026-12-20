# Mail app — read-only mailbox viewer

**19 December 2026 · implementation report · `/mail/` on m1**

A read-only IMAP mail viewer behind the m1 login, with an explicit **Save to Morpheus**
action that writes a selected message as an `Email` object in the space.

## What exists

- **Server module:** `app/mail/imap.py` (read-only IMAP client and MIME parsing) and
  `app/mail/api.py` (routes registered by `create_app`):
  - `GET /mail-api/status` — configured flag, host, port, username (never the password)
  - `GET /mail-api/folders` — folders with message/unseen counts
  - `GET /mail-api/messages?folder=INBOX&limit=30&before_uid=…&q=…` — envelope headers;
    UID-based paging and IMAP `TEXT` search
  - `GET /mail-api/message?folder=INBOX&uid=…` — headers, plain-text body (HTML converted
    to text when no plain part exists), attachment metadata, `saveId`
  - all routes require the write credential (owner session or API key), like statistics
- **Config:** `mail_imap_host` (default `mail.infomaniak.com`), `mail_imap_port` (993),
  `mail_username`, `mail_password`, `mail_timeout` (20 s). The password lives only in the
  640 morpheus config and is never returned by an endpoint.
- **Static app:** `~/Dropbox/zeptosphere/mail-app/` → `/srv/morpheus/m1/mounts/mail`,
  served at `https://m1.zeptosphere.org/mail/`; Application entity `apps/mail`; member of
  `urn:dev:apps:registry`; linked from the launch pad.
- **Saving:** the browser `PUT`s an object to `/objects/mail/<sha1(message-id)[:16]>` with
  `@type: Email`, `title`, `from`, `to`, `cc`, `mailDate`, `messageId`, `folder`, `uid`,
  `body`, `attachments` and `tags: ["email"]`, using the signed-in session and
  `X-Actor: apps/mail`. Supported attachment types (images and PDF, ≤40 MiB) are fetched from
  `/mail-api/attachment` and uploaded to `/media` as content-addressed Media objects; each
  attachment entry gains `media`, `mediaUrl` and `sha256`, and the Email carries a top-level
  `media: ["media/…"]` reference list. Unsupported types stay metadata-only with a notice.
  Re-saving updates the same Email and reuses the same Media bytes.

## Setting the password from the phone

When the app is unconfigured, `/mail/` shows a password field. Submitting it calls
`POST /mail-api/set-password` (same login credential; value never returned, logged or written
to an object), which atomically updates `mail_password` in the server config file and the
running config object. This is the phone-friendly alternative to placing the device password
in an object — credentials are deliberately not stored in the object space, backups or
vault.

## Folder visibility

The sidebar's **Choose** button opens a checklist of all mailbox folders with
**Show all / Clear / Only INBOX** shortcuts. The selection is stored server-side in
`<storage_path>/mail-preferences.json` through `GET/PUT /mail-api/preferences`
(`{"visibleFolders": ["INBOX", "Sent", ...]}`; `null` means all), so it follows the user
between devices. Empty selections are refused.

## Hidden messages and categories

A **right swipe** on a message row toggles its app-level hidden state (does not touch IMAP
flags or folders). Hidden keys are `Message-ID` when present, otherwise `folder:uid`; they are
stored with `hiddenMessages` and the selected display categories (`messageCategories`, default
`["visible"]`) in `<storage_path>/mail-preferences.json` via `/mail-api/preferences`. The
**Categories** button beside **Load older** opens checkboxes for **Visible messages**,
**Hidden messages**, **Month — last 30 days only** and **Morpheus — saved messages** (more
categories can be added to the same list later). Visible/Hidden select the visibility set; **month** is an AND date filter
(messages dated within the last 30 days, based on the message `Date` header). Hidden messages
are marked `hidden` and shown only when that category is enabled. Swiping a hidden message
again unhides it. **Morpheus** shows only messages whose corresponding `mail/<saveId>` Email
object exists in the space; message lists carry `saveId`/`saved` flags computed server-side
from the object store, and saving a message marks it immediately.

## HTML bodies and images

`GET /mail-api/message` now returns `bodyHtml` (sanitized) and `inlineImages` metadata in
addition to `bodyText`. The full-screen reader renders HTML messages in a sandboxed iframe
(no scripts, no same-origin) with sans-serif styling, so remote `<img>` URLs display; inline
MIME images (`cid:`) are rewritten to `GET /mail-api/part?folder=…&uid=…&part=…`, which returns
image bytes read-only with `BODY.PEEK[]` (non-image parts are refused). The server sanitizer
strips scripts, frames, objects, forms, meta/link/base tags, event handlers and `javascript:`
URLs; images get `referrerpolicy="no-referrer"`. Plain-text bodies keep the existing `<pre>`
view. Saving to Morpheus still stores the plain-text body (with HTML body/images not copied).

## Attachments

Attachment entries in the reader are links to
`GET /mail-api/attachment?folder=…&uid=…&part=…`, which fetches the part read-only with
`BODY.PEEK[]` and returns the original bytes with the real content type. PDFs, images and Office
files are served `inline` so the browser hands them to its default viewer; active types (HTML,
SVG, XML, JavaScript) are forced to `Content-Disposition: attachment` with `nosniff`. On iOS,
viewer support depends on the file type — PDFs and images open directly in Safari; other types
may go to Files/Quick Look rather than a specific installed app.

## Replying and sending

The top bar has a **New** button for a fresh email; the full-screen reader has **Reply**,
which opens a compose form prefilled with the sender/Reply-To address and a `Re:` subject; Cc
is optional. Both composers accept **Attach files** (up to 10 files, 20 MiB total, sent as
base64 in the send payload). `POST /mail-api/send` builds a plain-text `EmailMessage` with
`In-Reply-To`/`References` for replies and sends
it through Infomaniak SMTP (`mail_smtp_host`, default `mail.infomaniak.com`; `mail_smtp_port`,
default 587 STARTTLS; port 465 uses SSL) with the same mailbox device password. A copy is
appended read-only-style to the **Sent** folder via IMAP APPEND after SMTP accepts the
message; failure to copy does not unsend. Header injection is refused and inputs are bounded.
SMTP login was verified live on m1 without sending a message.

## Forward

The reader also has **Forward**: it opens the composer with an empty To and Cc, a `Fwd:`
subject, and the original message quoted under a “Forwarded message” header (From, Date,
Subject, To/Cc, then the plain-text body). Original attachments are fetched and added to
the compose attachment list, subject to the same 10 files / 20 MiB limit; skipped
attachments are reported. A forward is sent as a new message carrying no `In-Reply-To` or
`References` headers, and the button reads **Send forward**.

## Reply all

The reader has **Reply all**: To is the Reply-To/sender plus the original To recipients
(missing own address and duplicates), and Cc is the original Cc; threading headers are the
same as Reply.

## New-mail polling

Every 10 seconds the app asks `GET /mail-api/poll?folders=…` for STATUS of the visible folders
on one read-only IMAP connection (`MESSAGES`, `UNSEEN`, `UIDNEXT`; no SELECT change, no
message marks). When a count or latest UID increases, sidebar counts refresh; if the user is
at the top of that folder with no reader/compose open, the list reloads, otherwise a “New
mail” notice appears. Polling pauses while the tab is hidden and resumes on visibility.

## Colour schemes

The menu carries six colour schemes: **Paper** (default), **Bright**, **Sunlight**, **Mint**,
**Slate** and **Midnight** (dark). The choice is applied via CSS variables and body `data-theme`, stored in
`mail-preferences.json` (`theme`) and mirrored to localStorage for a flash-free first paint.

## Read-only guarantees

Reading stays read-only; sending and the Sent copy are explicit user actions from the Reply
button.

Every connection selects folders with `SELECT ... readonly=True`; every header and body
fetch uses `BODY.PEEK[...]` so opening a message never marks it `\Seen`; the app never
moves, flags, deletes or sends mail. The live verification against Infomaniak used the
agent's own mailbox and confirmed folder listing, read-only selection and header listing.

## Verification

- `tests/test_mail.py` (2 tests) uses a fake IMAP connection to check configured/unconfigured
  behaviour, readonly selects, `BODY.PEEK` fetches, folder/message/detail endpoints, input
  refusal and saving an `Email` object through the normal `/objects` API.
- Full suite: **187 passed** (including `test_set_password_writes_config_only` and `test_folder_visibility_preferences`).
- m1: `/mail/` 200 and `/mail-api/status` 200 with `configured: false` until the mailbox app
  password is added for `mulder@skystrategy.com`; config backup `config-20261219-mail.json`,
  app backup `app-20261219-mail.tar.gz`.
