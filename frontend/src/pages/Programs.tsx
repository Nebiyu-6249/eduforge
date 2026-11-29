import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../components/Icon";
import { api, ApiError } from "../api";
import { fmtPct } from "../components/util";

/* Reports: what a program coordinator opens.
   Three tabs, because they are three different questions: how the program is
   covered across its courses, how one course covers its own outcomes, and
   what to hand to an accreditation review. A read-only viewer sees the first
   and the last; question content is on neither. */

const SHORT: Record<string, string> = { high: "H", medium: "M", low: "L" };
const WORD: Record<string, string> = { high: "Strongly", medium: "Partly", low: "Lightly" };

type Tab = "program" | "course" | "export";

export default function Programs({ qa = false }: { qa?: boolean }) {
  const [tab, setTab] = useState<Tab>("program");
  const tabs: [Tab, string][] = qa
    ? [["program", "Program coverage"], ["export", "Export"]]
    : [["program", "Program coverage"], ["course", "Course coverage"], ["export", "Export"]];

  const [programs, setPrograms] = useState<{ id: number; name: string }[]>([]);
  const [pid, setPid] = useState<number | null>(null);
  const [terms, setTerms] = useState<string[]>([]);
  const [term, setTerm] = useState("");
  const [cov, setCov] = useState<any | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    (qa ? api.qaPrograms() : api.programs()).then((p) => {
      setPrograms(p);
      if (p.length) setPid(p[0].id);
    }).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)));
    api.terms(qa).then(setTerms).catch(() => setTerms([]));
  }, [qa]);

  useEffect(() => {
    if (pid == null) return;
    setCov(null);
    api.programCoverage(pid, term || undefined, qa)
      .then(setCov)
      .catch((e) => setErr(e instanceof ApiError ? e.message : String(e)));
  }, [pid, term, qa]);

  const pickers = { programs, pid, setPid, terms, term, setTerm };

  return (
    <div className="stack">
      <h1 className="page-title"><Icon name="coverage" size={26} /> Reports</h1>
      <div className="tabs" role="tablist" aria-label="Reports">
        {tabs.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""}
            onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      {err && <div className="error-box" role="alert">{err}</div>}

      {tab === "program" && <ProgramTab {...pickers} cov={cov} />}
      {tab === "course" && !qa && <CourseTab />}
      {tab === "export" && <ExportTab {...pickers} cov={cov} onError={setErr} />}
    </div>
  );
}

interface PickerProps {
  programs: { id: number; name: string }[];
  pid: number | null;
  setPid: (n: number) => void;
  terms: string[];
  term: string;
  setTerm: (s: string) => void;
}

// --------------------------------------------------------------------------
function Pickers({ programs, pid, setPid, terms, term, setTerm }: PickerProps) {
  return (
    <div className="row wrap">
      <div className="field-inline">
        <label className="lbl" htmlFor="pg">Program</label>
        <select id="pg" value={pid ?? ""} onChange={(e) => setPid(Number(e.target.value))} style={{ width: "auto" }}>
          {programs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </div>
      <div className="field-inline">
        <label className="lbl" htmlFor="tm">Term</label>
        <select id="tm" value={term} onChange={(e) => setTerm(e.target.value)} style={{ width: "auto" }}>
          <option value="">All terms</option>
          {terms.map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------
// Tab 1: the grid, where every cell can be opened
// --------------------------------------------------------------------------
function ProgramTab(props: PickerProps & { cov: any | null }) {
  const { cov, term } = props;
  const [basis, setBasis] = useState<"plos" | "abet">("plos");
  const [open, setOpen] = useState<{ course: any; plo: number } | null>(null);

  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>
        Which program outcomes each confirmed syllabus covers. Outcomes are matched by program and number;
        where two syllabuses word the same outcome differently, both wordings are below.
      </p>
      <Pickers {...props} />
      <div className="row wrap" role="group" aria-label="What to show">
        <button className={basis === "plos" ? "active" : ""} aria-pressed={basis === "plos"}
          onClick={() => setBasis("plos")}>How strongly it is covered</button>
        <button className={basis === "abet" ? "active" : ""} aria-pressed={basis === "abet"}
          onClick={() => setBasis("abet")}>Marked addressed (ABET)</button>
      </div>

      {!cov && <p className="muted">Loading…</p>}
      {cov && cov.courses.length === 0 && (
        <div className="empty">
          <h3>Nothing confirmed in this program yet</h3>
          <p>Confirm syllabuses from at least two courses in this program to compare them.</p>
        </div>
      )}
      {cov && cov.courses.length === 1 && (
        <div className="msg info" role="status">
          <Icon name="info" size={18} />
          <div className="grow">
            <strong>One course so far</strong>
            There is nothing to compare it with yet. Confirm a syllabus from another course in this program.
          </div>
        </div>
      )}

      {cov && cov.courses.length > 0 && (
        <>
          <div className="card flush">
            <table className="grid coverage">
              <caption className="sr-only">
                Program outcomes by course{term ? ` for ${term}` : ""}. Every cell opens its detail.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Course</th>
                  {cov.plos.map((p: any) => <th key={p.number} scope="col" className="c">Outcome {p.number}</th>)}
                </tr>
              </thead>
              <tbody>
                {cov.courses.map((c: any) => (
                  <tr key={c.course_version_id}>
                    <th scope="row">{c.code} <span className="small muted">{c.term}</span></th>
                    {cov.plos.map((p: any) => {
                      const cell = c.cells[String(p.number)];
                      const addressed = c.addressed.includes(p.number);
                      const show = basis === "abet"
                        ? (addressed ? "Yes" : "")
                        : (cell ? SHORT[cell.strength] : "") + (addressed ? " ✓" : "");
                      // The description is read out after the letter rather than
                      // replacing it, so what is heard contains what is seen.
                      const said = `${c.code}, outcome ${p.number}: ${
                        cell ? WORD[cell.strength] ?? "covered" : "not covered"}${addressed ? ", marked addressed" : ""}`;
                      return (
                        <td key={p.number} className={`c cov ${basis === "plos" && cell ? `s-${cell.strength}` : ""}`}>
                          <button className="cell-open" onClick={() => setOpen({ course: c, plo: p.number })}>
                            {show || <span className="muted" aria-hidden="true">—</span>}
                            <span className="sr-only">{said}</span>
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
                <tr className="totals">
                  <th scope="row">All courses</th>
                  {cov.plos.map((p: any) => {
                    const t = cov.totals?.find((x: any) => x.number === p.number);
                    return (
                      <td key={p.number} className="c small">
                        {basis === "abet"
                          ? `${t?.addressed_by ?? 0} of ${cov.courses.length}`
                          : `${t?.courses ?? 0} course${(t?.courses ?? 0) === 1 ? "" : "s"}`}
                        {basis === "plos" && t?.strongest_word ? <><br />{t.strongest_word}</> : null}
                      </td>
                    );
                  })}
                </tr>
              </tbody>
            </table>
          </div>

          <p className="small muted" style={{ margin: 0 }}>
            <strong>H</strong> strongly, <strong>M</strong> partly, <strong>L</strong> lightly; a tick is the
            syllabus&apos;s own &ldquo;addressed&rdquo; mark. The shading repeats the letter, it does not replace it.
          </p>

          {cov.uncovered.length > 0 && (
            <div className="msg warn" role="status">
              <Icon name="warning" size={18} />
              <div className="grow">
                <strong>
                  No course covers {cov.uncovered.length === 1 ? "one outcome" : `${cov.uncovered.length} outcomes`}
                </strong>
                Outcome {cov.uncovered.join(", ")} {cov.uncovered.length === 1 ? "is" : "are"} not mapped by any
                confirmed syllabus in this program.
              </div>
            </div>
          )}

          <details className="card">
            <summary><strong>How each syllabus words these outcomes</strong></summary>
            <div style={{ marginTop: 10 }}>
              {cov.plos.map((p: any) => (
                <div key={p.number} style={{ marginBottom: 10 }}>
                  <strong>Outcome {p.number}</strong>
                  {p.wordings.map((w: any, i: number) => (
                    <div key={i} className="small">{w.text} <span className="muted">— {w.courses.join(", ")}</span></div>
                  ))}
                  {p.wordings.length > 1 && (
                    <div className="small" style={{ color: "var(--warning)" }}>Worded differently across syllabuses.</div>
                  )}
                </div>
              ))}
            </div>
          </details>
        </>
      )}

      {open && <CellPanel course={open.course} plo={open.plo} onClose={() => setOpen(null)} />}
    </>
  );
}

// --------------------------------------------------------------------------
function CellPanel({ course, plo, onClose }: { course: any; plo: number; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);
  const cell = course.cells[String(plo)];

  useEffect(() => {
    opener.current = document.activeElement;
    ref.current?.querySelector<HTMLElement>("button")?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      (opener.current as HTMLElement | null)?.focus?.();
    };
  }, [onClose]);

  return (
    <div className="side-sheet" ref={ref} role="dialog" aria-labelledby="cell-title">
      <header>
        <div>
          <h2 id="cell-title">{course.code} · Outcome {plo}</h2>
          <p className="small muted" style={{ margin: 0 }}>{course.term}</p>
        </div>
        <button className="icon" onClick={onClose} aria-label="Close">Close</button>
      </header>
      <div className="body stack-tight">
        {cell?.program_outcome_text && <p className="small">{cell.program_outcome_text}</p>}
        <p>
          {cell
            ? <><strong>{WORD[cell.strength] ?? "Covered"}</strong> covered by this course.</>
            : <>This course maps no learning outcome to it.</>}
          {" "}
          {cell?.addressed
            ? "The syllabus also marks it as addressed."
            : "The syllabus does not mark it as addressed."}
        </p>

        {cell?.outcomes?.length > 0 && (
          <>
            <h3>Learning outcomes that map to it</h3>
            <ul className="plain">
              {cell.outcomes.map((o: any) => (
                <li key={o.number}>
                  <strong>Outcome {o.number}</strong>
                  {o.weight_pct ? <span className="muted"> · about {fmtPct(o.weight_pct)} of the grade</span> : null}
                  <div className="small">{o.text}</div>
                </li>
              ))}
            </ul>
          </>
        )}

        {cell?.assessments?.length > 0 && (
          <>
            <h3>What measures them</h3>
            <ul className="plain">
              {cell.assessments.map((a: any) => (
                <li key={a.name}>{a.name} <span className="muted">· about {fmtPct(a.weight_pct)} of the grade</span></li>
              ))}
            </ul>
            <p className="small muted" style={{ margin: 0 }}>
              An estimate: each assessment&apos;s weight is split evenly across the outcomes it maps to.
            </p>
          </>
        )}

        <Link to={`/v/${course.course_version_id}/syllabus`} className="btn">Open the syllabus</Link>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------
// Tab 2: one course, and where its question bank is thin
// --------------------------------------------------------------------------
function CourseTab() {
  const [courses, setCourses] = useState<any[]>([]);
  const [cv, setCv] = useState<number | null>(null);
  const [cov, setCov] = useState<any | null>(null);
  const [qc, setQc] = useState<any | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.list().then((xs) => {
      const confirmed = xs.filter((v) => v.status === "locked");
      setCourses(confirmed);
      if (confirmed.length) setCv(confirmed[0].id);
    }).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)));
  }, []);

  const load = useCallback(() => {
    if (cv == null) return;
    setCov(null);
    setQc(null);
    api.coverage(cv).then(setCov).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)));
    api.questionCoverage(cv).then(setQc).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)));
  }, [cv]);
  useEffect(load, [load]);

  if (!courses.length) {
    return (
      <div className="empty">
        <h3>No confirmed syllabus yet</h3>
        <p>Confirm a syllabus for the term and its coverage appears here.</p>
      </div>
    );
  }

  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>
        One course: how much of the grade each learning outcome carries, what measures it, and where no
        question has been written yet.
      </p>
      <div className="row wrap">
        <div className="field-inline">
          <label className="lbl" htmlFor="cc">Course</label>
          <select id="cc" value={cv ?? ""} onChange={(e) => setCv(Number(e.target.value))} style={{ width: "auto" }}>
            {courses.map((c) => <option key={c.id} value={c.id}>{c.course_code} · {c.term}</option>)}
          </select>
        </div>
      </div>
      {err && <div className="error-box" role="alert">{err}</div>}
      {!cov && <p className="muted">Loading…</p>}

      {cov && (
        <section className="card stack-tight">
          <h2>Grade weight per learning outcome</h2>
          <p className="small muted" style={{ marginTop: 0 }}>{cov.weight_note}</p>
          {/* A box that scrolls has to be reachable by keyboard, or the only
              way to read the right-hand columns is a mouse. */}
          <div className="scroll-x" tabIndex={0} role="region" aria-label="Grade weight per learning outcome">
            <table className="grid">
              <thead><tr><th>Number</th><th>Learning outcome</th><th>Weight</th><th>Measured by</th></tr></thead>
              <tbody>
                {cov.clos.map((c: any) => (
                  <tr key={c.number}>
                    <td>{c.number}</td>
                    <td>{c.text}</td>
                    <td style={{ color: c.weight_pct ? undefined : "var(--error)" }}>{fmtPct(c.weight_pct)}</td>
                    <td>{c.assessments.length
                      ? c.assessments.map((a: string) => <span key={a} className="chip">{a}</span>)
                      : <span className="muted">nothing</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {qc && (
        <section className="card stack-tight">
          <h2>Questions written so far</h2>
          <p className="small muted" style={{ marginTop: 0 }}>
            {qc.approved} approved question{qc.approved === 1 ? "" : "s"} in this course&apos;s bank, by learning
            outcome and by the kind of thinking they ask for.
          </p>
          <div className="scroll-x" tabIndex={0} role="region" aria-label="Questions written so far, by learning outcome">
            <table className="grid">
              <thead><tr><th>Outcome</th><th>Questions</th><th>Kinds of thinking</th><th /></tr></thead>
              <tbody>
                {qc.outcomes.map((o: any) => (
                  <tr key={o.number} className={o.questions === 0 ? "chk fail" : ""}>
                    <th scope="row">Outcome {o.number}<div className="small muted">{o.text}</div></th>
                    <td className="num">{o.questions}</td>
                    <td className="small">
                      {o.levels.length
                        ? o.levels.map((l: any) => <span key={l.level} className="chip">{l.level} {l.count}</span>)
                        : <span className="muted">none yet</span>}
                    </td>
                    <td>
                      {o.questions === 0 && (
                        <Link className="btn" to={`/v/${qc.course_version_id}/questions?outcome=${o.number}`}>
                          Write questions for this
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3>By week</h3>
          <div className="scroll-x" tabIndex={0} role="region" aria-label="Questions written so far, by week">
            <table className="grid">
              <thead><tr><th>Week</th><th>Topic</th><th>Questions</th><th /></tr></thead>
              <tbody>
                {qc.weeks.map((w: any) => (
                  <tr key={w.week_no} className={w.questions === 0 ? "chk fail" : ""}>
                    <th scope="row">{w.week_no}</th>
                    <td className="small">{(w.topics ?? []).join("; ")}</td>
                    <td className="num">{w.questions}</td>
                    <td>
                      {w.questions === 0 && (
                        <Link className="btn" to={`/v/${qc.course_version_id}/questions?week=${w.week_no}`}>
                          Write questions for this
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

// --------------------------------------------------------------------------
// Tab 3: what goes to a review
// --------------------------------------------------------------------------
function ExportTab(props: PickerProps & { cov: any | null; onError: (m: string | null) => void }) {
  const { pid, term, cov, onError } = props;
  const [busy, setBusy] = useState(false);

  async function get(format: "csv" | "pdf") {
    if (pid == null) return;
    setBusy(true);
    onError(null);
    try {
      await api.download(`/api/programs/${pid}/coverage/export`, `coverage.${format}`,
        { format, term: term || null });
    } catch (e) {
      onError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>
        The program&apos;s coverage as one file, for an accreditation review: the courses, the grid, the outcomes
        no course covers, and how each syllabus words them.
      </p>
      <Pickers {...props} />
      <section className="card stack-tight">
        <h2>Download</h2>
        <p className="small muted" style={{ marginTop: 0 }}>
          {cov
            ? `${cov.courses.length} confirmed syllabus${cov.courses.length === 1 ? "" : "es"} · ${cov.plos.length} program outcome${cov.plos.length === 1 ? "" : "s"}${term ? ` · ${term}` : " · all terms"}`
            : "Loading…"}
        </p>
        <div className="row wrap">
          <button className="primary" disabled={busy || pid == null} onClick={() => get("pdf")}>
            Download as PDF
          </button>
          <button disabled={busy || pid == null} onClick={() => get("csv")}>Download as CSV</button>
        </div>
        <p className="small muted" style={{ margin: 0 }}>Every download is recorded in the audit log.</p>
      </section>
    </>
  );
}

/** The whole app for a read-only QA/accreditation viewer: coverage and syllabuses, never questions or exams. */
export function QaApp({ name, onSignOut }: { name: string; onSignOut: () => void }) {
  const [syllabi, setSyllabi] = useState<any[]>([]);
  useEffect(() => {
    api.qaSyllabi().then(setSyllabi).catch(() => setSyllabi([]));
  }, []);
  return (
    <>
      <header className="topbar">
        <span className="brand">EduForge<small>Program coordinator (read-only)</small></span>
        <span className="spacer" />
        <span className="who">{name}</span>
        <button onClick={onSignOut}>Sign out</button>
      </header>
      <main className="stack">
        <Programs qa />
        <div className="card">
          <h2>Confirmed syllabuses</h2>
          <ul>{syllabi.map((s) => <li key={s.id}>{s.code} {s.title} · {s.term} · v{s.version_no}</li>)}</ul>
        </div>
      </main>
    </>
  );
}
