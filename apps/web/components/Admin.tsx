"use client";
import { QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { CATEGORY_ORDER, COLOR, DOT, LABEL, STATE, TONE } from "@/lib/categories";
import { age, clock, count, duration } from "@/lib/format";
import type { CategoryId, SourceState } from "@/lib/types";
import { makeClient } from "./Atlas";
import { Glyph, Logo } from "./Glyph";
import { useCategories, useNow } from "./hooks";
import { Switch } from "./TopBar";

interface AdminSource {
  id: string; name: string; organization: string; category: CategoryId; adapter: string; license_name: string; license_tier: string; coverage: string | null; managed: boolean; enabled: boolean;
  interval_sec: number; min_interval_sec: number; state: SourceState | null; consecutive_failures: number; last_attempt_at: string | null; last_success_at: string | null; next_run_at: string | null;
  quarantined_at: string | null; last_error: string | null; latency_ms: number | null; runs_total: number; failures_total: number; observations: number; allowed_hosts: string[]; terms_url: string | null; media_policy: string;
  day: { runs: number; errors: number; rejected: number; duplicates: number };
}
interface Run { id: number; started_at: string; status: string; fetched: number; upserted: number; rejected: number; duplicates: number; latency_ms: number; bytes: number; error: string | null }
type Call = <T>(path: string, method?: string, body?: unknown) => Promise<T>;
const Auth = createContext<{ call: Call; signOut: () => void }>({ call: async () => { throw new Error("signed out"); }, signOut: () => {} });
const TABS = [["sources", "Sources"], ["add", "Add a source"], ["takedowns", "Removal requests"], ["blocklist", "Blocklist"], ["audit", "Audit log"]] as const;
type Tab = (typeof TABS)[number][0];
const stateOf = (s: AdminSource): SourceState => (s.enabled ? (s.state ?? "pending") : "disabled");

export function Admin() {
  const [client] = useState(makeClient), [token, setToken] = useState<string | null>(null), [checked, setChecked] = useState(false);
  useEffect(() => { setToken(sessionStorage.getItem("atlas-admin")); setChecked(true); }, []);
  const signOut = () => { sessionStorage.removeItem("atlas-admin"); client.clear(); setToken(null); };
  const call: Call = async (path, method = "GET", body) => {
    try { return await api(`/admin${path}`, { method, headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined }); }
    catch (e) { if (e instanceof ApiError && e.status === 401) signOut(); throw e; }
  };
  if (!checked) return null;
  return (
    <QueryClientProvider client={client}>
      <Auth.Provider value={{ call, signOut }}>{token ? <Console /> : <SignIn done={(t) => { sessionStorage.setItem("atlas-admin", t); setToken(t); }} />}</Auth.Provider>
    </QueryClientProvider>
  );
}

function SignIn({ done }: { done: (t: string) => void }) {
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  async function submit(t: string) {
    setBusy(true); setError("");
    try { await api("/admin/overview", { headers: { Authorization: `Bearer ${t}` } }); done(t); } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  return (
    <main className="grid h-dvh place-items-center p-4">
      <form className="panel w-full max-w-90 rounded-md border border-line-strong p-6" onSubmit={(e) => { e.preventDefault(); void submit(String(new FormData(e.currentTarget).get("token"))); }}>
        <div className="flex items-center gap-2.5"><Logo /><h1 className="text-[17px] font-semibold">Source administration</h1></div>
        <label htmlFor="token" className="mb-1.5 mt-5 block text-soft">Admin token</label>
        <input id="token" name="token" type="password" required autoComplete="current-password" className="field" />
        <p className="mt-2 text-mute">The ADMIN_TOKEN value from the server’s environment. It is kept until you close this tab.</p>
        {error && <p role="alert" className="mt-3 text-bad">{error}</p>}
        <div className="mt-5 flex gap-2"><button className="btn flex-1" disabled={busy}>{busy ? "Checking" : "Sign in"}</button><a className="btn" href="/">Back to map</a></div>
      </form>
    </main>
  );
}

function useAdmin<T>(key: string, path: string, every = 15_000) { const { call } = useContext(Auth); return useQuery({ queryKey: ["admin", key], queryFn: () => call<T>(path), refetchInterval: every }); }
function useAct() {
  const { call } = useContext(Auth), qc = useQueryClient(), [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const act = async (ok: string, path: string, method: string, body?: unknown) => {
    try { await call(path, method, body); setMsg({ text: ok }); void qc.invalidateQueries({ queryKey: ["admin"] }); return true; } catch (e) { setMsg({ text: (e as Error).message, bad: true }); return false; }
  };
  return { act, note: msg && <p role="status" className={`mb-3 ${msg.bad ? "text-bad" : "text-ok"}`}>{msg.text}</p> };
}

function Console() {
  const [tab, setTab] = useState<Tab>("sources"), { signOut } = useContext(Auth), q = useAdmin<{ sources: AdminSource[]; open_takedowns: number }>("overview", "/overview");
  return (
    <div className="flex h-dvh flex-col">
      <header className="panel flex flex-none flex-wrap items-center gap-x-4 border-b border-line px-4"><a href="/" className="flex h-12 items-center gap-2" title="Back to map"><Logo /><span className="font-semibold max-lg:hidden">Source administration</span></a>
        <nav className="scroll order-last flex overflow-x-auto max-md:w-full md:order-none" aria-label="Sections">{TABS.map(([id, l]) => <button key={id} aria-current={tab === id ? "page" : undefined} onClick={() => setTab(id)} className={`h-12 flex-none border-b-2 px-3 ${tab === id ? "border-ink" : "border-transparent text-soft hover:text-ink"}`}>{l}{id === "takedowns" && !!q.data?.open_takedowns && <span className="num ml-1.5 text-warn">{q.data.open_takedowns}</span>}</button>)}</nav>
        <button className="btn ml-auto" onClick={signOut}>Sign out</button></header>
      <main className="scroll min-h-0 flex-1 p-4 md:p-6"><div className="mx-auto max-w-330">
        {tab === "sources" ? (q.error ? <p className="text-bad">{q.error.message}</p> : q.data ? <SourcesTab sources={q.data.sources} /> : <div className="sweep h-40 rounded-md bg-raised" />) : tab === "add" ? <AddTab done={() => setTab("sources")} /> : tab === "takedowns" ? <TakedownsTab /> : tab === "blocklist" ? <BlockTab /> : <AuditTab />}
      </div></main>
    </div>
  );
}

function SourcesTab({ sources }: { sources: AdminSource[] }) {
  const [open, setOpen] = useState<string | null>(null), [filter, setFilter] = useState<SourceState | "all">("all"), now = useNow(5000);
  const tally = sources.reduce<Partial<Record<SourceState, number>>>((a, s) => ({ ...a, [stateOf(s)]: (a[stateOf(s)] ?? 0) + 1 }), {});
  const shown = sources.filter((s) => filter === "all" || stateOf(s) === filter);
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-1.5" role="group" aria-label="Filter by state"><button className="btn" aria-pressed={filter === "all"} onClick={() => setFilter("all")}>All <span className="num">{sources.length}</span></button>
        {(Object.keys(STATE) as SourceState[]).map((s) => <button key={s} className="btn" disabled={!tally[s]} aria-pressed={filter === s} onClick={() => setFilter(s)}><i className={`size-1.5 rounded-full ${DOT[STATE[s].tone]}`} />{STATE[s].label} <span className="num">{tally[s] ?? 0}</span></button>)}</div>
      <div className="overflow-x-auto"><table className="w-full min-w-230 border-collapse text-left">
        <thead className="text-mute"><tr className="border-b border-line-strong">{["Source", "State", "Records", "Last success", "Next run", "Interval", "Latency", "Errors, 24 h", "On"].map((h) => <th key={h} className="py-2 pr-4 font-normal">{h}</th>)}</tr></thead>
        <tbody>{shown.map((s) => { const st = stateOf(s); return [
          <tr key={s.id} className="border-b border-line hover:bg-raised">
            <td className="py-2 pr-4"><button className="flex items-center gap-2 text-left" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? null : s.id)}><Glyph name="chevron" size={11} className={`text-mute transition-transform ${open === s.id ? "rotate-90" : ""}`} /><i className="size-1.5 flex-none rounded-full" style={{ background: COLOR[s.category] }} /><span>{s.name}<span className="block text-mute">{s.organization}</span></span></button></td>
            <td className={`pr-4 ${TONE[STATE[st].tone]}`}>{STATE[st].label}{s.consecutive_failures > 0 && <span className="block text-mute">{s.consecutive_failures} in a row</span>}</td>
            <td className="num pr-4">{count(s.observations)}</td><td className="num pr-4">{s.last_success_at ? age(s.last_success_at, now) : "never"}</td>
            <td className="num pr-4 text-soft">{!s.enabled || !s.next_run_at ? "" : Date.parse(s.next_run_at) < now ? "due" : `in ${duration(Math.round((Date.parse(s.next_run_at) - now) / 1000))}`}</td>
            <td className="num pr-4">{duration(s.interval_sec)}</td><td className="num pr-4">{s.latency_ms ? `${count(Math.round(s.latency_ms))} ms` : ""}</td>
            <td className={`num pr-4 ${s.day.errors ? "text-warn" : "text-soft"}`}>{s.day.errors} of {s.day.runs}</td><td><Enable s={s} /></td>
          </tr>, open === s.id && <tr key={`${s.id}-d`} className="border-b border-line bg-panel"><td colSpan={9} className="p-4"><SourceDetail s={s} /></td></tr>]; })}</tbody>
      </table></div>
    </>
  );
}
function Enable({ s }: { s: AdminSource }) { const { act } = useAct(); return <Switch on={s.enabled} label={`${s.name} enabled`} onChange={(v) => void act("Saved", `/sources/${s.id}`, "PATCH", { enabled: v })} />; }

function SourceDetail({ s }: { s: AdminSource }) {
  const runs = useAdmin<{ runs: Run[] }>(`runs-${s.id}`, `/sources/${s.id}/runs?limit=12`), { act, note } = useAct(), [interval, setIv] = useState(String(s.interval_sec)), [removing, setRemoving] = useState(false);
  return (
    <div className="grid gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <div>{note}
        <dl className="grid grid-cols-[7rem_minmax(0,1fr)] gap-y-1 text-soft"><dt className="text-mute">Licence</dt><dd>{s.license_name}</dd><dt className="text-mute">Coverage</dt><dd>{s.coverage ?? "Not stated"}</dd><dt className="text-mute">Allowed hosts</dt><dd className="num break-all text-[12px]">{s.allowed_hosts.join(", ") || "none"}</dd><dt className="text-mute">Media</dt><dd>{s.media_policy.replace("_", " ")}</dd><dt className="text-mute">Runs</dt><dd className="num">{count(s.runs_total)}, {count(s.failures_total)} failed</dd><dt className="text-mute">Rejected, 24 h</dt><dd className="num">{count(s.day.rejected)}</dd><dt className="text-mute">Duplicates, 24 h</dt><dd className="num">{count(s.day.duplicates)}</dd></dl>
        {s.last_error && <p className="mt-3 break-words text-warn">{s.last_error}</p>}
        <form className="mt-4" onSubmit={(e) => { e.preventDefault(); void act("Interval saved", `/sources/${s.id}`, "PATCH", { interval_sec: Number(interval) }); }}>
          <label className="mb-1.5 block text-soft" htmlFor={`iv-${s.id}`}>Seconds between runs, {count(s.min_interval_sec)} or more</label><div className="flex gap-1.5"><input id={`iv-${s.id}`} className="field num" type="number" min={s.min_interval_sec} value={interval} onChange={(e) => setIv(e.target.value)} /><button className="btn">Save</button></div></form>
        <div className="mt-3 flex flex-wrap gap-1.5"><button className="btn" onClick={() => void act("Scheduled for the earliest time the provider allows", `/sources/${s.id}/retry`, "POST")}><Glyph name="refresh" size={13} />{s.state === "quarantined" ? "Lift quarantine and retry" : "Run again soon"}</button><button className="btn !text-bad" onClick={() => setRemoving(!removing)}>Remove source</button></div>
        {removing && <form className="mt-3 rounded-md border border-bad/50 p-3" onSubmit={(e) => { e.preventDefault(); void act("Removed", `/sources/${s.id}?reason=${encodeURIComponent(String(new FormData(e.currentTarget).get("reason")))}`, "DELETE"); }}><p>This deletes {count(s.observations)} records and their history, and blocks the source from coming back.</p><label className="mb-1 mt-2 block text-soft" htmlFor={`rm-${s.id}`}>Reason, kept in the audit log</label><input id={`rm-${s.id}`} name="reason" required minLength={5} className="field" /><button className="btn mt-2 !border-bad !text-bad">Delete records and block</button></form>}
      </div>
      <div className="min-w-0 overflow-x-auto"><h3 className="mb-2 font-medium">Recent runs</h3>{runs.data?.runs.length ? <table className="num w-full min-w-150 text-left text-[12px]"><thead className="text-mute"><tr>{["Started", "Result", "Fetched", "Stored", "Rejected", "Duplicate", "Time", "Size"].map((h) => <th key={h} className="pb-1 pr-3 font-normal">{h}</th>)}</tr></thead>
        <tbody>{runs.data.runs.map((r) => <tr key={r.id} className="border-t border-line align-top"><td className="py-1 pr-3">{clock(r.started_at, "utc", { seconds: true, date: true })}</td><td className={`pr-3 ${r.status === "error" ? "text-bad" : "text-ok"}`}>{r.status}{r.error && <span className="block max-w-80 whitespace-normal break-words text-soft">{r.error}</span>}</td><td className="pr-3">{count(r.fetched)}</td><td className="pr-3">{count(r.upserted)}</td><td className="pr-3">{count(r.rejected)}</td><td className="pr-3">{count(r.duplicates)}</td><td className="pr-3">{count(r.latency_ms)} ms</td><td>{count(Math.round(r.bytes / 1024))} kB</td></tr>)}</tbody></table> : <p className="text-soft">{runs.error?.message ?? (runs.isPending ? "Loading runs" : "This source has not run yet.")}</p>}</div>
    </div>
  );
}

const F = ({ id, label, hint, children, ...p }: { id: string; label: string; hint?: string; children?: React.ReactNode } & React.InputHTMLAttributes<HTMLInputElement>) => <div><label htmlFor={`f-${id}`} className="mb-1 block text-soft">{label}</label>{children ?? <input id={`f-${id}`} name={id} className="field" {...p} />}{hint && <p className="mt-1 text-mute">{hint}</p>}</div>;
function AddTab({ done }: { done: () => void }) {
  const { act, note } = useAct(), cats = useCategories(), [cat, setCat] = useState<CategoryId>("traffic_camera");
  const subs = cats.data?.categories.find((c) => c.id === cat)?.subcategories ?? [];
  async function submit(form: FormData) {
    const v = Object.fromEntries([...form].filter(([, x]) => x !== "")) as Record<string, unknown>;
    const hosts = String(v.image_hosts ?? "").split(",").map((h) => h.trim()).filter(Boolean);
    if (await act("Source added. It runs within a few seconds.", "/sources", "POST", { ...v, image_hosts: hosts, interval_sec: Number(v.interval_sec), min_interval_sec: Number(v.min_interval_sec), redistribution: v.redistribution === "on" })) setTimeout(done, 900);
  }
  return (
    <form className="max-w-190" onSubmit={(e) => { e.preventDefault(); void submit(new FormData(e.currentTarget)); }}>
      <h2 className="text-[17px] font-semibold">Add an approved GeoJSON feed</h2><p className="mb-5 mt-1 max-w-150 text-soft">For point feeds served over https as a GeoJSON FeatureCollection. Read the provider’s terms first: what you enter here is stored as the approval record. Other formats need an adapter in code.</p>
      <div className="grid gap-4 md:grid-cols-2">
        <F id="id" label="Source id" required pattern="[a-z][a-z0-9_]{1,47}" placeholder="city_road_cameras" /><F id="name" label="Name" required minLength={2} /><F id="organization" label="Organization" required minLength={2} /><F id="api_endpoint" label="Feed address" type="url" required placeholder="https://" />
        <F id="category" label="Layer"><select id="f-category" name="category" className="field" value={cat} onChange={(e) => setCat(e.target.value as CategoryId)}>{CATEGORY_ORDER.filter((c) => c !== "satellite").map((c) => <option key={c} value={c}>{LABEL[c]}</option>)}</select></F>
        <F id="subcategory" label="Type"><select id="f-subcategory" name="subcategory" className="field">{subs.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</select></F>
        <F id="name_field" label="Property holding the name" required placeholder="title" /><F id="id_field" label="Property holding the id" hint="Only if features have no id of their own" /><F id="time_field" label="Property holding the observation time" /><F id="heading_field" label="Property holding the heading" />
        <F id="source_type" label="Kind of record"><select id="f-source_type" name="source_type" className="field"><option value="static_location">Fixed location</option><option value="snapshot">Camera snapshot</option></select></F>
        <F id="media_policy" label="What the terms allow for images"><select id="f-media_policy" name="media_policy" className="field"><option value="none">No images</option><option value="link_only">Link only</option><option value="proxy">Relay through the Atlas</option></select></F>
        <F id="image_field" label="Property holding the image address" /><F id="image_hosts" label="Image hosts, separated by commas" />
        <F id="interval_sec" label="Seconds between runs" type="number" min={60} defaultValue={3600} required /><F id="min_interval_sec" label="Fastest the terms allow, in seconds" type="number" min={60} defaultValue={300} required />
        <F id="license_name" label="Licence" required placeholder="CC BY 4.0" /><F id="license_tier" label="Licence type"><select id="f-license_tier" name="license_tier" className="field"><option value="open_attribution">Open with attribution</option><option value="public_domain">Public domain</option><option value="open_share_alike">Open, share alike</option></select></F>
        <F id="terms_url" label="Address of the terms" type="url" required placeholder="https://" /><F id="attribution_url" label="Link for the attribution" type="url" required placeholder="https://" />
        <div className="md:col-span-2"><F id="attribution_text" label="Attribution text" required /></div>
        <div className="md:col-span-2"><F id="approval_basis" label="Basis for approval: which terms you read and what they permit"><textarea id="f-approval_basis" name="approval_basis" required minLength={20} rows={3} className="field" /></F></div>
      </div>
      <label className="my-4 flex items-start gap-2"><input type="checkbox" name="redistribution" required className="mt-0.5" />The terms allow this data to be shown to the public here.</label>{note}<button className="btn">Add source</button>
    </form>
  );
}

function TakedownsTab() {
  const q = useAdmin<{ requests: { id: number; observation_id: string | null; source_id: string | null; contact: string; reason: string; status: string; resolution: string | null; created_at: string }[] }>("takedowns", "/takedowns"), { act, note } = useAct();
  if (!q.data) return <p className="text-soft">{q.error?.message ?? "Loading requests"}</p>;
  return <>{note}{!q.data.requests.length && <p className="text-soft">No removal requests. They arrive from “Report or request removal” in the map’s detail panel.</p>}<ul className="space-y-3">{q.data.requests.map((t) => (
    <li key={t.id} className="rounded-md border border-line p-4"><div className="flex flex-wrap justify-between gap-2"><span className="num break-all">{t.observation_id ?? t.source_id}</span><span className={t.status === "open" ? "text-warn" : "text-soft"}>{t.status}, {clock(t.created_at, "utc", { date: true })}</span></div><p className="mt-2 whitespace-pre-wrap break-words">{t.reason}</p><p className="mt-1 text-mute">Contact: {t.contact}</p>
      {t.status === "open" ? <form className="mt-3 flex flex-wrap gap-1.5" onSubmit={(e) => { e.preventDefault(); const b = (e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement; void act("Request closed", `/takedowns/${t.id}`, "POST", { decision: b.value, resolution: new FormData(e.currentTarget).get("resolution") }); }}><input name="resolution" aria-label="Decision note" required minLength={5} placeholder="Why, for the record" className="field !w-72" /><button className="btn" value="accepted">Remove from the Atlas</button><button className="btn" value="declined">Decline</button></form> : <p className="mt-2 text-soft">{t.resolution}</p>}</li>))}</ul></>;
}
function BlockTab() {
  const q = useAdmin<{ entries: { id: number; kind: string; value: string; reason: string; created_by: string; created_at: string }[] }>("blocklist", "/blocklist"), { act, note } = useAct();
  return (<>
    <form className="mb-5 grid max-w-225 items-end gap-2 md:grid-cols-[9rem_1fr_1fr_auto]" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; void act("Blocked", "/blocklist", "POST", Object.fromEntries(new FormData(f))).then((ok) => ok && f.reset()); }}>
      <F id="kind" label="Block"><select id="f-kind" name="kind" className="field"><option value="observation">Observation</option><option value="source">Source</option><option value="host">Host</option></select></F><F id="value" label="Id or host name" required minLength={2} /><F id="reason" label="Reason" required minLength={5} /><button className="btn">Add</button></form>{note}
    {q.data?.entries.length ? <ul>{q.data.entries.map((b) => <li key={b.id} className="flex items-center gap-4 border-b border-line py-2"><span className="w-24 flex-none text-mute">{b.kind}</span><span className="num min-w-0 flex-1 break-all">{b.value}</span><span className="min-w-0 flex-1 text-soft">{b.reason}</span><button className="btn" onClick={() => void act("Unblocked. Records return with the next run.", `/blocklist/${b.id}`, "DELETE")}>Unblock</button></li>)}</ul> : <p className="text-soft">{q.error?.message ?? "Nothing is blocked."}</p>}
  </>);
}
function AuditTab() {
  const q = useAdmin<{ entries: { id: number; at: string; actor: string; action: string; target: string | null; details: Record<string, unknown> }[] }>("audit", "/audit?limit=200");
  return <><p className="mb-3 text-soft">Every administrative change. The database refuses edits to this log.</p><ul>{q.data?.entries.map((a) => <li key={a.id} className="grid grid-cols-[11rem_6rem_11rem_minmax(0,1fr)] gap-3 border-b border-line py-1.5 max-md:grid-cols-1 max-md:gap-0"><span className="num text-mute">{clock(a.at, "utc", { date: true, seconds: true })}</span><span className="text-soft">{a.actor}</span><span>{a.action}</span><span className="num break-words text-[12px] text-soft">{a.target} {Object.keys(a.details).length ? JSON.stringify(a.details) : ""}</span></li>)}</ul>{q.error && <p className="text-bad">{q.error.message}</p>}</>;
}
