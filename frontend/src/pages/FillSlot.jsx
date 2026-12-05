import React, { useState } from "react";
import { api } from "../api";

export default function FillSlot() {
  const [pid, setPid] = useState(1);
  const [key, setKey] = useState("dig-fresh-slot-001");
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState(null);
  const [err, setErr] = useState("");

  const go = async () => {
    setBusy(true);
    setErr("");
    setR(null);
    try {
      const body = { 工程ID: pid, 键摘要: key.trim() };
      const res = await api.fillNewSlot(body);
      setR(res);
    } catch (e) {
      setErr("fill-new-slot 调用失败：" + (e.message || e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h1>填新格</h1>
      <p className="lead">
        对<b>全新键</b>执行 <code>fill-new-slot</code> 未命中落格：先读策钉页上限条数与腾位尺子，
        满员时按尺子驱一添一；命中判、台账读、产物纹可交叉核对谁被驱、谁还在。
      </p>
      <div className="panel">
        <div className="row">
          <label>工程ID<input type="number" min={1} value={pid} onChange={(e) => setPid(Number(e.target.value) || 1)} /></label>
          <label style={{ minWidth: 360 }}>全新键摘要
            <input value={key} onChange={(e) => setKey(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !busy) go(); }} />
          </label>
          <button onClick={go} disabled={busy}>{busy ? "落格中…" : "调用 fill-new-slot"}</button>
        </div>
        <p className="lead" style={{ marginBottom: 0 }}>
          提示：键摘要不要与已有有效格重复，否则接口返回「已存在有效格」，落不进未命中、不会腾位。
        </p>
        {err && <div className="msg msg-err">{err}</div>}
      </div>

      {r && (
        <div className="panel">
          <h2 className="panel-title">腾位账（fill-new-slot 产物）</h2>
          <div className="fill-summary">
            <div className="sum-cell"><div className="n">{r.结果}</div><div className="l">结果 / 命中={r.命中}</div></div>
            <div className="sum-cell"><div className="n">{r["尺子文案"]}</div><div className="l">策钉页尺子 {r.尺子}</div></div>
            <div className="sum-cell"><div className="n">#{r["新格"]?.id}</div><div className="l">新格 {r["新格"]?.key_digest}</div></div>
            <div className={`sum-cell ${r.驱逐 ? "sum-evict" : "sum-ok"}`}>
              <div className="n">{r.驱逐 ? `被驱 #${r.驱逐.id}` : "无驱逐"}</div>
              <div className="l">{r.驱逐 ? `${r.驱逐.key_digest} · 击次${r.驱逐.hits} · 写入序${r.驱逐.write_seq ?? r.驱逐.id}` : r.腾位账?.理由}</div>
            </div>
          </div>
          <table className="cache-table" style={{ marginTop: 12 }}>
            <thead><tr><th>阶段</th><th>有效集合 IDs</th><th>条数</th></tr></thead>
            <tbody>
              <tr><td>落格前</td><td className="mono">{(r.落格前有效IDs || []).join(", ")}</td><td>{(r.落格前有效IDs || []).length}</td></tr>
              <tr><td>落格后</td><td className="mono">{(r.落格后有效IDs || []).join(", ")}</td><td>{r.有效条数}</td></tr>
            </tbody>
          </table>
          <div className="msg">{r.说明}</div>
          <pre className="msg">{JSON.stringify(r, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
