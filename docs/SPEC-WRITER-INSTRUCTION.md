# What to tell an AI that is writing a specification of this kind

*Written 8 December 2026, reconstructed the same day after the file was lost; the nine rules are the
ones the exercise settled on, in the order they cost us a defect.*

Nine rules. Each one exists because a build failed without it.

## 1. Every normative sentence must be observable through HTTP or in a persisted file

If nothing a probe can see changes when the sentence is obeyed or disobeyed, it is not a
requirement — it is commentary. Move it to the incidental section or delete it.

## 2. One worked exchange per endpoint

Request line, headers, body; then status and body, exactly as the reference answered. Not a
description of the exchange — the exchange. A builder who can copy a working request reproduces the
shape; a builder reading prose invents one.

## 3. Refusals are as contractual as successes

For every rejection: the condition, the status, the body. Most implementation defects live in the
refusals, and refusals are exactly what a description leaves out.

## 4. State the wire form, including case sensitivity

Header names, credential formats, which one wins when two are present, cookie attributes. Write
`X-API-Key is matched case-insensitively, so X-Api-Key and x-api-key are the same field` — not
`X-API-Key`. The difference cost one candidate build 44 of 45 assertions.

## 5. Describe checks by observable effect, not by mechanism

*A hook that will not compile is refused with 400 and is not stored* — not *compile the hook in exec
mode*. The mechanism is the reference's private business; the effect is the contract.

## 6. Separate contract, incidental and defect exclusion, and say which wins

Three labels and one precedence rule. A builder told to reproduce a defect will reproduce it; a
builder told nothing will invent a third behaviour.

## 7. State the run configuration and the judge command

How to start a conforming instance (config fields and their resolved values), and the exact command
that decides pass or fail. A specification without a way to be judged is an essay.

## 8. Never leave a stated behaviour without an assertion

If the suite does not test it, say so in the document. A contract clause with no test is a clause
that has never been checked — and it is usually the one that breaks.

## 9. Disclose uncertainty; leave gaps marked

Say which statements were observed, which were read from source, and which were inferred. Mark an
unknown as unknown. A confident sentence with no evidence behind it is worse than a gap, because a
builder will implement the confidence.
