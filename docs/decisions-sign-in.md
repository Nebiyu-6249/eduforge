# Why the hosted prototype asks for a role instead of a password

**Decision.** Until IT issues an Entra ID app registration, the hosted
prototype runs in `demo` mode: a shared access code in front of it, then a
visitor chooses which of three roles they are looking at it as. Entra ID is
written, dormant, and selected by one environment variable when the
registration arrives.

**Date.** 29 November 2026.

## What was wrong with what we had

`AUTH_MODE=open` made every visitor the same shared account with every
permission. That is not a weak sign-in, it is none: the hosted prototype could
be read and written by anyone who found the link, and the role rules in the
plan could not be seen working because there was only one role.

The `sso` mode that was supposed to replace it could not have worked either.
It set a `SameSite=Lax` session cookie on the Render domain while the app was
served from Netlify, which makes the cookie third-party; browsers do not send
those, so the first real sign-in would have failed on the first request after
the redirect.

## What we do instead, and why it is defensible

Three things carry the weight.

**The data is invented.** The prototype holds synthetic syllabuses with made-up
instructors at `example.edu`, and a class of thirty invented students.
`scripts/audit_demo_data.py` checks that it has stayed that way and exits
non-zero if it has not.

**Every permission is enforced in the API.** Hiding a button is never the
permission. A program coordinator who calls the question endpoints directly
gets 403, and there is a test that says so. That means the role rules are real
and testable even though the identity is not, and nothing about them has to
change when real sign-in arrives.

**The server refuses to start open.** In `demo` mode outside development it
will not start without `DEMO_ACCESS_CODE`; in `entra` mode it will not start
without the tenant and client ids. A misconfigured instance that runs anyway is
a public URL nobody meant to publish; one that refuses is a log line naming the
variable to set.

## What the access code is, and is not

It is not authentication. It says nothing about who the visitor is and grants
no permission; it stops a public URL from being walked into, and that is the
whole claim. It is compared in fixed time, the endpoint that checks it is
rate-limited per address, and the cookie it sets is signed so it cannot be
forged. It is set on the host and never committed.

The address is the left-most `X-Forwarded-For` entry, because behind the proxy
the socket address is the host's own router: the same handful of internal
addresses for every visitor. Keying the limit on that made it count the whole
world as one person and scatter one person over several buckets, which is to
say it did nothing; the hosted prototype took eleven wrong guesses without
complaint until this was changed. The forwarded entry can be forged by whoever
is calling, so the limit slows somebody guessing from a browser rather than
somebody determined. The length of the code carries that weight.

## Roles

Three, matching what the tool actually distinguishes: `Faculty`,
`ProgramCoordinator`, `ProjectTeam`. In Entra mode they come from the token's
`roles` claim and are never read from our database, because granting a role is
IT's act and not ours. A signed-in person with no role sees one sentence
telling them to ask IT. In demo mode they come from the seeded account.

This replaced two lists of email addresses in the configuration,
`TEAM_EMAILS` and `QA_VIEWER_EMAILS`, which gave the project the power to
decide who was who.

## Where the protocol lives

All of it is in `backend/app/auth/`, behind `current_person` and the
dependencies built on it. Nothing outside the package knows which mode is
running. IT described their registration with "Entity Identifier" and "Reply
URL", which is SAML wording while this is written for OpenID Connect; if the
answer is SAML, that package and `frontend/src/entra.ts` are what change.
`docs/entra-registration.md` asks them directly.

## What this costs

An honest list.

* The hosted prototype has no real identity, so nothing on it is evidence
  about who did what. The audit log records that an actor was a demo identity,
  so a reader can tell.
* Anyone with the access code can act as any of the three roles. That is the
  point on a demo and would be indefensible anywhere else.
* The Entra path is written and unproven. It is tested against a locally
  generated key and a mocked JWKS, which proves our half: that a token meant
  for another application, or expired, or without the scope, or without a role,
  is refused. It does not prove that a real AURAK token is accepted, and
  cannot until the registration exists.
