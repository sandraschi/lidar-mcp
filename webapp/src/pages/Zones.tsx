import { useEffect, useState } from "react";
import { api, type ZoneDef, type ZoneState } from "../lib/api";

const EMPTY: ZoneDef = { name: "", angle_min: 0, angle_max: 90, dist_min_mm: 0, dist_max_mm: 0 };

export default function Zones() {
  const [zones, setZones] = useState<ZoneDef[]>([]);
  const [form, setForm] = useState<ZoneDef>(EMPTY);
  const [states, setStates] = useState<ZoneState[] | null>(null);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () =>
    api
      .zones()
      .then((r) => setZones(r.data.zones))
      .catch((e) => setError(String(e)));

  useEffect(() => {
    load();
  }, []);

  const save = async () => {
    setMsg("");
    setError("");
    try {
      const r = await api.saveZone(form);
      if (r.success) {
        setZones(r.data.zones);
        setMsg(r.message);
        setForm(EMPTY);
      } else {
        setError(r.message);
      }
    } catch (e) {
      setError(String(e));
    }
  };

  const remove = async (name: string) => {
    setMsg("");
    setError("");
    try {
      const r = await api.deleteZone(name);
      if (r.success) {
        setZones(r.data.zones);
        setMsg(r.message);
        setStates((s) => (s ? s.filter((x) => x.name !== name) : s));
      } else {
        setError(r.message);
      }
    } catch (e) {
      setError(String(e));
    }
  };

  const check = async () => {
    setBusy(true);
    setMsg("");
    setError("");
    try {
      const r = await api.checkZones();
      if (r.success) setStates(r.data.zones);
      else setError(r.message);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  const stateFor = (name: string) => states?.find((s) => s.name === name);

  return (
    <div data-testid="zones-page" className="space-y-4">
      <h1 className="text-xl font-semibold">Zones - alert wedges and watch</h1>
      <p className="text-sm text-zinc-400">
        A zone is an angular wedge plus optional radial band. The nearest valid return inside it is
        the zone distance; no return = clear. Agents can call{" "}
        <code className="text-cyan-300">lidar_scan(operation="watch")</code> to wait for a change.
      </p>

      <section className="rounded border border-zinc-800 bg-zinc-900/60 p-4">
        <h2 className="font-semibold">Add or update a zone</h2>
        <div className="mt-2 flex flex-wrap items-end gap-3 text-sm">
          <label className="flex flex-col gap-1">
            <span className="text-zinc-400">Name</span>
            <input
              data-testid="zone-name"
              value={form.name}
              placeholder="doorway"
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="w-40 rounded border border-zinc-700 bg-zinc-950 px-2 py-1"
            />
          </label>
          {(
            [
              ["angle_min", "Angle min (deg)"],
              ["angle_max", "Angle max (deg)"],
              ["dist_min_mm", "Dist min (mm)"],
              ["dist_max_mm", "Dist max (mm, 0=any)"],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="flex flex-col gap-1">
              <span className="text-zinc-400">{label}</span>
              <input
                data-testid={`zone-${key}`}
                type="number"
                value={(form as unknown as Record<string, number>)[key]}
                onChange={(e) => setForm({ ...form, [key]: Number(e.target.value) })}
                className="w-32 rounded border border-zinc-700 bg-zinc-950 px-2 py-1"
              />
            </label>
          ))}
          <button
            data-testid="zone-save"
            onClick={save}
            className="rounded bg-cyan-700 px-4 py-1 hover:bg-cyan-600"
          >
            Save zone
          </button>
          <button
            data-testid="zone-check"
            onClick={check}
            disabled={busy || zones.length === 0}
            className="rounded bg-zinc-700 px-4 py-1 hover:bg-zinc-600 disabled:opacity-40"
          >
            {busy ? "Scanning..." : "Check now"}
          </button>
        </div>
        <div className="mt-2 text-xs text-zinc-500">
          Angles wrap: 350 to 20 covers the wedge across 0 degrees. Use 0 to 360 for the full
          circle. Dist max 0 means unbounded.
        </div>
      </section>

      {msg && (
        <div data-testid="zones-msg" className="text-sm text-emerald-300">
          {msg}
        </div>
      )}
      {error && (
        <div
          data-testid="zones-error"
          className="rounded border border-red-800 bg-red-950 p-3 text-sm"
        >
          {error}
        </div>
      )}

      <section className="rounded border border-zinc-800 bg-zinc-900/60 p-4">
        <h2 className="font-semibold">Defined zones</h2>
        {zones.length === 0 ? (
          <div className="mt-2 text-sm text-zinc-400">No zones yet.</div>
        ) : (
          <table className="mt-2 w-full text-left text-sm">
            <thead className="text-zinc-400">
              <tr>
                <th className="py-1">Name</th>
                <th>Angles</th>
                <th>Distance band</th>
                <th>State</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {zones.map((z) => {
                const st = stateFor(z.name);
                return (
                  <tr
                    key={z.name}
                    data-testid={`zone-row-${z.name}`}
                    className="border-t border-zinc-800"
                  >
                    <td className="py-1 font-medium">{z.name}</td>
                    <td>
                      {z.angle_min}&deg; - {z.angle_max}&deg;
                    </td>
                    <td>
                      {z.dist_min_mm}-{z.dist_max_mm ? `${z.dist_max_mm}` : "any"} mm
                    </td>
                    <td>
                      {st ? (
                        <span
                          className={st.state === "present" ? "text-amber-300" : "text-emerald-300"}
                        >
                          {st.state}
                          {st.distance_mm !== null ? ` @ ${st.distance_mm.toFixed(0)} mm` : ""}
                          {st.angle_deg !== null ? ` (${st.angle_deg.toFixed(0)} deg)` : ""}
                        </span>
                      ) : (
                        <span className="text-zinc-500">-</span>
                      )}
                    </td>
                    <td className="text-right">
                      <button
                        data-testid={`zone-delete-${z.name}`}
                        onClick={() => remove(z.name)}
                        className="rounded border border-zinc-700 px-2 py-0.5 text-xs text-red-300 hover:border-red-500"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
