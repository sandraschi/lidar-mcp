import { useEffect, useMemo, useRef, useState } from "react";
import PolarPlot from "../components/PolarPlot";
import { api, type SessionDoc, type SessionMeta, type StreamFrame } from "../lib/api";

function stats(points: StreamFrame["points"]) {
  const valid = points.filter((p) => p.is_valid);
  const dists = valid.map((p) => p.distance_mm);
  const minDist = dists.length ? dists.reduce((a, b) => Math.min(a, b)) : 0;
  const maxDist = dists.length ? dists.reduce((a, b) => Math.max(a, b)) : 0;
  return {
    validCount: valid.length,
    minDist,
    maxDist,
    rangeMax: dists.length ? maxDist * 1.1 : 4000,
  };
}

export default function Scope() {
  const [live, setLive] = useState(false);
  const [frame, setFrame] = useState<StreamFrame | null>(null);
  const [error, setError] = useState("");

  const [sessions, setSessions] = useState<SessionMeta[]>([]);
  const [recording, setRecording] = useState<string>("");
  const [recMsg, setRecMsg] = useState("");

  const [replayId, setReplayId] = useState("");
  const [replayDoc, setReplayDoc] = useState<SessionDoc | null>(null);
  const [replayIdx, setReplayIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const esRef = useRef<EventSource | null>(null);

  const refreshSessions = () => {
    api
      .sessions()
      .then((r) => setSessions(r.data.sessions))
      .catch(() => setSessions([]));
  };

  useEffect(() => {
    refreshSessions();
  }, []);

  // Live SSE stream: one event per full rotation.
  useEffect(() => {
    if (!live) {
      esRef.current?.close();
      esRef.current = null;
      return;
    }
    const es = new EventSource(api.streamUrl());
    esRef.current = es;
    es.onmessage = (ev) => {
      try {
        const f = JSON.parse(ev.data) as StreamFrame;
        if (f && typeof f.seq === "number") {
          setFrame(f);
          setError("");
        }
      } catch {
        /* ignore malformed frame */
      }
    };
    es.addEventListener("error", () => {
      if (es.readyState === EventSource.CLOSED) {
        setError("Stream closed - check the LiDAR connection.");
      }
    });
    return () => {
      es.close();
      esRef.current = null;
    };
  }, [live]);

  // Replay playback timer.
  useEffect(() => {
    if (!playing || !replayDoc || !replayDoc.frames_data.length) return;
    const hz = Math.max(1, (replayDoc.avg_rpm || 240) / 60);
    const ms = Math.max(80, Math.round(1000 / hz));
    const t = window.setInterval(() => {
      setReplayIdx((i) => (i + 1) % replayDoc.frames_data.length);
    }, ms);
    return () => window.clearInterval(t);
  }, [playing, replayDoc]);

  const startRecording = async () => {
    setRecMsg("");
    try {
      const r = await api.recordStart(0, "scope recording");
      if (r.success) {
        setRecording(r.data.session_id);
        setRecMsg(`Recording ${r.data.session_id}...`);
      } else {
        setRecMsg(r.message);
      }
    } catch (e) {
      setRecMsg(String(e));
    }
  };

  const stopRecording = async () => {
    try {
      const r = await api.recordStop();
      setRecording("");
      setRecMsg(r.success ? `Saved ${r.data.session_id} (${r.data.frames} frames)` : r.message);
      refreshSessions();
    } catch (e) {
      setRecMsg(String(e));
    }
  };

  const loadReplay = async (id: string) => {
    setReplayId(id);
    setPlaying(false);
    setReplayIdx(0);
    if (!id) {
      setReplayDoc(null);
      return;
    }
    try {
      const r = await api.session(id);
      if (r.success) setReplayDoc(r.data);
      else setError(r.message);
    } catch (e) {
      setError(String(e));
    }
  };

  const displayPoints = useMemo(() => {
    if (replayDoc && replayDoc.frames_data.length) {
      const f = replayDoc.frames_data[Math.min(replayIdx, replayDoc.frames_data.length - 1)];
      return f.points;
    }
    return frame?.points ?? [];
  }, [replayDoc, replayIdx, frame]);

  const replayFrame =
    replayDoc && replayDoc.frames_data.length
      ? replayDoc.frames_data[Math.min(replayIdx, replayDoc.frames_data.length - 1)]
      : null;
  const viewFrame = replayFrame ?? frame;
  const s = stats(displayPoints);

  return (
    <div data-testid="scope-page" className="space-y-4">
      <h1 className="text-xl font-semibold">Scope - live polar view</h1>
      <div className="flex flex-wrap items-center gap-3">
        {!live ? (
          <button
            data-testid="scope-start"
            onClick={() => setLive(true)}
            className="rounded bg-cyan-700 px-4 py-1 text-sm hover:bg-cyan-600"
          >
            Start live stream
          </button>
        ) : (
          <button
            data-testid="scope-stop"
            onClick={() => setLive(false)}
            className="rounded bg-red-800 px-4 py-1 text-sm hover:bg-red-700"
          >
            Stop
          </button>
        )}
        {!recording ? (
          <button
            data-testid="scope-record"
            onClick={startRecording}
            className="rounded bg-amber-700 px-4 py-1 text-sm hover:bg-amber-600"
          >
            Record
          </button>
        ) : (
          <button
            data-testid="scope-record-stop"
            onClick={stopRecording}
            className="rounded bg-red-800 px-4 py-1 text-sm hover:bg-red-700"
          >
            Stop recording
          </button>
        )}
        <span className="text-sm text-zinc-400">
          Live: SSE /api/stream, one event per rotation. Record saves a session for replay/export.
        </span>
      </div>
      {recMsg && (
        <div data-testid="scope-rec-msg" className="text-sm text-amber-300">
          {recMsg}
        </div>
      )}
      {error && <div className="rounded border border-red-800 bg-red-950 p-3 text-sm">{error}</div>}

      {viewFrame ? (
        <div className="flex flex-wrap gap-4">
          <PolarPlot points={displayPoints} rangeMaxMm={s.rangeMax} />
          <div className="space-y-1 text-sm text-zinc-300">
            <div>
              Points: {displayPoints.length} ({s.validCount} valid)
            </div>
            <div>Closest: {s.validCount ? `${s.minDist.toFixed(0)} mm` : "-"}</div>
            <div>Farthest: {s.validCount ? `${s.maxDist.toFixed(0)} mm` : "-"}</div>
            <div>Rotation: {viewFrame.rpm.toFixed(1)} rpm</div>
            <div>
              Frame #{viewFrame.seq}
              {replayFrame ? " (replay)" : ""}
            </div>
            {replayDoc && (
              <div className="pt-2 text-xs text-zinc-400">
                Session {replayDoc.session_id} - {replayDoc.frames} frames,{" "}
                {replayDoc.note || "no note"}
              </div>
            )}
          </div>
        </div>
      ) : (
        !error && (
          <div className="rounded border border-zinc-800 p-6 text-sm text-zinc-300">
            Press Start live stream for a live sweep, or pick a recorded session below.
          </div>
        )
      )}

      <section className="rounded border border-zinc-800 bg-zinc-900/60 p-4">
        <h2 className="font-semibold">Recorded sessions</h2>
        <div className="mt-2 flex flex-wrap items-center gap-3 text-sm">
          <select
            data-testid="session-select"
            value={replayId}
            onChange={(e) => loadReplay(e.target.value)}
            className="rounded border border-zinc-700 bg-zinc-950 px-2 py-1"
          >
            <option value="">- no replay -</option>
            {sessions.map((m) => (
              <option key={m.session_id} value={m.session_id}>
                {m.session_id} - {m.frames} frames, {m.points} pts
                {m.note ? ` - ${m.note}` : ""}
              </option>
            ))}
          </select>
          {replayDoc && replayDoc.frames_data.length > 0 && (
            <>
              <button
                data-testid="replay-play"
                onClick={() => setPlaying((p) => !p)}
                className="rounded bg-cyan-800 px-3 py-1 hover:bg-cyan-700"
              >
                {playing ? "Pause" : "Play"}
              </button>
              <input
                data-testid="replay-slider"
                type="range"
                min={0}
                max={Math.max(0, replayDoc.frames_data.length - 1)}
                value={replayIdx}
                onChange={(e) => {
                  setPlaying(false);
                  setReplayIdx(Number(e.target.value));
                }}
                className="w-64"
              />
              <span className="text-xs text-zinc-400">
                frame {replayIdx + 1}/{replayDoc.frames_data.length}
              </span>
              {(["csv", "json", "pcd"] as const).map((fmt) => (
                <a
                  key={fmt}
                  data-testid={`export-${fmt}`}
                  href={api.sessionExportUrl(replayDoc.session_id, fmt)}
                  className="rounded border border-zinc-700 px-2 py-1 text-xs text-cyan-300 hover:border-cyan-500"
                >
                  Export {fmt.toUpperCase()}
                </a>
              ))}
            </>
          )}
        </div>
        {sessions.length === 0 && (
          <div className="mt-2 text-xs text-zinc-400">
            No recorded sessions yet - press Record above.
          </div>
        )}
      </section>
    </div>
  );
}
