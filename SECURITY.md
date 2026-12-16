# Morpheus security policy

**16 December 2026** · Experimental Python server

**Run Morpheus only in an environment where you trust the people, applications
and agents that can install or modify executable objects.** Python hooks run
in the server process. A person who can change a hook can affect other
objects, the host and services available to that process.

This policy covers the development snapshot described by the
[README](README.md). The project has no published security support window,
backport commitment or guaranteed response time. Include the revision you
used when reporting a concern.

## Report a security concern

Keep sensitive details out of issues, discussions and pull requests.

1. Open the repository's **Security → Advisories** page. If **Report a
   vulnerability** is available, use it to contact the maintainers privately.
2. Otherwise, use an established private channel to a maintainer. If you have
   none, ask for a private contact through the repository's issue tracker
   where available. A sufficient public message is “How can I contact a
   maintainer privately about a security concern?”
3. In the private report, describe the affected revision, deployment profile,
   expected protection, observed behaviour and likely impact. Include a
   minimal example using invented data if you already have one. State whether
   the information has been disclosed elsewhere.

Remove keys, cookies, tokens, private object bodies, personal information
and provider responses. Avoid attaching a full backup or raw server log.
Coordinate any publication of technical details with the maintainers.
For an incident involving a running installation, notify its operator promptly
as well. The project maintainers may have no access to that installation.

## Decide where to run Morpheus

| Environment | Guidance for this implementation |
| --- | --- |
| Local evaluation | Use loopback, disposable records and a separate store. The [Fieldbook example](docs/DEVELOPER.md) follows this pattern. |
| Personal space with real data | Restrict access to trusted devices and applications. Review executable content, protect credentials and rehearse recovery first. |
| Several trusted operators | Agree who can publish code, modify policy, restore objects and approve external data transfers. Review each route and identity profile before sharing a space. |
| Public demonstration | Publish a separate, read-only presentation of reviewed synthetic data. Keep the executable server and its credentials off the public site. |
| Untrusted authors or independent tenants | This implementation provides insufficient execution isolation for a shared service. Separate trust domains at the host or workload level and review the resulting architecture before use. |

A private network limits who can connect. It cannot determine which code an
author may safely install. If you place Morpheus on a VPS alongside a website,
keep them under separate operating-system identities and restrict the site to
its own files. Do not expose the development listener through the public host.

## What must be protected

### Executable objects and agents

A note can carry a hook in its private fields. A shared definition can supply
code to many objects, and a scheduled object may run after its author has
disconnected. Include all three in code review.

- Treat write credentials that allow hook installation as privileged.
  A client that edits text may preserve a hook it never sees.
- Review the origin, subject, triggers, referenced definitions, storage
  operations and external destinations of each hook. Apply the same review
  to agent-generated code and imports.
- Run the server with a dedicated low-privilege account. Limit readable
  directories, outbound destinations and provider permissions. Keep
  unrelated credentials outside the process environment.
- Python execution lacks a hard timeout and memory boundary. JavaScript
  runs in a subprocess, but that alone does not establish tenant isolation.
  The configured hook timeout cannot bound Python execution.
- Rendering can invoke code. Include renderers in the review even when the
  client uses only GET requests.

The [execution model](docs/DESIGN.md#6-behaviour-execution) describes how
hooks access storage and providers. The [quality register](docs/QUALITY-ATTRIBUTES.md)
tracks the remaining isolation and access-control work under QA-09 and QA-10.

### Identity and access

Review each decision separately when adding a client.

| Decision | Current behaviour | Operator action |
| --- | --- | --- |
| Who can reach the service? | The launcher accepts a host and port. The development process serves HTTP. | Keep the listener private. Use an authenticated, encrypted channel for remote access. |
| Who can read ordinary objects? | Ordinary reads can be anonymous unless the deployment gate or object policy restricts them. | Classify public fields before importing real content. Check the actual deployment profile. |
| Who can write? | A development key, configured bearer authentication or an owner session can authorise writes. | Keep privileged credentials out of browser bundles, sample files, URLs and logs. |
| Whose access rule applies? | A development actor is a caller assertion. Credential validation alone does not establish a trusted actor for every route. | Require verified identity binding before relying on per-user separation. |
| Who can see private definitions? | Ordinary projections omit top-level `_private`. Full views and object exports can include it. | Protect operator access and exports. Keep secrets out of object definitions. |
| What can a hook change? | Direct storage helpers run below normal HTTP checks and may change other records. | Review the full set of objects and services reachable by the runtime. |

The password gate, write checks and object access rules cover different
operations. Review media, public views, migration plans, hook calls, mounted
clients and operator tools individually. A successful test of one object
route establishes little about another.

### Proposed SPEC-6 authorisation boundary

[Draft 2](docs/SPEC-6-DRAFT.md#4-request-admission-and-representations)
separates field editing from full replacement. An editor allowed to change
a title does not thereby gain permission to clear private policy or install
code. Check read authority for tests and copy sources, removal authority
for move sources and write authority for every affected destination. A
failed operation must leave the entire object unchanged. These are target
controls. The supplied server does not implement PATCH.

### Browser sessions and configuration

- Keep `shell_private` false. Enabling this single-user option changes
  operator-view admission and can also affect the global password gate.
- Disable CORS when all clients use the same origin. The sample configuration
  enables permissive cross-origin access. Review allowed origins before
  supporting another browser origin. CORS cannot authenticate a client.
- For password sessions, supply a strong, independently generated
  `session_secret` through protected configuration. Keep it separate from
  the owner password and API key. Replace any demonstration credentials.
- Changing the owner password leaves previously signed sessions valid.
  To invalidate all existing owner sessions, rotate the effective signing
  secret and restart the service. Logging out clears the current browser's
  cookie.
- Mount only reviewed static application directories. Keep configuration,
  stores, logs and backups outside every served directory. A mounted page
  shares an origin with the API.

See [configuration](app/config.py), [session handling](app/session.py) and
[HTTP access](docs/API.md#access) for implementation details.

### Information leaving the space

Treat a provider call as a disclosure to a separate party. Review which
fields a hook sends to a model, search service or external API, what the
provider retains, and what the application writes back. Use synthetic data
until those decisions are settled. Keep provider credentials on the server
and restrict them to the operations the integration needs.

Event payloads, hook results and exceptions can appear in logs. Control log
access and retention. Review media separately because responses can advertise
public, long-lived caching. Removing an object or revoking access cannot
recall a copy already delivered to a client or cache.

## Restore executable content safely

A full object export can contain code, schedules, subscriptions and access
rules. Treat an incoming bundle as a software delivery as well as a data
transfer. A digest comparison checks content against the supplied manifest.
It cannot establish who produced the bundle.

1. Confirm provenance and inspect the bundle offline. Check shared hook
   targets, external calls, policies and any pending work.
2. Prepare a separate empty installation with no production credentials,
   restricted network access and `start_background` set to false. Keep normal
   clients and event publishers disconnected.
3. Restore only reviewed material. PUT lifecycle suppression does not disable
   explicit hooks, rendering or synchronous events. Restore media and
   required configuration separately.
4. Verify object contents and intended access with synthetic users. Check
   references, mounted files and dependencies. Reconcile interrupted external
   operations before allowing retries.
5. Enable only the required providers and background activity. Observe a
   controlled activation before admitting clients.

See the [recovery boundary](docs/DESIGN.md#113-recovery-boundary) for what
travels in the bundle and what the operator must provision.

## Respond to a suspected incident

1. **Contain.** Restrict inbound and outbound traffic. Pause affected workers
   and integrations. If executable content may be compromised, isolate the
   workload before inspecting objects through a client that can trigger code.
2. **Preserve evidence.** Record times, revision and effective configuration.
   Preserve relevant logs and a protected copy of the affected state. Limit
   access and avoid circulating raw evidence.
3. **Revoke access.** From a trusted environment, rotate affected API keys,
   owner credentials, session signing secrets and provider credentials.
   Review the host's other accessible resources.
4. **Recover.** Rebuild from trusted software and reviewed data. Check
   shared hooks, schedules, policies, media and pending work before resuming.
5. **Follow up.** Notify affected operators privately, document scope and
   add a regression test with synthetic records. Follow the reporting
   process above for defects in Morpheus.

## Checks for contributors

Use a disposable local space. For each change affecting permissions,
document the expected allow and deny outcomes, then exercise both. Include
ordinary and full views, single and collection reads, writes and indirect
execution wherever relevant. Test with background processing both paused
and enabled when a change affects activation.

The [login tests](tests/test_auth_gate.py) and [space tests](tests/test_space.py)
provide starting points. Run the full suite using the [README instructions](README.md#tests-and-contributions).
The suite covers specific cases. It does not certify a deployment or establish
that arbitrary code can be executed safely.

Follow [SPEC-5 §0](docs/SPEC.md) when a compatibility expectation conflicts
with a security correction. Record the discrepancy and escalate any test
that would require reproducing an excluded defect.

Further guidance is available in GitHub's [private reporting documentation](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository)
and the [OWASP REST Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html).
