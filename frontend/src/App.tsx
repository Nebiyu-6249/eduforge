import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation, useMatch, useNavigate } from "react-router-dom";
import { api, setUser, type DevUser } from "./api";
import {
  accessState, context, pickRole, refreshBearer, setBearer, signOut as signOutApi,
  signOutOfEntra, startEntra, type AccessState, type AuthContext, type DemoRole,
} from "./auth";
import Login, { AccessGate, EntraSignIn, NoRole, RolePicker } from "./pages/Login";
import Activity from "./components/Activity";
import Icon from "./components/Icon";
import Blackboard from "./pages/Blackboard";
import Builder from "./pages/Builder";
import Courses from "./pages/Courses";
import Dashboard from "./pages/Dashboard";
import Drafts from "./pages/Drafts";
import Grading from "./pages/Grading";
import Materials from "./pages/Materials";
import Programs, { QaApp } from "./pages/Programs";
import QuizFlow from "./pages/QuizFlow";
import QuizList from "./pages/QuizList";
import QuizPage from "./pages/QuizPage";
import TeamMetrics from "./pages/TeamMetrics";
import Version from "./pages/Version";
import type { AppNotification, SearchHit, Status } from "./types";

/** Fired by pages that change a course's state, so the sidebar and bell refresh. */
export const VERSION_CHANGED = "eduforge:version-changed";

interface CourseCtx {
  id: number;
  code: string | null;
  title: string | null;
  term: string | null;
  status: Status;
}

/** Page names a teacher reads, used for the breadcrumb. */
const SUBPAGES: Record<string, string> = {
  "": "Syllabus",
  materials: "Slides and materials",
  questions: "Question bank",
  quiz: "Quizzes and exams",
  grading: "Marking",
  blackboard: "Blackboard",
};

function useCourseCtx(id: number | null): CourseCtx | null {
  const [ctx, setCtx] = useState<CourseCtx | null>(null);
  useEffect(() => {
    if (!id) {
      setCtx(null);
      return;
    }
    const load = () =>
      api
        .get(id)
        .then((v) => setCtx({ id, code: v.record.course.code, title: v.record.course.title, term: v.record.offering.term, status: v.status }))
        .catch(() => setCtx(null));
    load();
    window.addEventListener(VERSION_CHANGED, load);
    return () => window.removeEventListener(VERSION_CHANGED, load);
  }, [id]);
  return ctx && ctx.id === id ? ctx : null;
}

// --------------------------------------------------------------------------
function Sidebar({ isTeam, ctx, gradingOn, lmsOn, onNavigate }: {
  isTeam: boolean; ctx: CourseCtx | null; gradingOn: boolean; lmsOn: boolean; onNavigate: () => void;
}) {
  const confirmed = ctx?.status === "locked" || ctx?.status === "superseded";
  const item = (to: string, icon: string, label: string, opts: { end?: boolean; disabled?: string } = {}) =>
    opts.disabled ? (
      <span className="nav-item disabled" title={opts.disabled} aria-disabled="true" key={to}>
        <Icon name={icon} /> <span>{label}</span>
      </span>
    ) : (
      <NavLink to={to} end={opts.end} className="nav-item" onClick={onNavigate} key={to}>
        <Icon name={icon} /> <span>{label}</span>
      </NavLink>
    );
  const needConfirm = "Confirm the syllabus first";

  return (
    <nav className="sidebar" aria-label="Main">
      {item("/", "dashboard", "Dashboard", { end: true })}
      {item("/courses", "courses", "My courses")}
      {item("/questions", "bank", "All questions")}
      {gradingOn && item("/grading", "grading", "Marking (all courses)")}
      {item("/reports", "reports", "Reports")}
      {isTeam && item("/team/metrics", "metrics", "Team metrics")}

      {ctx && (
        <div className="side-course">
          <div className="side-course-head">
            <span className="code">{ctx.code ?? "Course"}</span>
            <span className="side-term">{ctx.term ?? ""}</span>
          </div>
          {item(`/v/${ctx.id}`, "review", "Overview", { end: true })}
          {item(`/v/${ctx.id}/syllabus`, "file", "Syllabus")}
          {item(`/v/${ctx.id}/quiz`, "quiz", "Quizzes and exams", { disabled: confirmed ? undefined : needConfirm })}
          {item(`/v/${ctx.id}/questions`, "bank", "Question bank", { disabled: confirmed ? undefined : needConfirm })}
          {item(`/v/${ctx.id}/materials`, "materials", "Slides and materials", { disabled: confirmed ? undefined : needConfirm })}
          {gradingOn && item(`/v/${ctx.id}/grading`, "grading", "Marking", { disabled: ctx.status === "locked" ? undefined : needConfirm })}
          {lmsOn && item(`/v/${ctx.id}/blackboard`, "lms", "Blackboard", { disabled: ctx.status === "locked" ? undefined : needConfirm })}
        </div>
      )}
    </nav>
  );
}

// --------------------------------------------------------------------------
function Breadcrumbs({ ctx }: { ctx: CourseCtx | null }) {
  const loc = useLocation();
  const m = /^\/v\/\d+\/?([a-z]*)\/?([a-z0-9]*)/.exec(loc.pathname);
  const crumbs: { to?: string; label: string }[] = [{ to: "/", label: "Dashboard" }];
  if (m) {
    crumbs.push({ to: "/courses", label: "My courses" });
    const sub = m[1] ?? "";
    // Until the course is loaded there is nothing true to say, and the word
    // "Course" reads like a page that does not exist. Leave the crumb out and
    // let it appear with the code.
    const course = ctx?.code ? `${ctx.code} ${ctx.term ?? ""}`.trim() : null;
    if (course) crumbs.push(sub ? { to: `/v/${ctx?.id ?? ""}`, label: course } : { label: course });
    if (sub && m[2] && sub === "quiz") {
      crumbs.push({ to: `/v/${ctx?.id ?? ""}/quiz`, label: SUBPAGES.quiz });
      crumbs.push({ label: m[2] === "new" ? "New quiz or exam" : "Quiz" });
    } else if (sub) crumbs.push({ label: SUBPAGES[sub] ?? sub });
  } else if (loc.pathname.startsWith("/courses")) crumbs.push({ label: "My courses" });
  else if (loc.pathname.startsWith("/questions")) crumbs.push({ label: "All questions" });
  else if (loc.pathname.startsWith("/grading")) crumbs.push({ label: "Marking (all courses)" });
  else if (loc.pathname.startsWith("/reports")) crumbs.push({ label: "Reports" });
  else if (loc.pathname.startsWith("/team")) crumbs.push({ label: "Team metrics" });
  if (crumbs.length === 1) return null;

  return (
    <nav className="crumbband" aria-label="Breadcrumb">
      <ol>
        {crumbs.map((c, i) => (
          <li key={i} aria-current={i === crumbs.length - 1 ? "page" : undefined}>
            {c.to && i < crumbs.length - 1 ? <Link to={c.to}>{c.label}</Link> : <span>{c.label}</span>}
          </li>
        ))}
      </ol>
    </nav>
  );
}

// --------------------------------------------------------------------------
function useNarrow(px = 600): boolean {
  const q = `(max-width: ${px}px)`;
  const [narrow, setNarrow] = useState(() => window.matchMedia?.(q).matches ?? false);
  useEffect(() => {
    const m = window.matchMedia?.(q);
    if (!m) return;
    const on = () => setNarrow(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, [q]);
  return narrow;
}

function SearchBox() {
  const narrow = useNarrow();
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const nav = useNavigate();
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (q.trim().length < 2) {
      setHits(null);
      return;
    }
    const t = setTimeout(() => api.search(q).then(setHits).catch(() => setHits([])), 250);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setHits(null);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, []);

  return (
    <div className="search" ref={box}>
      <label className="sr-only" htmlFor="site-search">Search courses and questions</label>
      <Icon name="search" size={16} />
      <input id="site-search" type="search" value={q} placeholder={narrow ? "Search" : "Search courses and questions"}
        autoComplete="off"
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") { setQ(""); setHits(null); } }} />
      {hits && (
        <div className="search-results" role="listbox" aria-label="Search results">
          {hits.length === 0 ? (
            <p className="none muted small">Nothing matched “{q}”. Search finds your course codes and titles,
              and the text of questions you have approved.</p>
          ) : hits.map((h, i) => (
            <a key={i} href={h.href} onClick={(e) => { e.preventDefault(); setQ(""); setHits(null); nav(h.href); }}>
              <span className="kind">{h.kind === "course" ? "Course" : "Question"}</span>
              <div>{h.title}</div>
              <div className="small muted">{h.subtitle}</div>
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------
function Bell() {
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState<AppNotification[]>([]);
  const nav = useNavigate();
  const box = useRef<HTMLDivElement>(null);

  const load = () => api.notifications().then(setNotes).catch(() => setNotes([]));
  useEffect(() => {
    load();
    window.addEventListener(VERSION_CHANGED, load);
    return () => window.removeEventListener(VERSION_CHANGED, load);
  }, []);
  useEffect(() => {
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, []);

  const unread = notes.filter((n) => !n.read).length;
  return (
    <div className="bell" ref={box}>
      <button className="ghost" aria-expanded={open} aria-haspopup="true"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        onClick={() => setOpen(!open)}>
        <Icon name="bell" size={20} />
        {unread > 0 && <span className="dot" aria-hidden="true">{unread}</span>}
      </button>
      {open && (
        <div className="popover">
          <header>
            <h3>Notifications</h3>
            {unread > 0 && (
              <button className="link" onClick={() => api.markNotificationsRead().then(load)}>Mark all as read</button>
            )}
          </header>
          <div className="list">
            {notes.length === 0 ? (
              <p className="empty-note">Nothing needs your attention right now.</p>
            ) : notes.map((n) => (
              <a key={n.key} href={n.href} className={n.read ? "" : "unread"}
                onClick={(e) => {
                  e.preventDefault();
                  setOpen(false);
                  api.markNotificationsRead([n.key]).then(load).catch(() => undefined);
                  nav(n.href);
                }}>
                <strong>{n.title}</strong>
                <span className="small muted">{n.body}</span>
              </a>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------
/* The metrics page is the project team's evidence, not a teacher's screen, so
   it sits under the profile menu rather than in the main menu. */
function Profile({ user, role, isTeam, roles, onPickRole, onSignOut }: {
  user: DevUser; role: string; isTeam: boolean;
  /** The demo's other roles, offered here at phone width where the top bar
      has no room for the switcher. Empty when there is nothing to switch. */
  roles: DemoRole[]; onPickRole: (role: string) => void; onSignOut: () => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const initials = (user.name || user.email).split(/\s+/).slice(0, 2).map((p) => p[0]).join("").toUpperCase();
  useEffect(() => {
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, []);
  return (
    <div className="profile" ref={box}>
      <button className="ghost row" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}>
        <span className="avatar" aria-hidden="true">{initials}</span>
        <span className="who"><b>{user.name}</b><span>{role}</span></span>
        {/* The name and role are hidden at phone width, so the button needs a
            name of its own that is always there. */}
        <span className="sr-only">Account menu</span>
      </button>
      {open && (
        <div className="popover" style={{ width: 230 }}>
          <div className="list">
            {isTeam && (
              <Link to="/team/metrics" onClick={() => setOpen(false)}>
                <strong>Project team: metrics</strong>
                Evidence that the drafts are good enough for a pilot
              </Link>
            )}
            {roles.length > 1 && (
              <div className="pop-roles">
                <p className="lbl" id="pop-roles-lbl">Looking as</p>
                <div role="group" aria-labelledby="pop-roles-lbl">
                  {roles.map((r) => (
                    <button key={r.role} className="pop-role" aria-current={r.label === role ? "true" : undefined}
                      onClick={() => { setOpen(false); onPickRole(r.role); }}>
                      {r.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <a href="#sign-out" onClick={(e) => { e.preventDefault(); onSignOut(); }}><strong>Sign out</strong></a>
          </div>
        </div>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------
/** Change role without signing out. Only on the demo, where there is no
    password and seeing the tool from more than one side is the point. */
function RoleSwitcher({ roles, current, onPicked }: {
  roles: DemoRole[]; current: string[]; onPicked: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const now = roles.find((r) => current.includes(r.role));
  return (
    <div className="field-inline switcher">
      <label className="lbl" htmlFor="role-switch">Looking as</label>
      <select id="role-switch" value={now?.role ?? ""} disabled={busy}
        onChange={async (e) => {
          setBusy(true);
          try {
            await pickRole(e.target.value);
            onPicked();
          } finally {
            setBusy(false);
          }
        }}>
        {roles.map((r) => <option key={r.role} value={r.role}>{r.label}</option>)}
      </select>
    </div>
  );
}

// --------------------------------------------------------------------------
export default function App() {
  const [state, setState] = useState<AccessState | null>(null);
  const [who, setWho] = useState<AuthContext | null>(null);
  const [devUser, setDevUser] = useState<DevUser | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [gradingOn, setGradingOn] = useState(false);
  const [lmsOn, setLmsOn] = useState(false);
  const [navOpen, setNavOpen] = useState(false);

  const signedIn = who?.signed_in === true;
  const user: DevUser | null = signedIn
    ? { email: who?.email ?? "", name: who?.name ?? "" }
    : null;
  const isTeam = who?.can?.metrics === true;
  const roleLabel = who?.role_labels?.[0] ?? "Teacher";
  const coordinatorOnly = signedIn && who?.can?.reports === true && who?.can?.courses === false;

  const vMatch = useMatch("/v/:id/*");
  const ctx = useCourseCtx(signedIn && vMatch ? Number(vMatch.params.id) : null);

  const load = useCallback(async () => {
    try {
      const s = await accessState();
      setState(s);
      setUnreachable(false);
      // Behind the access code nothing else answers, so asking who is signed
      // in would only collect a 403 that means "show the code box".
      if (s.code_required) {
        setWho(null);
        return;
      }
      // MSAL is fetched only when Entra is the mode, and a token is put in
      // place before anything asks the API who is signed in.
      if (s.mode === "entra" && s.entra?.configured) {
        await startEntra(s.entra);
        await refreshBearer(s.entra);
      }
      setWho(await context());
    } catch {
      setUnreachable(true);
    }
  }, []);
  useEffect(() => { void load(); }, [load, devUser]);

  useEffect(() => {
    if (!signedIn) return;
    api.gradingStatus().then((s) => setGradingOn(s.enabled)).catch(() => setGradingOn(false));
    api.lmsStatus().then((s) => setLmsOn(s.mode !== "off")).catch(() => setLmsOn(false));
  }, [signedIn]);

  const mode = state?.mode ?? null;
  const notice = who?.notice ?? state?.notice ?? null;

  if ((mode === null && !unreachable) || unreachable)
    return (
      <div className="splash" role={unreachable ? "alert" : "status"}>
        <div className="splash-card">
          <div className="brandmark big">EF</div>
          <h1>EduForge</h1>
          {unreachable ? (
            <>
              <p>The server did not answer. If it was asleep it may need another moment.</p>
              <button className="primary" onClick={() => window.location.reload()}>Try again</button>
            </>
          ) : (
            <>
              <div className="spinner" aria-hidden="true" />
              <p className="muted">Starting up. A sleeping prototype server can take up to a minute.</p>
            </>
          )}
        </div>
      </div>
    );
  const signOut = () => {
    if (mode === "entra") {
      void signOutOfEntra();
      setBearer(null);
    }
    setUser(null);
    setDevUser(null);
    void signOutApi().then(load);
  };

  if (state?.code_required || who?.code_required) {
    return <AccessGate onEntered={() => void load()} />;
  }
  if (!signedIn) {
    if (who?.error === "no_role") return <NoRole name={who.name} onSignOut={signOut} />;
    if (mode === "entra" && state) return <EntraSignIn state={state} />;
    if (mode === "demo" && state) return <RolePicker state={state} onPicked={() => void load()} />;
    return <Login onSignIn={(u) => setDevUser(u)} />;
  }
  if (coordinatorOnly) {
    return <QaApp name={user?.name ?? ""} onSignOut={signOut} />;
  }

  return (
    <div className={`shell ${navOpen ? "nav-open" : ""}`}>
      <a href="#main" className="skip">Skip to content</a>
      <header className="topbar">
        <button className="menu-btn" aria-label="Show the menu" aria-expanded={navOpen} onClick={() => setNavOpen(!navOpen)}>
          <Icon name="menu" size={22} />
        </button>
        <Link to="/" className="brand">
          <span className="brandmark">EF</span>
          <span>EduForge<small>AURAK teaching tools</small></span>
        </Link>
        <SearchBox />
        <span className="spacer" />
        <Activity />
        <Bell />
        {who?.switching && state?.demo && (
          <RoleSwitcher roles={state.demo.roles} current={who.roles ?? []} onPicked={() => void load()} />
        )}
        <Profile user={user!} role={roleLabel} isTeam={isTeam}
          roles={who?.switching && state?.demo ? state.demo.roles : []}
          onPickRole={(r) => { void pickRole(r).then(load); }} onSignOut={signOut} />
      </header>
      <Sidebar isTeam={isTeam} ctx={ctx} gradingOn={gradingOn} lmsOn={lmsOn} onNavigate={() => setNavOpen(false)} />
      <div className="scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />
      <div className="content">
        <Breadcrumbs ctx={ctx} />
        {notice && <div className="notice-bar" role="note"><Icon name="info" size={16} /> {notice}</div>}
        <main id="main">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/courses" element={<Courses />} />
            <Route path="/questions" element={<Courses pick="questions" />} />
            <Route path="/grading" element={<Courses pick="grading" />} />
            <Route path="/reports" element={<Programs />} />
            <Route path="/v/:id" element={<Version />} />
            <Route path="/v/:id/syllabus" element={<Version tab="syllabus" />} />
            <Route path="/v/:id/quiz" element={<QuizList />} />
            <Route path="/v/:id/quiz/new" element={<QuizFlow />} />
            <Route path="/v/:id/quiz/:formId" element={<QuizPage />} />
            <Route path="/v/:id/questions" element={<Drafts />} />
            <Route path="/v/:id/materials" element={<Materials />} />
            <Route path="/v/:id/grading" element={<Grading />} />
            <Route path="/v/:id/blackboard" element={<Blackboard />} />
            {/* The detailed builder: reached from "Advanced" on the quiz page. */}
            <Route path="/v/:id/builder" element={<Builder />} />
            <Route path="/programs" element={<Programs />} />
            <Route path="/team/metrics" element={<TeamMetrics />} />
          </Routes>
        </main>
        <footer className="footbar">
          EduForge · American University of Ras Al Khaimah · everything the tool writes stays a draft until a
          named teacher approves it
        </footer>
      </div>
    </div>
  );
}
