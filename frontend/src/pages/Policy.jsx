import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api";

const RULE_OPTIONS = [
  {
    value: "write_order",
    label: "写入先后（最旧写入先走）",
    hint: "满员时赶走可核写入序最旧的格；击次再高也不得借护栏留住最旧格。",
  },
  {
    value: "hit_guard",
    label: "命中次数护栏（赶低击次，护高击次）",
    hint: "满员时赶走击次最低的格；当前有效集合里击次更高的格必须保留，同击次按写入序确定性兜底。",
  },
];

function normalizeForm(p) {
  return {
    max_entries: String(p.max_entries ?? ""),
    ttl_min: String(p.ttl_min ?? ""),
    auto_invalidate: p.auto_invalidate || "是",
    freeze: p.freeze || "否",
    evict_rule: p.evict_rule || "write_order",
  };
}

export default function Policy() {
  const [server, setServer] = useState(null); // 已保存确认的策钉
  const [form, setForm] = useState(null);       // 页面上未确认的编辑
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const load = async () => {
    const p = await api.policy();
    setServer(p);
    setForm(normalizeForm(p));
    setErr("");
  };
  useEffect(() => { load().catch((e) => setErr(String(e))); }, []);

  const dirty = useMemo(
    () => !!server && !!form && JSON.stringify(form) !== JSON.stringify(normalizeForm(server)),
    [server, form],
  );
  const selectedRule = RULE_OPTIONS.find((o) => o.value === form?.evict_rule) || RULE_OPTIONS[0];

  const set = (k, v) => {
    setForm((f) => ({ ...f, [k]: v }));
    setMsg("");
  };

  const save = async () => {
    setErr("");
    const max = Number(form.max_entries);
    const ttl = Number(form.ttl_min);
    if (!Number.isInteger(max) || max < 1) {
      setErr("上限条数必须是 >= 1 的整数；未保存，条数与成员维持已确认值。");
      return;
    }
    if (!Number.isInteger(ttl) || ttl < 0) {
      setErr("TTL分钟必须是 >= 0 的整数；未保存。");
      return;
    }
    setSaving(true);
    try {
      const r = await api.setPolicy({
        上限条数: max,
        TTL分钟: ttl,
        自动作废: form.auto_invalidate,
        冻结: form.freeze,
        腾位尺子: form.evict_rule,
      });
      setServer(r);
      setForm(normalizeForm(r));
      setMsg(`已保存确认：上限条数 ${r.max_entries}；腾位尺子 = ${r["腾位尺子"]}（${r.evict_rule}）。满员 fill-new-slot 即刻按此尺子让位。`);
    } catch (e) {
      setErr("保存被拒绝：" + (e.message || e));
    } finally {
      setSaving(false);
    }
  };

  const revert = () => {
    if (server) setForm(normalizeForm(server));
    setErr("");
    setMsg("已放弃未确认修改，页面退回策钉页已保存值。");
  };

  if (!form) return <div>加载中…</div>;
  const activeRule = RULE_OPTIONS.find((o) => o.value === server?.evict_rule);

  return (
    <div>
      <h1>策钉页</h1>
      <p className="lead">缓存上限、TTL、自动作废、冻结，以及满员让位只听这一把的「腾位尺子」。上限条数输入替不了尺子。</p>

      <div className={`rule-banner ${server?.evict_rule === "hit_guard" ? "rule-hit" : "rule-order"}`}>
        <div className="rule-banner-title">
          当前已生效腾位尺子：<b>{server?.["腾位尺子"] || activeRule?.label}</b>
          <span className="rule-code">{server?.evict_rule || "write_order"}</span>
        </div>
        <div className="rule-banner-hint">{server?.["腾位尺子说明"] || activeRule?.hint}</div>
        <div className="rule-banner-sub">策钉页保存确认后才生效；后端重启后仍保留。缓存格名单旁同步显示这把尺子。</div>
      </div>

      <div className="panel">
        <div className="row">
          <label>上限条数
            <input type="number" min={1} value={form.max_entries} onChange={(e) => set("max_entries", e.target.value)} />
          </label>
          <label>TTL分钟<input type="number" min={0} value={form.ttl_min} onChange={(e) => set("ttl_min", e.target.value)} /></label>
          <label>自动作废
            <select value={form.auto_invalidate} onChange={(e) => set("auto_invalidate", e.target.value)}>
              <option>是</option><option>否</option>
            </select>
          </label>
          <label>冻结
            <select value={form.freeze} onChange={(e) => set("freeze", e.target.value)}>
              <option>否</option><option>是</option>
            </select>
          </label>
        </div>
        <div className="row">
          <label className="rule-select-label">腾位尺子（满员让位规则）
            <select value={form.evict_rule} onChange={(e) => set("evict_rule", e.target.value)}>
              {RULE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </label>
        </div>
        <div className="rule-option-hint">本档说明：{selectedRule.hint}</div>
        <div className="row" style={{ marginTop: 14 }}>
          <button onClick={save} disabled={saving || !dirty}>{saving ? "保存中…" : "保存确认"}</button>
          <button className="secondary" onClick={revert} disabled={!dirty}>放弃未存修改</button>
          <button className="secondary" onClick={load}>重新抄录</button>
          {dirty
            ? <span className="dirty-tag">● 改上限/尺子尚未保存确认：此刻离开本页，条数与成员相关改动一起退回已确认值（半满未存停在「改上限未确认」）</span>
            : <span className="saved-tag">○ 策钉已保存确认，与后端一致</span>}
        </div>
        {err && <div className="msg msg-err">{err}</div>}
        {msg && !err && <div className="msg">{msg}</div>}
      </div>
    </div>
  );
}
