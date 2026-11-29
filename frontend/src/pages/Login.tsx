import { useState } from "react";
import { ApiError, setUser, type DevUser } from "../api";
import { enterCode, pickRole, signInWithEntra, type AccessState } from "../auth";

/* The screens a visitor sees before anything else.

   Three, in order: the shared access code, then who they are. Which of the
   last two depends on the mode, and the server decides that, not the page. */

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="splash">
      <div className="splash-card stack" style={{ maxWidth: 480, textAlign: "left" }}>
        <div style={{ textAlign: "center" }}>
          <div className="brandmark big">EF</div>
          <h1 style={{ marginBottom: 2 }}>EduForge</h1>
          <div className="muted small">AURAK teaching tools</div>
        </div>
        <h2 style={{ marginBottom: 0 }}>{title}</h2>
        {children}
      </div>
    </div>
  );
}

/** The shared code in front of the hosted prototype. Not a sign-in: it says
    nothing about who you are, it only keeps the link from being walked into. */
export function AccessGate({ onEntered }: { onEntered: () => void }) {
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await enterCode(code);
      onEntered();
    } catch (e2) {
      setErr(e2 instanceof ApiError ? e2.message : String(e2));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Enter the access code you were given">
      <p className="small muted" style={{ marginTop: 0 }}>
        This is a prototype with invented data in it. The code keeps the link from being walked into;
        it is not a sign-in.
      </p>
      <form className="stack-tight" onSubmit={submit}>
        <label className="lbl" htmlFor="access-code">Access code</label>
        <input id="access-code" value={code} autoFocus autoComplete="off"
          onChange={(e) => setCode(e.target.value)} />
        {err && <div className="error-box" role="alert">{err}</div>}
        <div><button className="primary" disabled={busy || !code.trim()}>
          {busy ? "Checking…" : "Continue"}
        </button></div>
      </form>
    </Card>
  );
}

/** The hosted demo: pick which role you are looking at it as. */
export function RolePicker({ state, onPicked }: { state: AccessState; onPicked: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function choose(role: string) {
    setBusy(role);
    setErr(null);
    try {
      await pickRole(role);
      onPicked();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
      setBusy(null);
    }
  }

  return (
    <Card title="Who are you looking at this as?">
      <p className="small muted" style={{ marginTop: 0 }}>
        There is no password on the prototype. Pick a role and the tool behaves exactly as it would
        for somebody with it: what each may do is decided by the server, not by hiding buttons.
      </p>
      {err && <div className="error-box" role="alert">{err}</div>}
      <div className="stack-tight">
        {(state.demo?.roles ?? []).map((r) => (
          <button key={r.role} className="pick" disabled={busy !== null} onClick={() => choose(r.role)}>
            <b>{r.label}</b>
            <span className="small muted">{r.description}</span>
          </button>
        ))}
      </div>
    </Card>
  );
}

/** Entra ID: one button, or an explanation of why there is not one yet. */
export function EntraSignIn({ state }: { state: AccessState }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const configured = state.entra?.configured ?? false;

  async function go() {
    setBusy(true);
    setErr(null);
    try {
      await signInWithEntra(state.entra!);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <Card title="Sign in with your AURAK account">
      {configured ? (
        <>
          <p className="small muted" style={{ marginTop: 0 }}>
            You will be taken to Microsoft to sign in, and brought back here.
          </p>
          {err && <div className="error-box" role="alert">{err}</div>}
          <div><button className="primary" disabled={busy} onClick={go}>
            {busy ? "Taking you to Microsoft…" : "Sign in"}
          </button></div>
        </>
      ) : (
        <>
          <p className="small muted" style={{ marginTop: 0 }}>
            Sign-in is not set up yet: IT has not issued the app registration.
          </p>
          <div><button className="primary" disabled>Sign in</button></div>
        </>
      )}
    </Card>
  );
}

/** Signed in, but IT has not given this account a role. */
export function NoRole({ name, onSignOut }: { name?: string; onSignOut: () => void }) {
  return (
    <Card title="You do not have access to EduForge yet">
      <p className="small muted" style={{ marginTop: 0 }}>
        {name ? `${name}, you are` : "You are"} signed in, but no role has been assigned to your
        account. Ask IT to assign you one, then sign in again.
      </p>
      <div><button onClick={onSignOut}>Sign out</button></div>
    </Card>
  );
}

/** Development only: the header sign-in. */
export default function Login({ onSignIn }: { onSignIn: (u: DevUser) => void }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const ok = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim());

  return (
    <Card title="Development sign-in">
      <form
        className="stack-tight"
        onSubmit={(e) => {
          e.preventDefault();
          if (!ok) return;
          const u = { email: email.trim(), name: name.trim() || email.trim().split("@")[0] };
          setUser(u);
          onSignIn(u);
        }}
      >
        <label className="lbl" htmlFor="dev-email">University email</label>
        <input id="dev-email" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus />
        <label className="lbl" htmlFor="dev-name">Name (as shown in the edit log)</label>
        <input id="dev-name" value={name} onChange={(e) => setName(e.target.value)} />
        <div><button className="primary" disabled={!ok}>Sign in</button></div>
        <p className="small muted" style={{ margin: 0 }}>
          Local development only. A hosted instance refuses to start in this mode.
        </p>
      </form>
    </Card>
  );
}
