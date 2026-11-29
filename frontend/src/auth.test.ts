// Round 4, phase C: in Entra mode the API knows who you are from the access
// token and nothing else, so every request has to carry it. A download that
// forgets it is a 401 on the one screen a teacher most wants to work.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";
import { context, setBearer } from "./auth";

type Call = { url: string; headers: Record<string, string>; credentials?: string };
let calls: Call[] = [];

function headersOf(init?: RequestInit): Record<string, string> {
  const h = init?.headers ?? {};
  return h instanceof Headers ? Object.fromEntries(h.entries()) : { ...(h as Record<string, string>) };
}

beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), headers: headersOf(init), credentials: init?.credentials });
    return Promise.resolve(
      new Response(new Blob([new Uint8Array([1, 2, 3])]), {
        status: 200,
        headers: { "content-type": "application/json", "content-disposition": 'attachment; filename="paper.docx"' },
      }),
    );
  });
  // jsdom has no object URLs and no real downloads.
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
});

afterEach(() => {
  setBearer(null);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("the access token", () => {
  it("is sent on the calls that ask who is signed in", async () => {
    setBearer("token-abc");
    await context();
    expect(calls[0].url).toContain("/api/auth/context");
    expect(calls[0].headers.Authorization).toBe("Bearer token-abc");
  });

  it("is sent on a file download, not only on the JSON calls", async () => {
    setBearer("token-abc");
    await api.downloadSource(7, "syllabus.docx");
    expect(calls[0].url).toContain("/api/course-versions/7/source");
    expect(calls[0].headers.Authorization).toBe("Bearer token-abc");
  });

  it("is sent on a paper exported by POST", async () => {
    setBearer("token-abc");
    await api.postDownload("/api/course-versions/7/export", { format: "docx" }, "paper.docx");
    expect(calls[0].headers.Authorization).toBe("Bearer token-abc");
    expect(calls[0].headers["Content-Type"]).toBe("application/json");
  });

  it("is left off when there is no token, so the cookie modes still work", async () => {
    await context();
    expect(calls[0].headers.Authorization).toBeUndefined();
    // The access-code cookie rides on every call, in every mode.
    expect(calls[0].credentials).toBe("include");
  });
});
