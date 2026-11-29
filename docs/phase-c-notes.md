# The API on the site's own origin

The browser calls `/api/...` on the address it was served from, and Vercel
forwards those calls to Render. So there is one origin as far as the browser is
concerned, and the cookies the sign-in needs are first-party.

This was decided when the frontend moved from Netlify to Vercel and built with
the rest of phase C.

## The rewrite

`frontend/vercel.json`:

```json
{
  "rewrites": [
    { "source": "/api/:path*", "destination": "https://eduforge-api-muqc.onrender.com/api/:path*" },
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
```

Order matters: the API rule has to come before the catch-all, or every API call
would be answered with the app's own HTML.

In development the same shape comes from Vite: `server.proxy` sends `/api` to
`VITE_DEV_API`, or to `http://127.0.0.1:8000` when that is not set. So the
browser sees one origin in development too, and the cookie behaves the same way
on a developer's machine as it does on the hosted site.

## What this means for the environment variables

* **`VITE_API_URL` is not set on the production build.** The app then calls
  relative `/api` paths. Setting it would send the browser to the API's own
  domain again and put the cookies back where browsers will not send them.
* **`CORS_ORIGINS` on Render** is no longer load-bearing for the hosted site,
  because the browser never makes a cross-origin call to it. Keep the local
  development origins on it; the hosted addresses do no harm and are worth
  keeping while the old Netlify site is still reachable.
* **`FRONTEND_URL` on Render** still has to be the address people actually use.
  The API sends a browser back there after an external sign-in (Blackboard
  OAuth), and that redirect does not go through the rewrite.

## Uploads and downloads

Checked through the proxy rather than assumed, because they are the parts most
likely to break: a syllabus upload is a multipart body with byte progress
reported by `XMLHttpRequest`, and the question paper, answer key and stored
source file come back as file responses with a `Content-Disposition` name.

Through the development proxy: a 40 KB `.docx` uploaded, the extraction job ran,
and the stored source came back byte-for-byte the same with its filename intact.
Without the access-code cookie the same two paths are refused with 403, so the
gate sits in front of the files as well as the JSON.

**Still to check on the hosted site, after phase C is deployed:** a large file.
`MAX_UPLOAD_MB` is 20, and a platform rewrite has a request body limit of its
own that is smaller than that on some plans. A slide deck of ten megabytes is
the case to try, not a small one. If it is refused there and not by our own
limit, the choices are to lower `MAX_UPLOAD_MB` to what the rewrite will carry,
or to send only the upload calls to the API's own origin and keep everything
else on the proxy.
