import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

export default function Jog() {
  const [axes, setAxes] = useState([]);
  const [axisId, setAxisId] = useState("J1");
  const [delta, setDelta] = useState(5);
  const [target, setTarget] = useState(40);
  const [speed, setSpeed] = useState("");
  const [msg, setMsg] = useState("");
  const [bad, setBad] = useState(false);
  const [gate, setGate] = useState(null);
  const [interlocks, setInterlocks] = useState([]);
  const [lastLedger, setLastLedger] = useState(null);
  const [busy, setBusy] = useState(false);

  const loadAxes = () => api.axes().then((a) => { setAxes(a); });
  const loadContext = () => Promise.all([api.doorGate(), api.interlocks()]).then(([g, il]) => {
    setGate(g);
    setInterlocks(il);
  });
  useEffect(() => {
    api.axes().then((a) => { setAxes(a); if (a[0]) setAxisId(a[0].id); });
    loadContext();
  }, []);

  const door = interlocks.find((il) => il.id === "IL-DOOR");
  const doorOpen = door ? !door.closed : false;
  const gateMode = gate?.mode || "reject";

  const run = async (fn, ledgerTag) => {
    if (busy) return; // 同一拍只许一条在途令，防止连点造成并发账实不符
    setBusy(true);
    try {
      const r = await fn();
      setMsg(formatResult(r));
      const isDeny = String(r.结果 || "").includes("拒") || String(r.结果 || "").includes("失败");
      setBad(isDeny);
      setLastLedger({
        tag: ledgerTag || "",
        result: r.结果,
        gate: r.档位 || gate?.档位 || "",
        door: r.门态 || (doorOpen ? "IL-DOOR 断开" : "IL-DOOR 闭合"),
        delta: r.角差 != null ? Number(r.角差) : null,
        before: r.前角 != null ? Number(r.前角) : null,
        after: r.后角 != null ? Number(r.后角) : null,
      });
      await loadAxes();
      await loadContext();
      return r;
    } catch (e) {
      setMsg(String(e.message || e));
      setBad(true);
    } finally {
      setBusy(false);
    }
  };

  // 前端先拦一道非法增量，避免把 NaN/空串送进点动手；后端仍有同款校验兜底
  const parseDelta = () => {
    const d = Number(delta);
    if (delta === "" || !Number.isFinite(d)) {
      setMsg("点动参数非法：点动增量必须是有限数字");
      setBad(true);
      return null;
    }
    return d;
  };

  const parseSpeed = () => {
    if (speed === "") return null;
    const s = Number(speed);
    if (!Number.isFinite(s) || s < 0) {
      setMsg("点动参数非法：速度必须是非负有限数字");
      setBad(true);
      return undefined; // 哨兵：调用方中止
    }
    return s;
  };

  const axisNow = axes.find((a) => a.id === axisId);

  return (
    <div className="page">
      <h2>点动手</h2>
      <p className="sub">相对点动或绝对到位。急停、其余互锁、软限与限速都会用人话回绝；IL-DOOR 断开这一拍只听互锁环那枚动前闸口。</p>

      <div className="panel jog-context">
        <span>动前闸档：<strong className={gateMode === "reject" ? "txt-danger" : "txt-ok"}>{gate?.档位 || "…"}</strong></span>
        <span>IL-DOOR：<strong className={doorOpen ? "txt-danger" : "txt-ok"}>{door ? (door.closed ? "闭合" : "断开") : "…"}</strong></span>
        <span>当前 {axisId} 角：<strong>{axisNow ? Number(axisNow.pos).toFixed(1) : "…"}°</strong>（{axisNow ? ({ idle: "空闲", moving: "运动中", held: "冻结", estop: "急停切断" }[axisNow.state] || axisNow.state) : ""}）</span>
        <span className="sub" style={{ margin: 0 }}>闸档与门态在「互锁环」页拨动，本页只旁读，不另设权威。</span>
      </div>

      <div className="panel">
        <div className="row">
          <label>轴</label>
          <select value={axisId} onChange={(e) => setAxisId(e.target.value)}>
            {axes.map((a) => <option key={a.id} value={a.id}>{a.id} {a.name}</option>)}
          </select>
          <label>点动增量</label>
          <input value={delta} onChange={(e) => setDelta(e.target.value)} />
          <label>到位角</label>
          <input value={target} onChange={(e) => setTarget(e.target.value)} />
          <label>速度(可空)</label>
          <input value={speed} onChange={(e) => setSpeed(e.target.value)} placeholder="默认轴限" />
        </div>
        <div className="row">
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              const d = parseDelta();
              if (d === null) return;
              const sp = parseSpeed();
              if (sp === undefined) return;
              run(() => api.jog({ axis_id: axisId, delta: d, speed: sp }), "普通点动");
            }}
          >
            {busy ? "在途…" : "点动"}
          </button>
          <button
            type="button"
            className="ghost"
            disabled={busy}
            onClick={() => {
              const t = Number(target);
              if (target === "" || !Number.isFinite(t)) {
                setMsg("到位参数非法：到位角必须是有限数字");
                setBad(true);
                return;
              }
              const sp = parseSpeed();
              if (sp === undefined) return;
              run(() => api.goto({ axis_id: axisId, target: t, speed: sp }), "到位");
            }}
          >
            到位
          </button>
          <button
            type="button"
            className="door-jog-btn"
            data-testid="door-open-jog"
            disabled={busy}
            onClick={() => {
              const d = parseDelta();
              if (d === null) return;
              run(() => api.jog({ axis_id: "J1", delta: d, tag: "door-open-jog" }), "door-open-jog");
            }}
          >
            {busy ? "在途…" : `door-open-jog · J1 小点动 +${Number.isFinite(Number(delta)) ? Number(delta) : 5}`}
          </button>
        </div>
        {lastLedger && (
          <div className={"ledger" + (lastLedger.delta === 0 || String(lastLedger.result).includes("拒") ? " ledger-deny" : " ledger-ok")} data-testid="jog-ledger">
            <span>本次账：{lastLedger.tag}</span>
            <span>成败 <strong>{lastLedger.result}</strong></span>
            <span>闸档 {lastLedger.gate}</span>
            <span>{lastLedger.door}</span>
            {lastLedger.delta != null && (
              <span>角差 <strong>{lastLedger.delta.toFixed(1)}</strong>{lastLedger.before != null ? `（${lastLedger.before.toFixed(1)}→${lastLedger.after?.toFixed(1)}）` : ""}</span>
            )}
          </div>
        )}
        {msg && <div className={"flash" + (bad ? " bad" : "")}>{msg}</div>}
      </div>
    </div>
  );
}
