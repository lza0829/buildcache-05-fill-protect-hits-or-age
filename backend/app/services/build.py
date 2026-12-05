from __future__ import annotations
from app.db import db
from app.services.common import now, row, rows
from app.services.eviction import (
    RULE_LABELS,
    enrich_policy,
    evict_for_capacity,
    normalize_rule,
    next_write_seq,
    valid_ids,
)


def overview(project_id: int = 1) -> dict:
    with db() as conn:
        p = row(conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone())
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        depth = conn.execute(
            "SELECT COUNT(*) AS c FROM cache_entries WHERE project_id=? AND state='有效'",
            (project_id,),
        ).fetchone()["c"]
        size = conn.execute(
            "SELECT COALESCE(SUM(size_kb),0) AS s FROM cache_entries WHERE project_id=? AND state='有效'",
            (project_id,),
        ).fetchone()["s"]
        return {"工程": p, "策钉": pol, "有效条数": depth, "占用KB": size}


def list_projects() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM projects ORDER BY id").fetchall())


def list_modules(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM modules WHERE project_id=? ORDER BY id", (project_id,)
            ).fetchall()
        )


def list_changes(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM changes WHERE project_id=? ORDER BY id DESC LIMIT 40",
                (project_id,),
            ).fetchall()
        )


def add_change(project_id: int, path: str, digest: str) -> dict:
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO changes(project_id, path, digest, state, at) VALUES (?,?,?,?,?)",
            (project_id, path, digest, "待编", now()),
        )
        cid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (project_id, "变更", f"{path}:{digest}", now()),
        )
        return row(conn.execute("SELECT * FROM changes WHERE id=?", (cid,)).fetchone())


def list_jobs(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM jobs WHERE project_id=? ORDER BY id DESC LIMIT 40",
                (project_id,),
            ).fetchall()
        )


def list_cache(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? ORDER BY id",
                (project_id,),
            ).fetchall()
        )


def list_artifacts(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM artifacts WHERE project_id=? ORDER BY id DESC LIMIT 40",
                (project_id,),
            ).fetchall()
        )


def get_policy() -> dict:
    with db() as conn:
        return enrich_policy(row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone()))


def set_policy(**kwargs) -> dict:
    allowed = {"max_entries", "ttl_min", "auto_invalidate", "freeze", "evict_rule"}
    fields = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
    if "max_entries" in fields:
        try:
            fields["max_entries"] = int(fields["max_entries"])
        except (TypeError, ValueError):
            raise ValueError("上限条数必须是正整数")
        if fields["max_entries"] < 1:
            raise ValueError("上限条数必须 >= 1")
    if "evict_rule" in fields:
        fields["evict_rule"] = normalize_rule(fields["evict_rule"])
    if not fields:
        return get_policy()
    sets = ", ".join(f"{k}=?" for k in fields)
    label_parts = []
    if "max_entries" in fields:
        label_parts.append(f"上限条数={fields['max_entries']}")
    if "ttl_min" in fields:
        label_parts.append(f"TTL分钟={fields['ttl_min']}")
    if "auto_invalidate" in fields:
        label_parts.append(f"自动作废={fields['auto_invalidate']}")
    if "freeze" in fields:
        label_parts.append(f"冻结={fields['freeze']}")
    if "evict_rule" in fields:
        label_parts.append(f"腾位尺子={RULE_LABELS[fields['evict_rule']]}({fields['evict_rule']})")
    with db() as conn:
        conn.execute(f"UPDATE policy SET {sets} WHERE id=1", tuple(fields.values()))
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (1, '策钉', ?, ?)",
            ("策钉页保存确认: " + "; ".join(label_parts), now()),
        )
        return enrich_policy(row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone()))


def decide_hit(project_id: int, key_digest: str, force_miss: bool = False) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒裁", "命中": "否", "说明": "策钉冻结中"}
        ent = row(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? AND key_digest=? AND state='有效'",
                (project_id, key_digest),
            ).fetchone()
        )
        hit = bool(ent) and not force_miss
        if hit:
            hit_detail = f"命中 {key_digest}（格id={ent['id']}，击次 {ent['hits']}→{ent['hits'] + 1}）"
            cur = conn.execute(
                "INSERT INTO jobs(project_id, change_id, kind, state, cache_hit, at, detail) VALUES (?,?,?,?,?,?,?)",
                (project_id, None, "命中判", "完成", "是", now(), hit_detail),
            )
            jid = cur.lastrowid
            conn.execute(
                "UPDATE cache_entries SET hits=hits+1 WHERE id=?", (ent["id"],)
            )
            detail = f"命中 {key_digest}"
            evict_account = None
        else:
            cur = conn.execute(
                "INSERT INTO jobs(project_id, change_id, kind, state, cache_hit, at, detail) VALUES (?,?,?,?,?,?,?)",
                (project_id, None, "命中判", "完成", "否", now(), f"未命中落格 键={key_digest}"),
            )
            jid = cur.lastrowid
            fp = f"fp-{key_digest[-4:]}-{jid}"
            size = 100 + (jid % 50)
            # 未命中落格同样只听策钉页腾位尺子：满员才驱一添一，under-cap 不驱
            evict_account = evict_for_capacity(conn, project_id, pol)
            seq = next_write_seq(conn)
            conn.execute(
                "INSERT INTO cache_entries(project_id, key_digest, artifact_fp, size_kb, hits, state, at, write_seq, evicted_at, evict_reason) "
                "VALUES (?,?,?,?,0,'有效',?, ?, NULL, '')",
                (project_id, key_digest, fp, size, now(), seq),
            )
            new_id = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
            conn.execute(
                "INSERT INTO artifacts(project_id, job_id, name, fingerprint, size_kb, at) VALUES (?,?,?,?,?,?)",
                (project_id, jid, f"out-{jid}.o", fp, size, now()),
            )
            if evict_account.get("发生"):
                v = evict_account["被驱"]
                detail = (
                    f"未命中落缓存 {key_digest}（新格id={new_id}）；"
                    f"按{evict_account['尺子文案']}腾位，赶走 id={v['id']} {v['key_digest']}"
                )
            else:
                detail = f"未命中落缓存 {key_digest}（新格id={new_id}）；{evict_account.get('理由', '未触发腾位')}"
            conn.execute(
                "UPDATE jobs SET detail=? WHERE id=?",
                (f"未命中落格 键={key_digest} 新格id={new_id}；{detail.split('；', 1)[-1]}", jid),
            )
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (project_id, "命中判", detail, now()),
        )
        return {
            "结果": "完成",
            "命中": "是" if hit else "否",
            "任务ID": jid,
            "说明": detail,
            "腾位账": evict_account,
        }


def fill_new_slot(project_id: int, key_digest: str) -> dict:
    """fill-new-slot：对全新键走未命中落格，满员时按策钉页当前腾位尺子驱一添一。

    与「命中判」不同，这是专门的新槽位入口：键必须在本工程有效集合中不存在，
    否则不算未命中、不落格、不腾位（避免和已有格摘要重复）。
    """
    key = (key_digest or "").strip()
    if not key:
        return {"结果": "失败", "动作": "fill-new-slot", "说明": "缺键摘要"}
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        rule = normalize_rule(pol.get("evict_rule"))
        rule_label = RULE_LABELS[rule]
        if pol.get("freeze") == "是":
            return {
                "结果": "冻结拒裁", "动作": "fill-new-slot", "命中": "否",
                "尺子": rule, "尺子文案": rule_label,
                "说明": "策钉冻结中，fill-new-slot 不落格、不腾位",
            }
        existing = row(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? AND key_digest=? AND state='有效'",
                (project_id, key),
            ).fetchone()
        )
        if existing:
            return {
                "结果": "已存在有效格",
                "动作": "fill-new-slot",
                "命中": "是",
                "尺子": rule,
                "尺子文案": rule_label,
                "工程ID": project_id,
                "已有格": existing,
                "说明": f"键 {key} 与有效格 id={existing['id']} 摘要重复，落不进未命中；未腾位、未新增",
            }

        before_ids = valid_ids(conn, project_id)
        job_detail = f"fill-new-slot 未命中落格 键={key}"
        cur = conn.execute(
            "INSERT INTO jobs(project_id, change_id, kind, state, cache_hit, at, detail) VALUES (?,?,?,?,?,?,?)",
            (project_id, None, "fill-new-slot", "完成", "否", now(), job_detail),
        )
        jid = cur.lastrowid
        fp = f"fp-{key[-4:]}-{jid}"
        size = 100 + (jid % 50)

        account = evict_for_capacity(conn, project_id, pol)

        seq = next_write_seq(conn)
        ins = conn.execute(
            "INSERT INTO cache_entries(project_id, key_digest, artifact_fp, size_kb, hits, state, at, write_seq, evicted_at, evict_reason) "
            "VALUES (?,?,?,?,0,'有效',?, ?, NULL, '')",
            (project_id, key, fp, size, now(), seq),
        )
        new_id = ins.lastrowid
        conn.execute(
            "INSERT INTO artifacts(project_id, job_id, name, fingerprint, size_kb, at) VALUES (?,?,?,?,?,?)",
            (project_id, jid, f"out-{jid}.o", fp, size, now()),
        )

        after_rows = rows(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? AND state='有效' "
                "ORDER BY COALESCE(write_seq, id) ASC, id ASC",
                (project_id,),
            ).fetchall()
        )
        after_ids = [r["id"] for r in after_rows]
        new_row = row(conn.execute("SELECT * FROM cache_entries WHERE id=?", (new_id,)).fetchone())
        evicted_row = None
        if account.get("发生"):
            evicted_row = row(
                conn.execute("SELECT * FROM cache_entries WHERE id=?", (account["被驱"]["id"],)).fetchone()
            )
            tail = f"；腾位赶走 id={account['被驱']['id']} {account['被驱']['key_digest']}（{rule_label}）"
        else:
            tail = f"；{account.get('理由', '未触发腾位')}"
        placement_detail = f"fill-new-slot 未命中落格 键={key} 新格id={new_id} 指纹={fp} 任务id={jid}{tail}"
        conn.execute("UPDATE jobs SET detail=? WHERE id=?", (placement_detail, jid))
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (project_id, "fill-new-slot", placement_detail, now()),
        )

        return {
            "结果": "完成",
            "动作": "fill-new-slot",
            "命中": "否",
            "工程ID": project_id,
            "任务ID": jid,
            "产物指纹": fp,
            "尺子": rule,
            "尺子文案": rule_label,
            "上限条数": int(pol["max_entries"]),
            "落格前有效IDs": before_ids,
            "新格": new_row,
            "驱逐": evicted_row or None,
            "腾位账": account,
            "落格后有效IDs": after_ids,
            "有效集合": [
                {
                    "id": r["id"],
                    "标识": str(r["id"]),
                    "key_digest": r["key_digest"],
                    "hits": r["hits"],
                    "write_seq": r["write_seq"] if r["write_seq"] is not None else r["id"],
                    "at": r["at"],
                    "state": r["state"],
                }
                for r in after_rows
            ],
            "有效条数": len(after_ids),
            "说明": placement_detail,
        }


def invalidate(project_id: int, entry_id: int | None = None, key_digest: str | None = None) -> dict:
    with db() as conn:
        if entry_id:
            conn.execute(
                "UPDATE cache_entries SET state='作废' WHERE id=? AND project_id=?",
                (entry_id, project_id),
            )
            target = f"id={entry_id}"
        elif key_digest:
            conn.execute(
                "UPDATE cache_entries SET state='作废' WHERE key_digest=? AND project_id=? AND state='有效'",
                (key_digest, project_id),
            )
            target = key_digest
        else:
            return {"结果": "失败", "说明": "缺目标"}
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (project_id, "作废", target, now()),
        )
        return {"结果": "完成", "目标": target}


def start_half(project_id: int, target: str) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        snap = f"max={pol['max_entries']};ttl={pol['ttl_min']}"
        cur = conn.execute(
            "INSERT INTO inflight(project_id, kind, target, state, policy_snap, at) VALUES (?,?,?,?,?,?)",
            (project_id, "半编", target, "进行中", snap, now()),
        )
        return {"结果": "已起", "半编ID": cur.lastrowid, "策钉快照": snap}


def finish_half(half_id: int, success: bool = True) -> dict:
    with db() as conn:
        h = row(conn.execute("SELECT * FROM inflight WHERE id=?", (half_id,)).fetchone())
        if not h or h["state"] != "进行中":
            return {"结果": "失败", "说明": "无进行中半编"}
        state = "成功" if success else "失败"
        conn.execute("UPDATE inflight SET state=? WHERE id=?", (state, half_id))
        if not success:
            conn.execute(
                "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
                (h["project_id"], "半编失败", h["target"], now()),
            )
            return {"结果": "完成", "半编态": state}
        project_id = h["project_id"]
        target = h["target"]
    decide = decide_hit(project_id, target, force_miss=True)
    return {"结果": "完成", "半编态": state, "收口": decide}


def list_inflight(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM inflight WHERE project_id=? ORDER BY id DESC LIMIT 20",
                (project_id,),
            ).fetchall()
        )


def list_events(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM events WHERE project_id=? ORDER BY id DESC LIMIT 50",
                (project_id,),
            ).fetchall()
        )


def get_verify(project_id: int) -> dict:
    with db() as conn:
        proj = row(
            conn.execute(
                "SELECT * FROM verify_proj WHERE project_id=? ORDER BY id DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        )
        depth = conn.execute(
            "SELECT COUNT(*) AS c FROM cache_entries WHERE project_id=? AND state='有效'",
            (project_id,),
        ).fetchone()["c"]
        pol = enrich_policy(row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone()))
        measured = f"有效{depth}条/上限{pol['max_entries']}"
        last_ev = row(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? AND state='驱逐' "
                "ORDER BY COALESCE(evicted_at, at) DESC, id DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        )
        last_new = row(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? ORDER BY id DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        )
        explanation = (
            f"实测有效深度 {depth} 条，上限 {pol['max_entries']} 条，当前尺子「{pol['腾位尺子']}」。"
        )
        last_evict_account = None
        if last_ev is not None and last_new is not None and last_ev.get("evicted_at"):
            rule_now = pol["腾位尺子"]
            explanation += (
                f"最近一次满员落格按{rule_now}驱一添一：赶走 #{last_ev['id']} {last_ev['key_digest']}"
                f"（击次{last_ev['hits']}，写入序{last_ev['write_seq'] if last_ev['write_seq'] is not None else last_ev['id']}），"
                f"添入 #{last_new['id']} {last_new['key_digest']}；"
                f"出一进一、净变化 0，深度保持 {depth}，并非深度不变而无腾位。"
            )
            last_evict_account = {
                "被驱ID": last_ev["id"],
                "被驱键": last_ev["key_digest"],
                "被驱击次": last_ev["hits"],
                "被驱写入序": last_ev["write_seq"] if last_ev["write_seq"] is not None else last_ev["id"],
                "被驱时间": last_ev["at"],
                "驱逐时刻": last_ev["evicted_at"],
                "驱逐依据": last_ev["evict_reason"],
                "新格ID": last_new["id"],
                "新格键": last_new["key_digest"],
                "尺子": pol["evict_rule"],
                "尺子文案": pol["腾位尺子"],
            }
        else:
            explanation += "当前尚无满员腾位记录；未触顶时落格只添不驱，深度随添格增加。"
        return {
            "投影": proj,
            "实测": measured,
            "深度": depth,
            "上限": pol["max_entries"],
            "尺子": pol["evict_rule"],
            "腾位尺子": pol["腾位尺子"],
            "深度解释": explanation,
            "最近腾位": last_evict_account,
        }


def set_verify(project_id: int, projection: str) -> dict:
    with db() as conn:
        conn.execute(
            "INSERT INTO verify_proj(project_id, kind, projection, at) VALUES (?,?,?,?)",
            (project_id, "缓存深度", projection, now()),
        )
        return get_verify(project_id)


def fingerprint_check(project_id: int, fingerprint: str) -> dict:
    with db() as conn:
        art = row(
            conn.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND fingerprint=?",
                (project_id, fingerprint),
            ).fetchone()
        )
        cache = row(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? AND artifact_fp=?",
                (project_id, fingerprint),
            ).fetchone()
        )
        ok = bool(art) and bool(cache) and cache.get("state") == "有效"
        return {
            "结果": "一致" if ok else "不一致",
            "产物": art,
            "缓存格": cache,
        }
