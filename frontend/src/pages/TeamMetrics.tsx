import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../components/Icon";
import { api, ApiError } from "../api";

/* The project team's evidence page (plan 2.11), not a teacher's screen.

   It has one job: say honestly whether the drafts are good enough for a
   faculty pilot. So a gate is met only when there is enough evidence to mean
   anything, every percentage carries the sample it came from, and every
   number can be opened to see the items behind it. */

interface Rate { rate: number | null; of: number; n: number }

const pct = (r: Rate | null | undefined) =>
  r == null || r.rate == null ? "—" : `${Math.round(r.rate * 100)}%`;
const sample = (r: Rate | null | undefined) =>
  r == null || !r.of ? "no data yet" : `of ${r.of}`;

export default function TeamMetrics() {
  const [m, setM] = useState<any | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [drill, setDrill] = useState<{ title: string; ids: number[] } | null>(null);

  const [course, setCourse] = useState("");
  const [type, setType] = useState("");
  const [version, setVersion] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [demo, setDemo] = useState(false);
  const [compare, setCompare] = useState(false);

  const query = useMemo(() => {
    const q = new URLSearchParams();
    if (course) q.set("course", course);
    if (type) q.set("item_type", type);
    if (version) q.set("prompt_version", version);
    if (since) q.set("since", since);
    if (until) q.set("until", until);
    if (demo) q.set("include_demo", "true");
    return q.toString();
  }, [course, type, version, since, until, demo]);

  const load = useCallback(() => {
    setBusy(true);
    api.teamMetrics(query)
      .then((x) => { setM(x); setErr(null); })
      .catch((e) => setErr(e instanceof ApiError ? e.message : String(e)))
      .finally(() => setBusy(false));
  }, [query]);
  useEffect(load, [load]);

  if (err) return <div className="error-box" role="alert">{err}</div>;
  if (!m) return <p className="muted">Loading…</p>;

  const open = (title: string, ids: number[]) => ids.length && setDrill({ title, ids });
  const g = m.gate2;

  return (
    <div className="stack">
      <h1 className="page-title"><Icon name="metrics" size={26} /> Project team: metrics</h1>
      <p className="muted" style={{ marginTop: 0 }}>
        Whether the drafts are good enough to put in front of faculty. Every percentage says how many it came
        from; click any number to see the questions behind it.
      </p>

      <div className={`gate ${g.met ? "ready" : ""}`}>
        <div className="grow">
          <strong>Gate 2: {g.met ? "met" : "not met"}</strong>
          <div>{g.say}</div>
          <div className="small">
            Target at least 70% of approved drafts needing only light edits (edit size up to {g.threshold}),
            over at least {g.needed} approved drafts.
          </div>
        </div>
      </div>

      <section className="card stack-tight">
        <h2>Narrow it down</h2>
        <div className="row wrap">
          <div className="field-inline">
            <label className="lbl" htmlFor="f-course">Course</label>
            <select id="f-course" value={course} onChange={(e) => setCourse(e.target.value)} style={{ width: "auto" }}>
              <option value="">All courses</option>
              {m.choices.courses.map((c: string) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <div className="field-inline">
            <label className="lbl" htmlFor="f-type">Kind</label>
            <select id="f-type" value={type} onChange={(e) => setType(e.target.value)} style={{ width: "auto" }}>
              <option value="">All kinds</option>
              {m.choices.types.map((t: string) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <div className="field-inline">
            <label className="lbl" htmlFor="f-ver">Prompt version</label>
            <select id="f-ver" value={version} onChange={(e) => setVersion(e.target.value)} style={{ width: "auto" }}>
              <option value="">All versions</option>
              {m.choices.prompt_versions.map((v: string) => <option key={v} value={v}>{v}</option>)}
            </select>
          </div>
        </div>
        <div className="row wrap">
          <div className="field-inline">
            <label className="lbl" htmlFor="f-from">From</label>
            <input id="f-from" type="date" value={since} onChange={(e) => setSince(e.target.value)} style={{ width: "auto" }} />
          </div>
          <div className="field-inline">
            <label className="lbl" htmlFor="f-to">To</label>
            <input id="f-to" type="date" value={until} onChange={(e) => setUntil(e.target.value)} style={{ width: "auto" }} />
          </div>
          <label className="check">
            <input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} />
            Include demo data
          </label>
          <label className="check">
            <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} />
            Compare prompt versions
          </label>
          <span className="grow" />
          <button onClick={() => api.download(`/api/team/metrics.csv${query ? `?${query}` : ""}`,
            "eduforge_team_metrics.csv")}>Download as CSV</button>
        </div>
        {m.demo_excluded && (
          <p className="small muted" style={{ margin: 0 }}>
            Drafts made by the demo seed are left out: they were approved by a script, so counting them would
            make every rate look perfect.
          </p>
        )}
        {busy && <p className="small muted" style={{ margin: 0 }}>Working it out…</p>}
      </section>

      <Section title="1 · Draft quality"
        note="How often a draft was approved, and how much it had to be changed first.">
        <div className="stats">
          <Stat label="Drafts" value={m.overall.drafts} onOpen={() => open("Every draft", m.overall.item_ids)} />
          <Stat label="Approved" value={m.overall.approved}
            onOpen={() => open("Approved drafts", m.overall.approved_ids)} />
          <Stat label="Rejected" value={m.overall.rejected}
            onOpen={() => open("Rejected drafts", m.overall.rejected_ids)} />
          <Stat label="Approval rate" value={pct(m.overall.approval)} note={sample(m.overall.approval)} />
          <Stat label="Light edits" value={pct(m.overall.light_edit)} note={sample(m.overall.light_edit)} />
          <Stat label="Median hours to review" value={m.overall.median_hours_to_review ?? "—"} />
        </div>
        <h3>How much drafts were changed</h3>
        <Histogram buckets={m.edit_size_histogram} />
        <h3>{compare ? "Prompt version against prompt version" : "Per kind, course and prompt version"}</h3>
        <GroupTable rows={compare
          ? Object.entries(m.by_prompt_version).map(([v, s]: any) => ({ type: "all", course: "all", prompt_version: v, ...s }))
          : m.by_group} onOpen={open} />
      </Section>

      <Section title="2 · Automatic checks"
        note="What the checks found, and how often a draft was approved in spite of one.">
        <div className="scroll-x" tabIndex={0} role="region" aria-label="Automatic checks">
          <table className="list">
            <thead><tr><th>Check</th><th>Ran</th><th>Passed</th><th>Warned</th><th>Failed</th></tr></thead>
            <tbody>
              {m.automatic_checks.checks.map((c: any) => (
                <tr key={c.check}>
                  <td>{c.label}{c.hard && <span className="small muted"> · must pass</span>}</td>
                  <td className="num">{c.ran}</td>
                  <td className="num">{pct(c.pass)} <span className="small muted">({c.pass.n})</span></td>
                  <td className="num">{pct(c.warn)} <span className="small muted">({c.warn.n})</span></td>
                  <td className="num">{pct(c.fail)} <span className="small muted">({c.fail.n})</span></td>
                </tr>
              ))}
              {m.automatic_checks.checks.length === 0 && (
                <tr><td colSpan={5} className="muted">No checks have run yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        <p>
          Approved in spite of a warning or a failed advisory check:{" "}
          <button className="link" onClick={() => open("Approved in spite of a check",
            m.automatic_checks.approved_despite.map((d: any) => d.item_id))}>
            {pct(m.automatic_checks.approved_despite_rate)} ({m.automatic_checks.approved_despite.length})
          </button>{" "}
          <span className="small muted">{sample(m.automatic_checks.approved_despite_rate)}</span>
        </p>
        {m.solvability.items > 0 && (
          <>
            <h3>Could a model solve it unaided?</h3>
            <ul className="plain">
              {m.solvability.verdicts.map((v: any) => (
                <li key={v.verdict}>
                  <button className="link" onClick={() => open(`Solvability: ${v.verdict}`, v.item_ids)}>
                    {v.verdict}: {v.count}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </Section>

      <Section title="3 · Syllabus extraction"
        note="What the syllabus checker found, and what teachers did about it.">
        <div className="stats">
          <Stat label="Syllabuses checked" value={m.extraction.syllabuses} />
          <Stat label="Findings" value={m.extraction.findings} />
          <Stat label="Median per syllabus" value={m.extraction.median_per_syllabus ?? "—"} />
        </div>
        <div className="scroll-x" tabIndex={0} role="region" aria-label="What the syllabus checker found">
          <table className="list">
            <thead><tr><th>Rule</th><th>Fixed</th><th>Kept with a reason</th><th>Still open</th></tr></thead>
            <tbody>
              {m.extraction.rules.map((r: any) => (
                <tr key={r.rule_id}>
                  <td className="code">{r.rule_id}</td>
                  <td className="num">{r.fixed}</td><td className="num">{r.kept}</td><td className="num">{r.open}</td>
                </tr>
              ))}
              {m.extraction.rules.length === 0 && <tr><td colSpan={4} className="muted">Nothing yet.</td></tr>}
            </tbody>
          </table>
        </div>
        {m.extraction.common_reasons.length > 0 && (
          <>
            <h3>Most common reasons for keeping a value</h3>
            <ul className="plain">
              {m.extraction.common_reasons.map((r: any, i: number) => (
                <li key={i}>{r.reason} <span className="muted">· {r.count}</span></li>
              ))}
            </ul>
          </>
        )}
      </Section>

      <Section title="4 · AI usage" note="What the model was asked, how fast it answered and what it cost.">
        <div className="stats">
          <Stat label="Calls" value={m.ai_usage.calls} />
          <Stat label="Errors" value={pct(m.ai_usage.errors)} note={sample(m.ai_usage.errors)} />
          <Stat label="Median answer" value={m.ai_usage.median_ms != null ? `${m.ai_usage.median_ms} ms` : "—"} />
          <Stat label="Slowest 5%" value={m.ai_usage.p95_ms != null ? `${m.ai_usage.p95_ms} ms` : "—"} />
        </div>
        <h3>Calls per day</h3>
        <Bars rows={m.ai_usage.per_day.map((d: any) => ({ label: d.date, value: d.count }))} />
        <h3>Tokens</h3>
        <div className="scroll-x" tabIndex={0} role="region" aria-label="Tokens by model">
          <table className="list">
            <thead><tr><th>Model</th><th>Tokens</th></tr></thead>
            <tbody>
              {m.ai_usage.tokens_by_model.map((t: any) => (
                <tr key={t.model}><td className="code">{t.model}</td><td className="num">{t.tokens}</td></tr>
              ))}
              {m.ai_usage.tokens_by_model.length === 0 && <tr><td colSpan={2} className="muted">No calls yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </Section>

      {m.marking.enabled && (
        <Section title="5 · Marking agreement"
          note="How close the suggested marks were to the ones faculty confirmed.">
          <div className="stats">
            <Stat label="Marks confirmed" value={m.marking.confirmed} />
            <Stat label="Same as suggested" value={pct(m.marking.agreement)} note={sample(m.marking.agreement)} />
            <Stat label="Mean difference" value={m.marking.mean_abs_diff ?? "—"} />
          </div>
          {m.marking.reasons.length > 0 && (
            <>
              <h3>Most common reasons given for a change</h3>
              <ul className="plain">
                {m.marking.reasons.map((r: any, i: number) => (
                  <li key={i}>{r.reason} <span className="muted">· {r.count}</span></li>
                ))}
              </ul>
            </>
          )}
        </Section>
      )}

      <Section title={`${m.marking.enabled ? "6" : "5"} · Why drafts were sent back`}
        note="What teachers wrote when they rejected a draft or asked for another.">
        {m.rejection_reasons.length === 0 && <p className="muted">None yet.</p>}
        <ul className="plain">
          {m.rejection_reasons.map((r: any, i: number) => (
            <li key={i}>
              {r.reason}{" "}
              <button className="link" onClick={() => open(`Question #${r.item_id}`, [r.item_id])}>
                question #{r.item_id}
              </button>
            </li>
          ))}
        </ul>
      </Section>

      {drill && <Drill title={drill.title} ids={drill.ids} onClose={() => setDrill(null)} />}
    </div>
  );
}

// --------------------------------------------------------------------------
function Section({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <section className="card stack-tight">
      <h2>{title}</h2>
      <p className="small muted" style={{ marginTop: 0 }}>{note}</p>
      {children}
    </section>
  );
}

function Stat({ label, value, note, onOpen }: {
  label: string; value: React.ReactNode; note?: string; onOpen?: () => void;
}) {
  return (
    <div className="stat">
      <div className="n">
        {onOpen ? <button className="link" onClick={onOpen}>{value}</button> : value}
      </div>
      <div className="t">{label}{note ? <span className="muted"> · {note}</span> : null}</div>
    </div>
  );
}

function Histogram({ buckets }: { buckets: { from: number; to: number; count: number }[] }) {
  const labels = ["untouched", "barely changed", "edited", "rewritten"];
  return <Bars rows={buckets.map((b, i) => ({ label: labels[i] ?? `${b.from}-${b.to}`, value: b.count }))} />;
}

/** A bar chart as inline SVG, with the same numbers as a table underneath. */
function Bars({ rows }: { rows: { label: string; value: number }[] }) {
  if (!rows.length) return <p className="muted small">Nothing to show yet.</p>;
  const max = Math.max(1, ...rows.map((r) => r.value));
  // Drawn at its own size and allowed to shrink, never to stretch: a viewBox
  // on its own would blow the labels up to fill whatever box it is given.
  const slot = 72, h = 110, pad = 12;
  const width = rows.length * slot + pad * 2;
  const height = h + 30;
  return (
    <>
      <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} className="bars" role="img"
        aria-label={rows.map((r) => `${r.label}: ${r.value}`).join(", ")}>
        {rows.map((r, i) => {
          const bar = Math.round((r.value / max) * h);
          const mid = pad + i * slot + slot / 2;
          return (
            <g key={r.label}>
              <rect x={mid - 18} y={h - bar} width="36" height={bar} rx="3" fill="var(--brand)" />
              <text x={mid} y={h + 16} textAnchor="middle" fontSize="11" fill="var(--muted)">{r.label}</text>
              {r.value > 0 && (
                <text x={mid} y={h - bar - 5} textAnchor="middle" fontSize="11" fill="var(--body)">{r.value}</text>
              )}
            </g>
          );
        })}
      </svg>
      <details>
        <summary className="small muted">Show as a table</summary>
        <table className="list" style={{ marginTop: 8 }}>
          <tbody>
            {rows.map((r) => <tr key={r.label}><td>{r.label}</td><td className="num">{r.value}</td></tr>)}
          </tbody>
        </table>
      </details>
    </>
  );
}

function GroupTable({ rows, onOpen }: { rows: any[]; onOpen: (title: string, ids: number[]) => void }) {
  return (
    <div className="scroll-x" tabIndex={0} role="region" aria-label="Draft quality per group">
      <table className="list">
        <thead>
          <tr>
            <th>Kind</th><th>Course</th><th>Prompt</th><th>Drafts</th><th>Approved</th>
            <th>Approval</th><th>Light edits</th><th>Median edit</th><th>Median h</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.type}-${r.course}-${r.prompt_version}`}>
              <td>{r.type}</td><td className="code">{r.course}</td><td className="code small">{r.prompt_version}</td>
              <td className="num">
                <button className="link" onClick={() => onOpen(`${r.type} · ${r.course}`, r.item_ids)}>{r.drafts}</button>
              </td>
              <td className="num">{r.approved}</td>
              <td className="num">{pct(r.approval)} <span className="small muted">({r.approval.of})</span></td>
              <td className="num">{pct(r.light_edit)} <span className="small muted">({r.light_edit.of})</span></td>
              <td className="num">{r.median_edit_size ?? "—"}</td>
              <td className="num">{r.median_hours_to_review ?? "—"}</td>
            </tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={9} className="muted">No drafts match these filters.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

// --------------------------------------------------------------------------
function Drill({ title, ids, onClose }: { title: string; ids: number[]; onClose: () => void }) {
  const [rows, setRows] = useState<any[] | null>(null);
  useEffect(() => {
    api.teamItems(ids).then(setRows).catch(() => setRows([]));
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [ids, onClose]);

  return (
    <div className="side-sheet" role="dialog" aria-labelledby="drill-title">
      <header>
        <div>
          <h2 id="drill-title">{title}</h2>
          <p className="small muted" style={{ margin: 0 }}>{ids.length} question{ids.length === 1 ? "" : "s"}</p>
        </div>
        <button className="icon" onClick={onClose} aria-label="Close">Close</button>
      </header>
      <div className="body">
        {!rows && <p className="muted">Loading…</p>}
        <ul className="plain">
          {(rows ?? []).map((r) => (
            <li key={r.id}>
              <Link to={`/v/${r.course_version_id}/questions?item=${r.id}`}>
                #{r.id} · {r.type_label}
              </Link>
              <span className="muted small"> · {r.status}</span>
              <div className="small">{r.summary}</div>
            </li>
          ))}
        </ul>
        {rows && rows.length === 0 && <p className="muted">Nothing to show.</p>}
      </div>
    </div>
  );
}
