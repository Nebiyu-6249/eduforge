# Phase C (sign-in): what the move to Vercel changed

Phase C has not started. This file records the one decision the hosting move
affected, so it is not lost between now and then.

## Same origin, so cookies are first-party

The plan was to proxy `/api/*` through Netlify, so the browser sees the API as
part of the site and a session cookie is first-party rather than third-party.
The frontend is on Vercel now, so the same thing is a rewrite in
`frontend/vercel.json`:

```json
{
  "rewrites": [
    { "source": "/api/:path*", "destination": "https://eduforge-api-muqc.onrender.com/api/:path*" },
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
```

Order matters: the API rule has to come before the catch-all, or every API
call would be answered with the app's own HTML.

**Not added yet**, because nothing today needs it: the demo has no sign-in, and
the app calls the API across origins with CORS. Add it with the rest of Phase C.

When it goes in:

* the production build drops `VITE_API_URL`, so the app calls relative `/api`
  paths and the browser never sees a second origin;
* `CORS_ORIGINS` can then be narrowed to the local development origins only;
* **check that uploads and downloads still work through the proxy.** They are
  the parts most likely to break: a syllabus upload is a multipart body with
  byte progress reported by `XMLHttpRequest`, and the question paper and answer
  key come back as file responses. Vercel's rewrite has a request body size
  limit, so a large slide deck is the case to try, not a small one;
* the access-code cookie and, later, any session cookie are then first-party,
  which is the point of the exercise.

Until then, `FRONTEND_URL` on Render has to be the address people actually use,
because the API sends a browser back there after an external sign-in
(university SSO, Blackboard OAuth).
