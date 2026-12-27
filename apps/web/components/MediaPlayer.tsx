"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { age, clock } from "@/lib/format";
import { usePrefs } from "@/lib/store";
import type { Media } from "@/lib/types";
import { Glyph } from "./Glyph";
import { useNow } from "./hooks";

type State = "loading" | "ready" | "retrying" | "failed";
const RETRIES = 5;
export const retryDelay = (n: number, hint?: number | null) => Math.max(hint ?? 0, Math.min(4 * 2 ** (n - 1), 120));

export function MediaPlayer({ media, name }: { media: Media[]; name: string }) {
  const auto = usePrefs((s) => s.autoMedia), playable = media.filter((m) => m.kind !== "link");
  const [caption, setCaption] = useState<Caption | null>(null), now = useNow(5000);
  const [i, setI] = useState(0), [allowed, setAllowed] = useState(auto), frame = useRef<HTMLDivElement>(null);
  const m = playable[i], links = media.filter((x) => x.kind === "link");
  if (!m) return links.length ? <div className="border-b border-line p-4">{links.map((l) => <a key={l.src} className="btn w-full" href={l.src} target="_blank" rel="noreferrer"><Glyph name="link" size={14} />{l.label}</a>)}<p className="mt-2 text-mute">The operator’s terms do not clearly allow relaying this camera, so it opens on their own site.</p></div> : null;
  return (
    <div className="border-b border-line">
      <div ref={frame} className="group relative flex aspect-video items-center justify-center overflow-hidden bg-black">
        {!allowed ? <button className="btn bg-ground" onClick={() => setAllowed(true)}><Glyph name="play" size={13} />Load {m.kind === "snapshot" ? "image" : "video"}</button>
          : m.kind === "snapshot" ? <Snapshot key={m.src} m={m} name={name} caption={setCaption} /> : <Video key={m.src} m={m} name={name} caption={setCaption} fallback={() => { const s = playable.findIndex((x) => x.kind === "snapshot"); if (s >= 0) setI(s); }} hasFallback={playable.some((x) => x.kind === "snapshot")} />}
        <button className="icon-btn absolute right-1.5 top-1.5 bg-black/60" aria-label="Full screen" onClick={() => { if (document.fullscreenElement) void document.exitFullscreen(); else void frame.current?.requestFullscreen?.(); }}><Glyph name="fullscreen" size={15} /></button>
      </div>
      {/* Below the picture, because many cameras burn their own name and time into it. */}
      <p className="flex min-h-9 items-center gap-2 px-4 pt-1.5" title={caption?.title}>{caption ? <>{caption.live && <i className="size-2 rounded-full bg-ok" />}<span className="font-medium">{caption.label}</span><span className={caption.at && now - Date.parse(caption.at) > (caption.oldAfter ?? Infinity) ? "text-warn" : "text-soft"}>{caption.at ? `${caption.detail} ${age(caption.at, now)}` : caption.detail}</span></> : <span className="text-mute">{allowed ? "Waiting for the camera" : "Not loaded"}</span>}</p>
      {playable.length > 1 && <div className="scroll flex gap-1 overflow-x-auto px-3 pb-3 pt-0.5" role="group" aria-label="Views">{playable.map((x, n) => <button key={x.src} className="btn flex-none !min-h-7" aria-pressed={n === i} onClick={() => setI(n)}>{x.label}</button>)}</div>}
    </div>
  );
}

interface Caption { label: string; detail: string; at?: string | null; title?: string; live?: boolean; oldAfter?: number }
type SetCaption = (c: Caption | null) => void;

function Snapshot({ m, name, caption }: { m: Media; name: string; caption: SetCaption }) {
  const [state, setState] = useState<State>("loading"), [src, setSrc] = useState<string | null>(null), [why, setWhy] = useState("");
  const [kick, setKick] = useState(0), mode = usePrefs((s) => s.clock);
  useEffect(() => {
    let dead = false, timer = 0, url = "", fails = 0;
    const abort = new AbortController();
    const load = async () => {
      if (document.hidden) { timer = window.setTimeout(load, 5000); return; } // no polling from a background tab
      try {
        const sep = m.src.includes("?") ? "&" : "?";
        const res = await fetch(`${m.src}${sep}_=${Date.now()}`, { signal: abort.signal });
        if (!res.ok) throw Object.assign(new Error((await res.json().catch(() => null))?.detail ?? "The camera is not responding"), { hint: Number(res.headers.get("retry-after")) || null });
        const next = URL.createObjectURL(await res.blob());
        if (dead) return URL.revokeObjectURL(next);
        const old = url; url = next; fails = 0;
        const taken = res.headers.get("x-captured-at") ?? m.observed_at ?? null;
        setSrc(next); setState("ready");
        caption({ label: "Snapshot", detail: taken ? "taken" : "no capture time given, fetched", at: taken ?? res.headers.get("x-fetched-at"), title: taken ? clock(taken, mode, { seconds: true, date: true }) : undefined, oldAfter: taken ? Math.max((m.refresh_sec ?? 300) * 4000, 1800_000) : undefined });
        if (old) setTimeout(() => URL.revokeObjectURL(old), 1000);
        timer = window.setTimeout(load, Math.max(m.refresh_sec ?? 300, 30) * 500);
      } catch (e) {
        if (dead || (e as Error).name === "AbortError") return;
        fails++; setWhy((e as Error).message);
        setState(fails > RETRIES ? "failed" : "retrying");
        if (!url) caption({ label: "No image", detail: "right now" });
        if (fails <= RETRIES) timer = window.setTimeout(load, retryDelay(fails, (e as { hint?: number }).hint) * 1000);
      }
    };
    void load();
    return () => { dead = true; abort.abort(); clearTimeout(timer); caption(null); if (url) URL.revokeObjectURL(url); };
  }, [m, kick, mode, caption]);
  return (
    <>
      {src && <img src={src} alt={`Latest image from ${name}`} className={`size-full object-contain ${state === "ready" ? "" : "opacity-50"}`} />}
      {state === "loading" && !src && <div className="sweep absolute inset-0" role="status" aria-label="Loading image" />}
      {(state === "retrying" || state === "failed") && <Trouble text={why} retrying={state === "retrying"} retry={() => { setState("loading"); setKick((k) => k + 1); }} />}
    </>
  );
}

function Video({ m, name, caption, fallback, hasFallback }: { m: Media; name: string; caption: SetCaption; fallback: () => void; hasFallback: boolean }) {
  const ref = useRef<HTMLVideoElement>(null), [state, setState] = useState<State>("loading"), [why, setWhy] = useState(""), [kick, setKick] = useState(0), [paused, setPaused] = useState(false);
  const fail = useCallback((t: string) => { setWhy(t); setState("failed"); }, []);
  useEffect(() => {
    const v = ref.current;
    if (!v) return;
    let dead = false, stop = () => {};
    setState("loading");
    const playing = () => setState("ready"), waiting = () => setState((s) => (s === "ready" ? "retrying" : s));
    v.addEventListener("playing", playing); v.addEventListener("waiting", waiting);
    const slow = setTimeout(() => { if (v.readyState < 2) fail("The stream did not start."); }, 20_000);
    if (m.kind === "hls") void import("hls.js").then(({ default: Hls }) => {
      if (dead) return;
      if (!Hls.isSupported()) { v.src = m.src; v.onerror = () => fail("This browser cannot play the stream."); return; }
      const hls = new Hls({ enableWorker: false, maxBufferLength: 15, manifestLoadingMaxRetry: 2 });
      let media = 0;
      hls.on(Hls.Events.ERROR, (_, d) => {
        if (!d.fatal) return;
        if (d.type === Hls.ErrorTypes.MEDIA_ERROR && media++ < 1) return hls.recoverMediaError();
        hls.destroy(); fail(d.type === Hls.ErrorTypes.NETWORK_ERROR ? "The stream is offline." : "The stream could not be decoded.");
      });
      hls.on(Hls.Events.MANIFEST_PARSED, () => void v.play().catch(() => {}));
      hls.loadSource(m.src); hls.attachMedia(v); stop = () => hls.destroy();
    });
    else if (m.kind === "webrtc") void whep(m.src, v).then((close) => { if (dead) close(); else stop = close; }).catch(() => { if (!dead) fail("The stream could not connect."); });
    else { v.src = m.src; v.loop = true; v.onerror = () => fail("The clip is not available."); void v.play().catch(() => {}); }
    return () => { dead = true; clearTimeout(slow); stop(); v.removeEventListener("playing", playing); v.removeEventListener("waiting", waiting); v.onerror = null; v.removeAttribute("src"); v.load(); };
  }, [m, kick, fail]);
  useEffect(() => {
    if (state === "failed") return caption({ label: "No video", detail: "right now" });
    if (state !== "ready") return caption(null);
    caption(m.kind === "mp4" ? { label: "Recorded clip", detail: "a few minutes old, looping" } : paused ? { label: "Paused", detail: "play to return to the live edge" } : { label: "Live stream", detail: "from the operator", live: true });
  }, [state, paused, m.kind, caption]);
  useEffect(() => () => caption(null), [caption]);
  return (
    <>
      <video ref={ref} muted playsInline autoPlay aria-label={`Video from ${name}`} className="size-full object-contain" onPause={() => setPaused(true)} onPlay={() => setPaused(false)} />
      {state !== "ready" && state !== "failed" && <div className="absolute inset-0 grid place-items-center bg-black/40" role="status">{state === "loading" ? "Connecting" : "Buffering"}</div>}
      {state === "failed" && <Trouble text={why} retry={() => setKick((k) => k + 1)} extra={hasFallback ? <button className="btn" onClick={fallback}>Show snapshot</button> : null} />}
      {state === "ready" && <button className="icon-btn absolute bottom-1.5 left-1.5 bg-black/60" aria-label={paused ? "Play" : "Pause"} onClick={() => { const v = ref.current!; if (v.paused) void v.play(); else v.pause(); }}><Glyph name={paused ? "play" : "pause"} size={14} /></button>}
    </>
  );
}

/** WHEP, the standard HTTP handshake for receive-only WebRTC. */
async function whep(url: string, video: HTMLVideoElement): Promise<() => void> {
  const pc = new RTCPeerConnection();
  pc.addTransceiver("video", { direction: "recvonly" });
  pc.ontrack = (e) => { video.srcObject = e.streams[0] ?? new MediaStream([e.track]); void video.play().catch(() => {}); };
  await pc.setLocalDescription(await pc.createOffer());
  await new Promise<void>((done) => { if (pc.iceGatheringState === "complete") return done(); pc.onicegatheringstatechange = () => { if (pc.iceGatheringState === "complete") done(); }; setTimeout(done, 1500); });
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/sdp" }, body: pc.localDescription!.sdp });
  if (!res.ok) { pc.close(); throw new Error(`WHEP ${res.status}`); }
  await pc.setRemoteDescription({ type: "answer", sdp: await res.text() });
  return () => { pc.close(); video.srcObject = null; };
}

function Trouble({ text, retrying, retry, extra }: { text: string; retrying?: boolean; retry: () => void; extra?: React.ReactNode }) {
  return <div role="status" className="absolute inset-0 flex flex-col items-center justify-center gap-2.5 bg-black/60 px-6 text-center"><p>{text}{retrying ? " Trying again." : ""}</p><div className="flex gap-1.5"><button className="btn bg-ground" onClick={retry}><Glyph name="refresh" size={14} />Try now</button>{extra}</div></div>;
}
