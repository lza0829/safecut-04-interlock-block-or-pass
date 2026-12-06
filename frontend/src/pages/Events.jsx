import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api";

export default function Events() {
  const [list, setList] = useState([]);
  const [asc, setAsc] = useState(false);
  const load = () => api.events().then(setList);
  useEffect(() => { load(); }, []);
  const shown = useMemo(() => (asc ? [...list].reverse() : list), [list, asc]);
  const rowClass = (e) => {
    if (e.kind === "开门点动·拒") return "ev-deny";
    if (e.kind === "开门点动·放") return "ev-allow";
    if (e.kind === "动前闸") return "ev-gate";
    return "";
  };
  return (
    <div className="page">
      <h2>事记卷</h2>
      <p className="sub">点动、急停、互锁、动前闸与合缝相关事件。开门点动的拒动笔（红）与放行动笔（绿）按时间各自留痕、文案分开，不共用一句。</p>
      <div className="panel">
        <div className="row">
          <button type="button" className="ghost" onClick={load}>刷新</button>
          <button type="button" className="ghost" onClick={() => setAsc((v) => !v)}>
            时间{asc ? "正序（旧→新）" : "倒序（新→旧）"}
          </button>
          <span className="legend">
            <span className="dot dot-deny" /> 开门点动·拒
            <span className="dot dot-allow" /> 开门点动·放
            <span className="dot dot-gate" /> 动前闸拨档
          </span>
        </div>
        <table>
          <thead><tr><th>时间</th><th>类</th><th>详情</th></tr></thead>
          <tbody>
            {shown.map((e) => (
              <tr key={e.id} className={rowClass(e)}>
                <td className="ev-time">{e.at}</td><td><span className={"kind-tag kind-" + (e.kind.includes("拒") ? "deny" : e.kind.includes("放") ? "allow" : e.kind === "动前闸" ? "gate" : "plain")}>{e.kind}</span></td>
                <td>{e.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
