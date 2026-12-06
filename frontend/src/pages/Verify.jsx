import React, { useEffect, useState } from "react";
import { api } from "../api";
import { formatResult } from "../format";

export default function Verify() {
  const [r, setR] = useState(null);
  const [msg, setMsg] = useState("");
  const [bad, setBad] = useState(false);

  const run = async () => {
    const res = await api.verify();
    setR(res);
    setMsg(formatResult(res));
    setBad(!res.对齐);
    return res;
  };
  useEffect(() => { run(); }, []);

  return (
    <div className="page">
      <h2>安切合缝</h2>
      <p className="sub">对照急停柱、轴态灯与指令槽未完令，并同屏核对动前闸档、门态、门开本拍判定与门开悬挂令。撕裂用人话列出，不扔 JSON。</p>
      <div className="panel">
        <button type="button" onClick={run}>对一次</button>
        {r && (
          <div className={"verify-grid " + (r.对齐 ? "is-ok" : "is-bad")} data-testid="verify-grid">
            <div><span>合缝结论</span><strong>{r.结果}</strong></div>
            <div><span>动前闸档</span><strong>{r.动前闸文案 || "—"}（{r.动前闸档 || "—"}）</strong></div>
            <div><span>门态</span><strong>{r.门态 || "—"}</strong></div>
            <div><span>门开本拍判定</span><strong>{r.门开本拍判定 || "—"}</strong></div>
            <div><span>轴数 / 未完指令</span><strong>{r.轴数} / {r.未完指令}</strong></div>
            <div><span>门开悬挂令</span><strong className={r.门开悬挂令 ? "txt-danger" : "txt-ok"}>{r.门开悬挂令 ?? 0}</strong></div>
            <div><span>急停柱</span><strong>{r.急停 ? "按下" : "松开"}</strong></div>
          </div>
        )}
        {msg && <div className={"flash" + (bad ? " bad" : "")}>{msg}</div>}
      </div>
    </div>
  );
}
