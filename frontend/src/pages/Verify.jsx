import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [v, setV] = useState(null);
  const [proj, setProj] = useState("深度正常可复用");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const load = async () => setV(await api.verify(1));
  useEffect(() => { load().catch((e) => setErr(String(e))); }, []);
  const save = async () => {
    setErr("");
    try {
      const r = await api.setVerify({ 工程ID: 1, 投影: proj });
      setV(r);
      setMsg(JSON.stringify(r, null, 2));
    } catch (e) {
      setErr(String(e));
    }
  };
  return (
    <div>
      <h1>对照屏</h1>
      <p className="lead">投影文案与实测有效条数对照；深度变化必须用「驱一添一」解释，禁止只报深度不变。</p>
      <div className="row">
        <label>投影文案<input value={proj} onChange={(e) => setProj(e.target.value)} style={{ minWidth: 280 }} /></label>
        <button onClick={save}>写入投影</button>
        <button className="secondary" onClick={load}>刷新</button>
      </div>
      {err && <div className="msg msg-err">{err}</div>}
      {v && (
        <>
          <div className="kpi">
            <div className="cell"><div className="n">{v.深度}</div><div className="l">实测深度（有效条数）</div></div>
            <div className="cell"><div className="n">{v.上限}</div><div className="l">上限条数</div></div>
            <div className="cell"><div className="n" style={{ fontSize: 16 }}>{v["腾位尺子"] || "-"}</div><div className="l">当前腾位尺子</div></div>
            <div className="cell"><div className="n" style={{ fontSize: 16 }}>{v.实测}</div><div className="l">实测摘要</div></div>
            <div className="cell"><div className="n" style={{ fontSize: 16 }}>{v.投影?.projection || "-"}</div><div className="l">投影</div></div>
          </div>
          <div className="panel explain-panel">
            <h2 className="panel-title">深度账解释（驱一添一）</h2>
            <div className="explain-text">{v.深度解释}</div>
            {v.最近腾位 && (
              <div className="fill-summary" style={{ marginTop: 12 }}>
                <div className="sum-cell sum-evict">
                  <div className="n">被驱 #{v.最近腾位.被驱ID}</div>
                  <div className="l">{v.最近腾位.被驱键} · 击次{v.最近腾位.被驱击次} · 写入序{v.最近腾位.被驱写入序}</div>
                </div>
                <div className="sum-cell sum-ok">
                  <div className="n">添入 #{v.最近腾位.新格ID}</div>
                  <div className="l">{v.最近腾位.新格键}</div>
                </div>
                <div className="sum-cell">
                  <div className="n" style={{ fontSize: 16 }}>{v.最近腾位.尺子文案}</div>
                  <div className="l">本次让位尺子 · 驱逐时刻 {v.最近腾位.驱逐时刻}</div>
                </div>
              </div>
            )}
          </div>
        </>
      )}
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
