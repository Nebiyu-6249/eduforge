# Request to IT: an Entra ID app registration for EduForge

**What EduForge is.** A teaching tool for AURAK faculty. A teacher uploads the
syllabus their department approved; the tool reads it, lists what does not add
up, and then writes draft questions and quizzes from it. Nothing it writes is
used until a named teacher approves it. Later phases mark student work and
write grades back to Blackboard.

**Why this is needed.** Every application has to authenticate through Entra ID,
and a student developer cannot create the registration. Until it exists the
hosted prototype runs on seeded demo accounts behind a shared access code,
which carries invented data only. No AURAK account can sign in, and the role
rules cannot be exercised against real people.

This is one page. Section 1 is what we are asking you to create, section 2 is
what we need back, and section 3 is the one question we could not answer
ourselves.

---

## 1. What we are asking you to register

One application with two parts that share a registration: a browser front end
(a single-page application) and a web API.

### 1.1 Identifiers

| Item | Value we propose |
|---|---|
| Display name | `AURAK EduForge` |
| Supported account types | Single tenant: AURAK accounts only |
| Application ID URI / Entity Identifier | `api://<client-id>`, or a value of your choosing that we will configure |

### 1.2 Redirect / reply URLs

Please register these as **single-page application** redirect URIs, not Web.
The difference matters: a SPA registration enables the authorization-code flow
with PKCE, and a Web one expects a client secret we will not have.

| Where | Reply URL |
|---|---|
| Local development | `http://localhost:5173/` |
| Hosted prototype | `https://eduforge-aurak.vercel.app/` |
| Production | the address the university settles on; we will confirm before you add it |

Front-channel logout URL: the same origin plus `/`.

### 1.3 The scope the browser asks for

One delegated scope on the API:

| Item | Value |
|---|---|
| Scope name | `access_as_user` |
| Full scope | `api://<client-id>/access_as_user` |
| Who can consent | Admins and users, or admin-only if that is your policy |
| Admin consent display name | Access EduForge as the signed-in user |

The single-page application needs pre-authorization for this scope on its own
client id, or admin consent, whichever your policy prefers.

### 1.4 App roles

Three app roles, assignable to **users and groups**. EduForge reads them from
the token's `roles` claim and grants nothing without one: somebody signed in
with no role sees a page telling them to ask you for one. We never store a
role ourselves, so granting one is entirely your act.

| Display name | Value (exact string) | What it allows |
|---|---|---|
| Teacher | `Faculty` | The full tool for their own courses: upload a syllabus, settle what the checker finds, confirm it for the term, write and approve questions, build quizzes, download papers, and mark their own classes. |
| Program coordinator | `ProgramCoordinator` | Read-only program coverage and the list of confirmed syllabuses, and the coverage export an accreditation review asks for. Never a question, a quiz, a student answer or a mark. |
| Project team | `ProjectTeam` | Everything a teacher has, plus the metrics page that shows whether the AI drafts are good enough for a faculty pilot. For the project team only. |

The exact strings matter: they are compared literally in
`backend/app/auth/roles.py`, and a role spelled differently grants nothing.

Two rules EduForge enforces on top of these, for your awareness. A teacher sees
only their own courses, whatever role they hold. Student identities are
encrypted at rest and shown as code names; each time a teacher reveals who is
who, that is recorded in the audit log.

### 1.5 Credential

**None, please.** The browser uses the authorization-code flow with PKCE and
holds no secret; the API only validates tokens and never calls Entra with a
credential of its own. So there is no client secret or certificate to issue,
rotate or leak.

---

## 2. What we need back from you

1. **Tenant ID** (directory id).
2. **Client ID** (application id).
3. **Application ID URI**, if it is not `api://<client-id>`.
4. **Confirmation that the three role values were created verbatim**:
   `Faculty`, `ProgramCoordinator`, `ProjectTeam`.
5. **Who assigns roles to people**, and how a teacher asks for one. We will put
   that in the message somebody sees when they sign in without a role.

Nothing on that list is a secret, so it can come by email. We will set them as
environment variables on the server:

```
AUTH_MODE=entra
ENTRA_TENANT_ID=<tenant id>
ENTRA_CLIENT_ID=<client id>
ENTRA_AUDIENCE=<Application ID URI, only if it is not api://<client-id>>
```

What EduForge checks on every request, so you know what the registration has to
support: the token's signature against your tenant's published keys, the issuer
`https://login.microsoftonline.com/<tenant-id>/v2.0`, the audience
`api://<client-id>`, that `tid` is your tenant, that it is within its validity
window, and that `scp` contains `access_as_user`.

---

## 3. The one open question

Your description of a registration used the words **"Entity Identifier"** and
**"Reply URL"**. Those are SAML terms, while this implementation assumes
**OpenID Connect**, which is what Entra ID speaks natively to a single-page
application and what the PKCE flow above needs.

**Could you confirm which you will issue?**

If it is OpenID Connect, everything above stands. If your process issues SAML
instead, say so and we will adapt: all of our authentication lives in one
package, `backend/app/auth/`, with one module for the browser side, so SAML
would change those and nothing else. We would rather ask now than build twice.

---

## While we wait

The hosted prototype at `https://eduforge-aurak.vercel.app` runs with no real
sign-in: a shared access code in front of it, then a visitor picks which of the
three roles they are looking at it as. Every permission is still enforced in
the API rather than by hiding buttons, so the role rules below are real and
tested; only the identity is not. The data on it is invented, and the server
refuses to start in that mode without the access code set.
