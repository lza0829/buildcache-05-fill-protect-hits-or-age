import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Ledger() {
  const [pid, setPid] = useState(1);
  const [list, setList] = useState([]);
  const [err, setErr] = useState("");
  const load = async (id) => setList((await api.events(id)).列表 || []);
  useEffect(() => { load(pid).catch((e) => setErr(String(e))); }, [pid]);
  return (
    <div>
      <h1>台账读</h1>
      <p className="lead">变更、命中、作废、半编，以及 fill-new-slot 落格与「腾位驱逐」的逐格驱逐迹。</p>
      <div className="row">
        <label>工程ID<input type="number" min={1} value={pid} onChange={(e) => setPid(Number(e.target.value) || 1)} /></label>
        <button className="secondary" onClick={() => load(pid).catch((e) => setErr(String(e)))}>刷新</button>
      </div>
      {err && <div className="msg msg-err">{err}</div>}
      <div className="panel table-scroll">
        <table>
          <thead><tr><th>ID</th><th>种类</th><th>详情（含被驱格号/尺子/依据/留存IDs）</th><th>时间</th></tr></thead>
          <tbody>
            {list.map((x) => {
              const hot = x.kind === "腾位驱逐" || x.kind === "fill-new-slot";
              return (
                <tr key={x.id} className={hot ? "row-evict-ledger" : ""}>
                  <td>{x.id}</td>
                  <td><span className={`kind-tag ${x.kind === "腾位驱逐" ? "kind-evict" : x.kind === "fill-new-slot" ? "kind-fill" : ""}`}>{x.kind}</span></td>
                  <td className="ledger-detail">{x.detail}</td>
                  <td className="mono time">{x.at}</td>
                </tr>
              );
            })}
            {list.length === 0 && <tr><td colSpan={4}>暂无台账事件</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
