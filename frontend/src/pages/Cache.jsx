import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";

const RULE_META = {
  hit_guard: { label: "命中次数护栏", cls: "rule-hit", text: "满员时赶击次最低格，高击次格必须仍有效" },
  write_order: { label: "写入先后", cls: "rule-order", text: "满员时最旧写入先赶，击次再高也留不住最旧格" },
};

function StateBadge({ x }) {
  if (x.state === "有效") return <span className="badge badge-ok">有效</span>;
  if (x.state === "驱逐")
    return (
      <span className="badge badge-evict" title={x.evict_reason || ""}>
        驱逐{ x.evicted_at ? ` · ${x.evicted_at.slice(11, 19)}` : ""}
      </span>
    );
  return <span className="badge badge-dead">{x.state}</span>;
}

export default function Cache() {
  const [pid, setPid] = useState(1);
  const [list, setList] = useState([]);
  const [policy, setPolicy] = useState(null);
  const [key, setKey] = useState("");
  const [result, setResult] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const reqSeq = useRef(0);

  const load = useCallback(async (id) => {
    const seq = ++reqSeq.current;
    const [c, p] = await Promise.all([api.cache(id), api.policy()]);
    if (seq !== reqSeq.current) return; // 防止快速切换工程时旧响应覆盖
    setList(c.列表 || []);
    setPolicy(p);
  }, []);

  useEffect(() => {
    load(pid).catch((e) => setErr(String(e)));
  }, [pid, load]);

  const runFill = async () => {
    const k = key.trim() || `dig-fresh-${Date.now()}`;
    setBusy(true);
    setErr("");
    setResult(null);
    try {
      const r = await api.fillNewSlot({ 工程ID: pid, 键摘要: k });
      setResult(r);
      setKey("");
      await load(pid);
    } catch (e) {
      setErr("fill-new-slot 失败：" + (e.message || e));
    } finally {
      setBusy(false);
    }
  };

  const rule = RULE_META[policy?.evict_rule] || RULE_META.write_order;
  const counts = list.reduce((acc, x) => { acc[x.state] = (acc[x.state] || 0) + 1; return acc; }, {});
  const shown = list.filter((x) => x.state === "有效").length;

  return (
    <div>
      <h1>缓存格</h1>
      <p className="lead">有效 / 作废 / 驱逐条目、击次、写入序与写入时间。满员腾位只按策钉页当前尺子选人。</p>

      <div className="row">
        <label>工程ID<input type="number" min={1} value={pid} onChange={(e) => setPid(Number(e.target.value) || 1)} /></label>
        <button className="secondary" onClick={() => load(pid).catch((e) => setErr(String(e)))}>刷新</button>
        <span className="count-chip">有效 {counts["有效"] || 0}</span>
        <span className="count-chip count-evict">驱逐 {counts["驱逐"] || 0}</span>
        <span className="count-chip count-dead">作废 {counts["作废"] || 0}</span>
        <span className="count-chip">上限 {policy?.max_entries ?? "-"}</span>
      </div>

      {/* 名单旁必须看得出眼下护的是击次还是写入先后 */}
      <div className={`rule-banner ${rule.cls} compact`}>
        <div className="rule-banner-title">
          缓存格名单当前让位尺子：<b>{policy?.["腾位尺子"] || rule.label}</b>
          <span className="rule-code">{policy?.evict_rule || "write_order"}</span>
        </div>
        <div className="rule-banner-hint">{policy?.["腾位尺子说明"] || rule.text}</div>
      </div>

      <div className="panel table-scroll">
        <table className="cache-table">
          <thead>
            <tr>
              <th>ID</th><th>键摘要</th><th>产物指纹</th><th>KB</th><th>命中次数</th>
              <th>写入序</th><th>写入时间(UTC)</th><th>态</th><th>离有效痕迹 / 驱逐依据</th>
            </tr>
          </thead>
          <tbody>
            {list.map((x) => (
              <tr key={x.id} className={x.state === "驱逐" ? "row-evicted" : x.state === "作废" ? "row-dead" : ""}>
                <td className="mono">{x.id}</td>
                <td className="mono">{x.key_digest}</td>
                <td className="mono">{x.artifact_fp}</td>
                <td>{x.size_kb}</td>
                <td><b className={x.hits >= 5 ? "hits-high" : ""}>{x.hits}</b></td>
                <td className="mono">{x.write_seq ?? x.id}</td>
                <td className="mono time">{x.at}</td>
                <td><StateBadge x={x} /></td>
                <td className="trace-cell">{x.state === "驱逐" ? (x.evict_reason || "已置驱逐") : "—"}</td>
              </tr>
            ))}
            {list.length === 0 && <tr><td colSpan={9}>暂无缓存格</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="panel fill-panel">
        <h2 className="panel-title">fill-new-slot · 全新键未命中落格</h2>
        <p className="lead" style={{ marginBottom: 10 }}>
          键摘要必须与本工程已有有效格<b>不重复</b>，否则落不进未命中。满员（有效 {shown} / 上限 {policy?.max_entries ?? "?"}）时按上面尺子驱一添一；低于上限的 under-cap 对照袋只添不驱。
        </p>
        <div className="row">
          <label style={{ minWidth: 320 }}>全新键摘要
            <input value={key} placeholder="例如 dig-fresh-20261205-01（留空自动生成）" onChange={(e) => setKey(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !busy) runFill(); }} />
          </label>
          <button onClick={runFill} disabled={busy}>{busy ? "落格中…" : "执行 fill-new-slot 未命中落格"}</button>
        </div>
        {err && <div className="msg msg-err">{err}</div>}
        {result && (
          <div className="fill-result">
            <div className="fill-summary">
              <div className="sum-cell"><div className="n">{result.结果}</div><div className="l">裁决结果</div></div>
              <div className="sum-cell"><div className="n">{result["尺子文案"]}</div><div className="l">本次尺子</div></div>
              <div className="sum-cell"><div className="n">{result["新格"]?.id ?? "-"}</div><div className="l">新格 ID（{result["新格"]?.key_digest}）</div></div>
              <div className={`sum-cell ${result.驱逐 ? "sum-evict" : "sum-ok"}`}>
                <div className="n">{result.驱逐 ? `赶走 #${result.驱逐.id}` : "未驱逐"}</div>
                <div className="l">{result.驱逐 ? `${result.驱逐.key_digest}（击次${result.驱逐.hits}，写入序${result.驱逐.write_seq ?? result.驱逐.id}）` : "under-cap 只添不驱"}</div>
              </div>
              <div className="sum-cell"><div className="n">{(result.落格后有效IDs || []).join(", ")}</div><div className="l">落格后有效集合 IDs（{result.有效条数} 条）</div></div>
            </div>
            <pre className="msg">{JSON.stringify(result, null, 2)}</pre>
          </div>
        )}
      </div>
    </div>
  );
}
