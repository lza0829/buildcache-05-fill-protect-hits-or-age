from __future__ import annotations

from app.services.common import now, row

# 策钉页「腾位尺子」的两个正式档位（持久化到 policy.evict_rule）
RULE_HIT_GUARD = "hit_guard"      # 跟命中次数护栏：满员赶击次更低者，高击次格必留
RULE_WRITE_ORDER = "write_order"   # 跟写入先后：可核最旧写入先走，击次再高也不留最旧

RULE_LABELS = {
    RULE_HIT_GUARD: "命中次数护栏",
    RULE_WRITE_ORDER: "写入先后",
}

RULE_DESCRIPTIONS = {
    RULE_HIT_GUARD: "满员时赶走击次最低的格；当前有效集合里击次更高的格必须保留，同击次取舍由实现按写入序确定性兜底",
    RULE_WRITE_ORDER: "满员时赶走可核写入序最旧（write_seq/写入时间最早）的格；击次再高也不得借护栏留住最旧格",
}

_VALID_RULES = set(RULE_LABELS)


def normalize_rule(raw) -> str:
    """把策钉页/接口可能传来的中文档位或英文别名归一为正式档位。

    无法识别时抛 ValueError，由路由转成 400——尺子抄不到/认不出就不能定谁让位。
    """
    if raw is None:
        return RULE_WRITE_ORDER
    if isinstance(raw, str):
        s = raw.strip()
    else:
        s = str(raw).strip()
    if not s:
        return RULE_WRITE_ORDER
    if s in _VALID_RULES:
        return s
    compact = s.lower().replace("-", "_").replace(" ", "").replace("　", "")
    if compact in _VALID_RULES:
        return compact
    if compact in ("hit", "hits", "hitcount", "hit_count", "hits_guard", "guard_hits", "ci", "jici"):
        return RULE_HIT_GUARD
    if compact in ("order", "write", "oldest", "writeorder", "writetime", "write_time",
                   "writeseq", "write_seq", "creationorder", "oldestwrite", "xianhou", "xieru"):
        return RULE_WRITE_ORDER
    # 中文自然语言档位：按语义关键字归类（命中/击次 -> 护栏；写入/先后/最旧 -> 先后）
    if ("命中" in s) or ("击次" in s) or ("hit" in compact):
        return RULE_HIT_GUARD
    if ("写入" in s) or ("先后" in s) or ("最旧" in s) or ("旧" in s) or ("order" in compact) or ("oldest" in compact) or ("write" in compact):
        return RULE_WRITE_ORDER
    raise ValueError(f"未知腾位尺子档位: {raw!r}")


def rule_label(rule: str | None) -> str:
    try:
        return RULE_LABELS.get(normalize_rule(rule), str(rule or ""))
    except ValueError:
        return str(rule or "")


def enrich_policy(p: dict | None) -> dict:
    """给策钉行补上中文尺子文案，供策钉页与缓存格名单旁直接认读。"""
    if not p:
        return p
    rule = normalize_rule(p.get("evict_rule"))
    p = dict(p)
    p["evict_rule"] = rule
    p["腾位尺子"] = RULE_LABELS[rule]
    p["腾位尺子说明"] = RULE_DESCRIPTIONS[rule]
    return p


def valid_ids(conn, project_id: int) -> list[int]:
    return [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM cache_entries WHERE project_id=? AND state='有效' "
            "ORDER BY COALESCE(write_seq, id) ASC, id ASC",
            (project_id,),
        ).fetchall()
    ]


def next_write_seq(conn) -> int:
    """全局单调写入序：与插入先后一致，跨工程也不重号。"""
    return int(
        conn.execute("SELECT COALESCE(MAX(write_seq), 0) + 1 AS s FROM cache_entries").fetchone()["s"]
    )


def choose_victim(conn, project_id: int, rule: str) -> dict | None:
    """按尺子从当前有效集合里选出必须让位的一格。

    - hit_guard：hits 升序（更低击次先走）；同击次按写入序升序确定性取舍。
      注意绝不选击次更高的格——高击次格在存在更低击次时不可能被选中。
    - write_order：COALESCE(write_seq, id) 升序、at 升序兜底——可核最旧写入先走。
    """
    rule = normalize_rule(rule)
    if rule == RULE_HIT_GUARD:
        return conn.execute(
            """
            SELECT * FROM cache_entries
            WHERE project_id=? AND state='有效'
            ORDER BY hits ASC, COALESCE(write_seq, id) ASC, id ASC
            LIMIT 1
            """,
            (project_id,),
        ).fetchone()
    return conn.execute(
        """
        SELECT * FROM cache_entries
        WHERE project_id=? AND state='有效'
        ORDER BY COALESCE(write_seq, id) ASC, at ASC, id ASC
        LIMIT 1
        """,
        (project_id,),
    ).fetchone()


def _victim_trace(v: dict, rule: str) -> str:
    if rule == RULE_HIT_GUARD:
        return (
            f"尺子=命中次数护栏; 选择依据=有效集合中击次最低(hits={v['hits']}); "
            f"同击次按写入序兜底; 被驱 id={v['id']} 键={v['key_digest']} "
            f"击次={v['hits']} 写入序={v['write_seq'] if v['write_seq'] is not None else v['id']} "
            f"写入时间={v['at']}"
        )
    return (
        f"尺子=写入先后; 选择依据=可核最旧写入(write_seq="
        f"{v['write_seq'] if v['write_seq'] is not None else v['id']}, at={v['at']}); "
        f"被驱 id={v['id']} 键={v['key_digest']} 击次={v['hits']} "
        f"写入序={v['write_seq'] if v['write_seq'] is not None else v['id']} 写入时间={v['at']}"
    )


def evict_for_capacity(conn, project_id: int, pol: dict) -> dict:
    """满员让位的唯一后端入口：只听策钉页持久化的腾位尺子。

    规则：有效条数 < 上限 -> under-cap 对照袋，两把尺子下都绝不驱逐；
          有效条数 >= 上限 -> 按当前尺子选一格置为「驱逐」，写离有效痕迹与台账事件。
    返回结构化腾位账（未发生时 发生=False）。调用方在同一事务内继续落新格。
    """
    max_entries = int(pol["max_entries"])
    depth = int(
        conn.execute(
            "SELECT COUNT(*) AS c FROM cache_entries WHERE project_id=? AND state='有效'",
            (project_id,),
        ).fetchone()["c"]
    )
    rule = normalize_rule(pol.get("evict_rule"))
    label = RULE_LABELS[rule]
    if depth < max_entries:
        return {
            "发生": False,
            "工程ID": project_id,
            "尺子": rule,
            "尺子文案": label,
            "有效条数": depth,
            "上限条数": max_entries,
            "理由": f"有效{depth}条低于上限{max_entries}（under-cap），驱一添一不触发，本次只添不驱",
            "被驱": None,
        }

    victim = choose_victim(conn, project_id, rule)
    if victim is None:
        return {
            "发生": False,
            "工程ID": project_id,
            "尺子": rule,
            "尺子文案": label,
            "有效条数": depth,
            "上限条数": max_entries,
            "理由": "满员但有效集合为空，无可驱逐格",
            "被驱": None,
        }
    v = dict(victim)
    trace = _victim_trace(v, rule)
    ts = now()
    conn.execute(
        "UPDATE cache_entries SET state='驱逐', evicted_at=?, evict_reason=? "
        "WHERE id=? AND project_id=? AND state='有效'",
        (ts, trace, v["id"], project_id),
    )
    retained = valid_ids(conn, project_id)
    conn.execute(
        "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
        (project_id, "腾位驱逐", trace + f"; 驱逐后留存有效IDs={retained}", ts),
    )
    return {
        "发生": True,
        "工程ID": project_id,
        "尺子": rule,
        "尺子文案": label,
        "有效条数": depth,
        "上限条数": max_entries,
        "理由": trace,
        "被驱": {
            "id": v["id"],
            "key_digest": v["key_digest"],
            "artifact_fp": v["artifact_fp"],
            "hits": v["hits"],
            "write_seq": v["write_seq"] if v["write_seq"] is not None else v["id"],
            "at": v["at"],
            "evicted_at": ts,
            "evict_reason": trace,
            "标识": str(v["id"]),
        },
        "驱逐后有效IDs": retained,
    }
