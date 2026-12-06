import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

const GATE_OPTIONS = [
  {
    mode: "reject",
    label: "开锁拒动",
    hint: "IL-DOOR 断开期间，door-open-jog 必须拒动，J1 角差为零",
  },
  {
    mode: "allow",
    label: "开锁仍可动",
    hint: "同一断开条件下，door-open-jog 照常成功并按增量加角",
  },
];

export default function Interlocks() {
  const [list, setList] = useState([]);
  const [gate, setGate] = useState(null);
  const [msg, setMsg] = useState("");
  const [bad, setBad] = useState(false);
  const [busyGate, setBusyGate] = useState(null);

  const load = async () => {
    const [il, g] = await Promise.all([api.interlocks(), api.doorGate()]);
    setList(il);
    setGate(g);
  };
  useEffect(() => { load(); }, []);

  const door = list.find((il) => il.id === "IL-DOOR");
  const doorOpen = door ? !door.closed : false;
  const gateMode = gate?.mode || "reject";
  const verdict = doorOpen ? (gateMode === "reject" ? "拒动 · 角差 0" : "放行 · 加角") : "门闭合 · 点动正常成功";

  const toggleInterlock = async (il) => {
    setBad(false);
    try {
      const r = await api.setInterlock(il.id, !il.closed);
      setMsg(formatResult(r));
      await load();
    } catch (e) {
      setMsg(String(e.message || e));
      setBad(true);
    }
  };

  const pickGate = async (mode) => {
    // 不做「同档点击就静默 return」：同档再点也要真的 POST 一次，
    // 后端会落「复核仍在」事记并回文案，避免「点了没反应」被误判成闸坏。
    if (busyGate != null) return;
    setBusyGate(mode);
    setBad(false);
    try {
      const r = await api.setDoorGate(mode);
      setMsg(formatResult(r));
      await load();
    } catch (e) {
      setMsg(String(e.message || e));
      setBad(true);
    } finally {
      setBusyGate(null);
    }
  };

  return (
    <div className="page">
      <h2>互锁环</h2>
      <p className="sub">护罩门、光幕、示教钥匙。环上这枚「动前闸口」是 IL-DOOR 断开那一拍 door-open-jog 的唯一动前权威；列表通断只作旁读，不顶替闸口。</p>

      <div className="panel gate-panel" data-testid="door-gate-panel">
        <div className="gate-head">
          <h3>动前闸口 · 开门点动 <span className="gate-authority">唯一动前权威</span></h3>
          <span className="persist-hint">闸档落库 · 整页重进 / 冷加载后仍在</span>
        </div>
        <div className="gate-seg" role="radiogroup" aria-label="开门点动动前闸档">
          {GATE_OPTIONS.map((o) => (
            <button
              key={o.mode}
              type="button"
              role="radio"
              aria-checked={gateMode === o.mode}
              data-gate={o.mode}
              className={"gate-opt" + (gateMode === o.mode ? " on " + (o.mode === "reject" ? "gate-reject" : "gate-allow") : "")}
              disabled={busyGate != null || !gate}
              onClick={() => pickGate(o.mode)}
            >
              <span className="gate-opt-label">{o.label}</span>
              <span className="gate-opt-hint">{o.hint}</span>
            </button>
          ))}
        </div>
        <div className={"gate-readout " + (doorOpen ? (gateMode === "reject" ? "verdict-reject" : "verdict-allow") : "verdict-closed")}>
          <span>闸档：<strong>{gate?.档位 || "开锁拒动"}</strong></span>
          <span>IL-DOOR：<strong>{door ? (door.closed ? "闭合" : "断开") : "缺失"}</strong></span>
          <span>门开点动本拍判定：<strong data-testid="gate-verdict">{verdict}</strong></span>
          {gate?.更新时间 ? <span className="gate-time">闸更新 {gate.更新时间}</span> : null}
        </div>
        {msg && <div className={"flash" + (bad ? " bad" : "")}>{msg}</div>}
      </div>

      <div className="panel">
        <h3 className="panel-title">互锁环成员（旁读 + 通断操作）</h3>
        <table>
          <thead><tr><th>编号</th><th>名称</th><th>状态</th><th></th></tr></thead>
          <tbody>
            {list.map((il) => (
              <tr key={il.id} className={il.id === "IL-DOOR" ? "door-row" : ""}>
                <td>{il.id}{il.id === "IL-DOOR" ? <span className="tag gate-tag">动前闸管辖</span> : null}</td>
                <td>{il.name}</td>
                <td><span className={"il-state " + (il.closed ? "is-closed" : "is-open")}>{il.closed ? "闭合" : "断开"}</span></td>
                <td>
                  <button type="button" className="ghost" onClick={() => toggleInterlock(il)}>
                    {il.closed ? "断开" : "闭合"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="sub" style={{ marginTop: 10 }}>
          说明：光幕、示教钥匙断开仍按限幅钉「动前要互锁合」旁守；途中破门、恢复钥前置都不是这枚闸的判定拍。
        </p>
      </div>
    </div>
  );
}
