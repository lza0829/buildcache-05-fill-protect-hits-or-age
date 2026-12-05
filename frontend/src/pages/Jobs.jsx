import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Jobs() {
  const [pid, setPid] = useState(1);
  const [list, setList] = useState([]);
  const [err, setErr] = useState("");
  const load = async (id) => setList((await api.jobs(id)).列表 || []);
  useEffect(() => { load(pid).catch((e) => setErr(String(e))); }, [pid]);
  return (
    <div>
      <h1>编译队</h1>
      <p className="lead">命中判、半编收口与 fill-new-slot 未命中落格产生的任务行；fill-new-slot 行的「迹」列可核未命中落格与腾位账。</p>
      <div className="row">
        <label>工程ID<input type="number" min={1} value={pid} onChange={(e) => setPid(Number(e.target.value) || 1)} /></label>
        <button className="secondary" onClick={() => load(pid).catch((e) => setErr(String(e)))}>刷新</button>
      </div>
      {err && <div className="msg msg-err">{err}</div>}
      <div className="panel table-scroll">
        <table>
          <thead><tr><th>ID</th><th>种类</th><th>态</th><th>缓存命中</th><th>落格/腾位迹</th><th>时间</th></tr></thead>
          <tbody>
            {list.map((x) => (
              <tr key={x.id} className={x.kind === "fill-new-slot" ? "row-fill-job" : ""}>
                <td>{x.id}</td>
                <td><span className={`kind-tag ${x.kind === "fill-new-slot" ? "kind-fill" : ""}`}>{x.kind}</span></td>
                <td>{x.state}</td>
                <td>{x.cache_hit}</td>
                <td className="ledger-detail">{x.detail || "—"}</td>
                <td className="mono time">{x.at}</td>
              </tr>
            ))}
            {list.length === 0 && <tr><td colSpan={6}>暂无任务行</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
