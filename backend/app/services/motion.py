from __future__ import annotations

import threading

from app.db import db, rows, one, log


# 互锁环「开门点动动前闸口」的两档。同一拍只允许这一枚闸决定 IL-DOOR 断开时的
# door-open-jog 成败；互锁列表的通断旁读、限幅钉的总互锁开关都不得顶替它。
GATE_DOOR_ID = "IL-DOOR"
GATE_MODE_REJECT = "reject"   # 开锁拒动：门断开期间点动必败，J1 角差为零
GATE_MODE_ALLOW = "allow"      # 开锁仍可动：同一断开条件下点动成功，角度真实增加
GATE_LABELS = {
    GATE_MODE_REJECT: "开锁拒动",
    GATE_MODE_ALLOW: "开锁仍可动",
}


def _policy(con):
    return one(con, "SELECT * FROM policy WHERE id=1")


def _estop(con):
    return one(con, "SELECT * FROM estop WHERE id=1")


def _interlocks_ok(con) -> bool:
    p = _policy(con)
    if not p or not p["require_interlock"]:
        return True
    open_ones = rows(con, "SELECT * FROM interlocks WHERE closed=0")
    return len(open_ones) == 0


def _ensure_door_gate(con) -> dict:
    """保证 door_gate 有且仅有 id=1 一行；老库升级时缺行则落默认拒动档。"""
    g = one(con, "SELECT * FROM door_gate WHERE id=1")
    if g is None:
        con.execute(
            "INSERT INTO door_gate(id, mode, updated_by) VALUES (1, ?, 'migrate')",
            (GATE_MODE_REJECT,),
        )
        g = one(con, "SELECT * FROM door_gate WHERE id=1")
    if g["mode"] not in GATE_LABELS:
        con.execute("UPDATE door_gate SET mode=? WHERE id=1", (GATE_MODE_REJECT,))
        g = one(con, "SELECT * FROM door_gate WHERE id=1")
    return g


def _gate_view(g: dict) -> dict:
    mode = g["mode"]
    return {
        "闸口": "door-open-jog",
        "权威": "互锁环动前闸口",
        "mode": mode,
        "档": mode,
        "档位": GATE_LABELS[mode],
        "更新时间": g.get("updated_at") or "",
        "更新者": g.get("updated_by") or "",
        "说明": (
            "IL-DOOR 护罩门断开时，door-open-jog 一律拒发，轴角保持裁前、角差为零"
            if mode == GATE_MODE_REJECT
            else "IL-DOOR 护罩门断开时，door-open-jog 照常放行，按增量真实加角"
        ),
    }


def get_door_gate():
    with db() as con:
        return _gate_view(_ensure_door_gate(con))


def set_door_gate(mode: str, by: str = "控制台"):
    mode = str(mode or "").strip().lower()
    if mode not in GATE_LABELS:
        return {"结果": "闸口设置失败", "说明": f"未知闸档 {mode!r}，只接受 reject / allow"}
    with db() as con:
        g = _ensure_door_gate(con)
        old = g["mode"]
        con.execute(
            "UPDATE door_gate SET mode=?, updated_at=datetime('now'), updated_by=? WHERE id=1",
            (mode, by),
        )
        g = one(con, "SELECT * FROM door_gate WHERE id=1")
        view = _gate_view(g)
        if old != mode:
            log(
                con,
                "动前闸",
                f"互锁环动前闸口拨为「{GATE_LABELS[mode]}」（{old}→{mode}）："
                f"IL-DOOR 断开时 door-open-jog {'拒动且角差为零' if mode == GATE_MODE_REJECT else '放行并按增量加角'}",
            )
        else:
            log(con, "动前闸", f"动前闸口复核仍在「{GATE_LABELS[mode]}」档")
        return {
            **view,
            "结果": "闸口已拨",
            "说明": f"动前闸档=「{GATE_LABELS[mode]}」；门断开时 {view['说明']}",
        }


def _door_state(con) -> dict | None:
    return one(con, "SELECT * FROM interlocks WHERE id=?", (GATE_DOOR_ID,))


def _door_open(con) -> bool:
    d = _door_state(con)
    return bool(d and not d["closed"])


# 同一轴的点动「读当前角→算目标→写绝对角」必须串行，否则并发/连点会用旧快照
# 互相覆盖（8 个 +1 最终只 +1）。单 uvicorn worker 下进程内 per-axis 锁即可；
# 不同轴互不阻塞，SQLite 写锁再兜底跨连接串行。
_AXIS_LOCKS: dict[str, threading.Lock] = {}
_AXIS_LOCKS_GUARD = threading.Lock()


def _axis_lock(axis_id: str) -> threading.Lock:
    with _AXIS_LOCKS_GUARD:
        lk = _AXIS_LOCKS.get(axis_id)
        if lk is None:
            lk = threading.Lock()
            _AXIS_LOCKS[axis_id] = lk
        return lk


def list_axes():
    with db() as con:
        return rows(con, "SELECT * FROM axes ORDER BY id")


def list_commands():
    with db() as con:
        return rows(con, "SELECT * FROM commands ORDER BY id DESC LIMIT 80")


def list_segments():
    with db() as con:
        return rows(con, "SELECT * FROM segments ORDER BY id DESC LIMIT 40")


def get_policy():
    with db() as con:
        return _policy(con)


def set_policy(soft_limit: str, speed_cap: str, estop_clears_queue: bool, require_interlock: bool):
    with db() as con:
        con.execute(
            "UPDATE policy SET soft_limit=?, speed_cap=?, estop_clears_queue=?, require_interlock=? WHERE id=1",
            (soft_limit, speed_cap, 1 if estop_clears_queue else 0, 1 if require_interlock else 0),
        )
        log(con, "policy", f"限幅钉 soft={soft_limit} speed={speed_cap} 清队={estop_clears_queue} 互锁={require_interlock}")
        return {"结果": "已保存", "说明": "限幅钉已更新"}


def list_interlocks():
    with db() as con:
        return rows(con, "SELECT * FROM interlocks ORDER BY id")


def set_interlock(iid: str, closed: bool):
    with db() as con:
        con.execute("UPDATE interlocks SET closed=? WHERE id=?", (1 if closed else 0, iid))
        log(con, "interlock", f"{iid} → {'合' if closed else '开'}")
        return {"结果": "互锁已改", "说明": f"{iid} 现为{'闭合' if closed else '断开'}"}


def get_estop():
    with db() as con:
        return _estop(con)


def engage_estop(reason: str = "手动急停"):
    with db() as con:
        p = _policy(con)
        con.execute("UPDATE estop SET engaged=1, reason=? WHERE id=1", (reason,))
        con.execute("UPDATE axes SET state='estop'")
        cut = 0
        if p and p["estop_clears_queue"]:
            cur = con.execute(
                "UPDATE commands SET status='cut', note='急停切断' WHERE status IN ('queued','running')"
            )
            cut = cur.rowcount
        else:
            con.execute(
                "UPDATE commands SET status='held', note='急停冻结' WHERE status IN ('queued','running')"
            )
        log(con, "estop", f"急停按下 · {reason} · 影响指令 {cut if p and p['estop_clears_queue'] else '冻结在途'}")
        return {"结果": "急停已按下", "说明": reason}


def clear_estop():
    with db() as con:
        e = _estop(con)
        if not e or not e["engaged"]:
            return {"结果": "无需恢复", "说明": "急停柱本来就松开"}
        if not _interlocks_ok(con):
            return {"结果": "拒恢复", "说明": "互锁环未全部闭合，恢复钥打不开"}
        con.execute("UPDATE estop SET engaged=0, reason='' WHERE id=1")
        con.execute("UPDATE axes SET state='idle' WHERE state='estop'")
        log(con, "recover", "急停松开，轴回空闲")
        return {"结果": "已恢复", "说明": "急停柱松开，轴态灯回空闲"}


def _deny_door_open_jog(con, ax: dict, axis_id: str, delta: float, gate: dict, tag: str) -> dict:
    """门断开 + 闸档=开锁拒动 的唯一拒动落点：不碰轴角、不置运动态，
    指令槽落一条 terminal 的 rejected 拒动笔，事记落可与成功点动区分的拒动条目。"""
    mode = gate["mode"]
    label = GATE_LABELS[mode]
    before = float(ax["pos"])
    intended = before + float(delta)
    tag_part = f"；名目 {tag}" if tag else ""
    note = (
        f"动前闸口=「{label}」(reject)；IL-DOOR 护罩门断开，door-open-jog 被闸口拒发；"
        f"{axis_id} 角保持 {before:.1f}（角差 0.0）{tag_part}"
    )
    cur = con.execute(
        "INSERT INTO commands(axis_id, kind, target, speed, status, note) VALUES (?,?,?,?, 'rejected', ?)",
        (axis_id, "jog", intended, ax["vel_limit"], note),
    )
    cid = cur.lastrowid
    log(
        con,
        "开门点动·拒",
        f"IL-DOOR 断开 · 闸档「{label}」 → {axis_id} door-open-jog Δ={delta:g} 拒动；"
        f"角 {before:.1f} 裁前保持，角差 0.0，轴态空闲；拒动笔指令 #{cid} 落 rejected{tag_part}",
    )
    return {
        "结果": "拒动",
        "说明": (
            f"动前闸口档为「{label}」：护罩门 IL-DOOR 断开期间，{axis_id} 的 door-open-jog 必须拒动，"
            f"{axis_id} 角保持裁前 {before:.1f}（角差 0.0）。把互锁环动前闸拨到「开锁仍可动」，同门态再点才会放行。"
        ),
        "权威": "互锁环动前闸口",
        "gate": "door-open-jog",
        "mode": mode,
        "闸档": mode,
        "档位": label,
        "门态": "IL-DOOR 断开",
        "门开": True,
        "角差": 0.0,
        "前角": before,
        "后角": before,
        "放行": False,
        "指令号": cid,
    }


def enqueue_jog(axis_id: str, delta: float, speed: float | None = None, tag: str | None = None):
    # 同轴向点动串行化，杜绝并发/连点的读-改-写丢增量（F1）。
    lk = _axis_lock(str(axis_id))
    lk.acquire()
    try:
        return _enqueue_jog_impl(axis_id, delta, speed, tag)
    finally:
        lk.release()


def _enqueue_jog_impl(axis_id: str, delta: float, speed: float | None = None, tag: str | None = None):
    with db() as con:
        ax = one(con, "SELECT * FROM axes WHERE id=?", (axis_id,))
        if not ax:
            return {"结果": "失败", "说明": "轴不存在"}
        e = _estop(con)
        if e and e["engaged"]:
            return {"结果": "拒动", "说明": "急停柱按下，点动手失效"}

        # —— 同拍唯一动前权威：互锁环新开的「开门点动动前闸口」。——
        # 仅当 IL-DOOR 断开这一拍介入；门闭合时闸不拦（两档下闭合门都必须成功）。
        gate = _ensure_door_gate(con)
        door_open = _door_open(con)
        if door_open and gate["mode"] == GATE_MODE_REJECT:
            return _deny_door_open_jog(con, ax, axis_id, delta, gate, tag or "")

        # 光幕 / 示教钥匙等其余互锁，仍按限幅钉「动前要互锁合」旁守；
        # 它们不是开门这一拍的权威，不能顶替上面那枚闸。
        p = _policy(con)
        if p and p["require_interlock"]:
            others_open = rows(
                con,
                "SELECT id, name FROM interlocks WHERE closed=0 AND id<>?",
                (GATE_DOOR_ID,),
            )
            if others_open:
                names = "、".join(f"{o['id']}({o['name']})" for o in others_open)
                log(con, "reject", f"{axis_id} 点动被其余互锁断开回绝：{names}")
                return {"结果": "拒动", "说明": f"互锁环 {names} 断开，禁止点动（开门动前闸只管 IL-DOOR 这一拍）"}

        target = ax["pos"] + delta
        note = ""
        if p["soft_limit"] == "reject" and (target < ax["soft_min"] or target > ax["soft_max"]):
            log(con, "reject", f"{axis_id} 点动越软限拒发")
            return {"结果": "拒发", "说明": f"目标 {target:.1f} 越出软限 [{ax['soft_min']},{ax['soft_max']}]"}
        if p["soft_limit"] == "clamp":
            clamped = min(max(target, ax["soft_min"]), ax["soft_max"])
            if clamped != target:
                note = f"软限夹到 {clamped:.1f}"
                target = clamped
        spd = speed if speed is not None else ax["vel_limit"]
        if p["speed_cap"] == "cap" and spd > ax["vel_limit"]:
            spd = ax["vel_limit"]
            note = (note + " · " if note else "") + f"限速帽 {spd}"
        if p["speed_cap"] == "reject" and speed is not None and speed > ax["vel_limit"]:
            return {"结果": "拒发", "说明": f"速度 {speed} 超过轴限速 {ax['vel_limit']}"}
        cur = con.execute(
            "INSERT INTO commands(axis_id, kind, target, speed, status, note) VALUES (?,?,?,?, 'running', ?)",
            (axis_id, "jog", target, spd, note),
        )
        cid = cur.lastrowid
        con.execute("UPDATE axes SET pos=?, state='moving' WHERE id=?", (target, axis_id))
        con.execute("UPDATE commands SET status='done' WHERE id=?", (cid,))
        con.execute("UPDATE axes SET state='idle' WHERE id=?", (axis_id,))
        before = float(ax["pos"])
        actual_delta = round(float(target) - before, 6)
        tag_part = f"；名目 {tag}" if tag else ""
        if door_open and gate["mode"] == GATE_MODE_ALLOW:
            # 可动档 + 门仍断开：这是与拒动笔严格分开的「放行动笔」，文案不得与拒动混用。
            allow_note = ((note + " · ") if note else "") + (
                f"开门闸档「{GATE_LABELS[GATE_MODE_ALLOW]}」放行 IL-DOOR 断开点动{tag_part}"
            )
            con.execute("UPDATE commands SET note=? WHERE id=?", (allow_note, cid))
            log(
                con,
                "开门点动·放",
                f"IL-DOOR 断开 · 闸档「{GATE_LABELS[GATE_MODE_ALLOW]}」放行："
                f"{axis_id} door-open-jog Δ={delta:g} → {target:.1f}（实际角差 {actual_delta:g}）@ {spd}"
                f"；指令 #{cid} done{tag_part}",
            )
            return {
                "结果": "点动完成",
                "说明": (
                    f"动前闸档为「{GATE_LABELS[GATE_MODE_ALLOW]}」：IL-DOOR 仍断开，"
                    f"{axis_id} 的 door-open-jog 放行，角 {before:.1f} → {target:.1f}（角差 {actual_delta:g}）。"
                    + (f"（{note}）" if note else "")
                ),
                "权威": "互锁环动前闸口",
                "gate": "door-open-jog",
                "mode": GATE_MODE_ALLOW,
                "闸档": GATE_MODE_ALLOW,
                "档位": GATE_LABELS[GATE_MODE_ALLOW],
                "门态": "IL-DOOR 断开",
                "门开": True,
                "角差": actual_delta,
                "前角": before,
                "后角": float(target),
                "放行": True,
                "指令号": cid,
            }
        log(con, "jog", f"{axis_id} → {target:.1f} @ {spd}{tag_part}")
        return {
            "结果": "点动完成",
            "说明": f"{axis_id} 到 {target:.1f}" + (f"（{note}）" if note else ""),
            "角差": actual_delta,
            "前角": before,
            "后角": float(target),
            "指令号": cid,
        }


def enqueue_goto(axis_id: str, target: float, speed: float | None = None):
    with db() as con:
        ax = one(con, "SELECT * FROM axes WHERE id=?", (axis_id,))
        if not ax:
            return {"结果": "失败", "说明": "轴不存在"}
        e = _estop(con)
        if e and e["engaged"]:
            return {"结果": "拒动", "说明": "急停柱按下"}
        if not _interlocks_ok(con):
            return {"结果": "拒动", "说明": "互锁环未合"}
        p = _policy(con)
        note = ""
        t = target
        if p["soft_limit"] == "reject" and (t < ax["soft_min"] or t > ax["soft_max"]):
            return {"结果": "拒发", "说明": "到位目标越软限"}
        if p["soft_limit"] == "clamp":
            t = min(max(t, ax["soft_min"]), ax["soft_max"])
            if t != target:
                note = f"软限夹到 {t:.1f}"
        spd = speed if speed is not None else ax["vel_limit"]
        if p["speed_cap"] == "cap" and spd > ax["vel_limit"]:
            spd = ax["vel_limit"]
            note = (note + " · " if note else "") + f"限速帽 {spd}"
        if p["speed_cap"] == "reject" and speed is not None and speed > ax["vel_limit"]:
            return {"结果": "拒发", "说明": "速度超轴限"}
        cur = con.execute(
            "INSERT INTO commands(axis_id, kind, target, speed, status, note) VALUES (?,?,?,?, 'done', ?)",
            (axis_id, "goto", t, spd, note),
        )
        con.execute("UPDATE axes SET pos=?, state='idle' WHERE id=?", (t, axis_id))
        log(con, "goto", f"{axis_id} goto {t:.1f}")
        return {"结果": "到位完成", "说明": f"{axis_id} → {t:.1f}", "指令号": cur.lastrowid}


def start_half(axis_id: str, target: float):
    with db() as con:
        ax = one(con, "SELECT * FROM axes WHERE id=?", (axis_id,))
        if not ax:
            return {"结果": "失败", "说明": "轴不存在"}
        e = _estop(con)
        if e and e["engaged"]:
            return {"结果": "拒动", "说明": "急停中"}
        if not _interlocks_ok(con):
            return {"结果": "拒动", "说明": "互锁未合"}
        mid = (ax["pos"] + target) / 2.0
        cur = con.execute(
            "INSERT INTO commands(axis_id, kind, target, speed, status, note) VALUES (?,?,?,?, 'running', '半截在途')",
            (axis_id, "half", target, ax["vel_limit"]),
        )
        cid = cur.lastrowid
        con.execute("UPDATE axes SET pos=?, state='moving' WHERE id=?", (mid, axis_id))
        con.execute(
            "INSERT INTO half_cut(command_id, phase, note) VALUES (?,?,?)",
            (cid, "mid", f"已到中点 {mid:.1f}，待确认收口或回退"),
        )
        log(con, "half", f"{axis_id} 半截令 #{cid} 停在中点")
        return {"结果": "半截挂起", "说明": f"指令 {cid} 在中点 {mid:.1f}", "指令号": cid, "中点": mid}


def finish_half(commit: bool):
    with db() as con:
        h = one(con, "SELECT * FROM half_cut ORDER BY id DESC LIMIT 1")
        if not h or h["phase"] != "mid":
            return {"结果": "无半截", "说明": "没有待收口的半截令"}
        cmd = one(con, "SELECT * FROM commands WHERE id=?", (h["command_id"],))
        if not cmd:
            return {"结果": "失败", "说明": "指令丢失"}
        ax = one(con, "SELECT * FROM axes WHERE id=?", (cmd["axis_id"],))
        if commit:
            con.execute("UPDATE axes SET pos=?, state='idle' WHERE id=?", (cmd["target"], cmd["axis_id"]))
            con.execute("UPDATE commands SET status='done', note='半截收口到位' WHERE id=?", (cmd["id"],))
            con.execute("UPDATE half_cut SET phase='committed' WHERE id=?", (h["id"],))
            log(con, "half", f"半截 #{cmd['id']} 收口到 {cmd['target']}")
            return {"结果": "半截收口", "说明": f"{cmd['axis_id']} 到 {cmd['target']}"}
        # rollback to pre-mid roughly: stay at mid recorded as abort
        con.execute("UPDATE axes SET state='idle' WHERE id=?", (cmd["axis_id"],))
        con.execute("UPDATE commands SET status='aborted', note='半截回退' WHERE id=?", (cmd["id"],))
        con.execute("UPDATE half_cut SET phase='aborted' WHERE id=?", (h["id"],))
        log(con, "half", f"半截 #{cmd['id']} 回退，轴停在 {ax['pos'] if ax else '?'}")
        return {"结果": "半截回退", "说明": f"指令 {cmd['id']} 已中止，轴保持当前角"}


def add_segment(name: str, axis_id: str, waypoints: str):
    with db() as con:
        con.execute(
            "INSERT INTO segments(name, axis_id, waypoints, status) VALUES (?,?,?, 'draft')",
            (name, axis_id, waypoints),
        )
        log(con, "segment", f"轨迹段 {name} 草稿")
        return {"结果": "已登记", "说明": f"轨迹段 {name}"}


def run_segment(sid: int):
    with db() as con:
        seg = one(con, "SELECT * FROM segments WHERE id=?", (sid,))
        if not seg:
            return {"结果": "失败", "说明": "无此轨迹段"}
        e = _estop(con)
        if e and e["engaged"]:
            return {"结果": "拒跑", "说明": "急停中"}
        if not _interlocks_ok(con):
            return {"结果": "拒跑", "说明": "互锁未合"}
        pts = [float(x.strip()) for x in seg["waypoints"].split(",") if x.strip()]
        if not pts:
            return {"结果": "失败", "说明": "路点空"}
        ax = one(con, "SELECT * FROM axes WHERE id=?", (seg["axis_id"],))
        p = _policy(con)
        last = pts[-1]
        if p["soft_limit"] == "reject" and ax and (last < ax["soft_min"] or last > ax["soft_max"]):
            con.execute("UPDATE segments SET status='rejected' WHERE id=?", (sid,))
            return {"结果": "拒跑", "说明": "末点越软限"}
        if p["soft_limit"] == "clamp" and ax:
            last = min(max(last, ax["soft_min"]), ax["soft_max"])
        con.execute("UPDATE axes SET pos=?, state='idle' WHERE id=?", (last, seg["axis_id"]))
        con.execute("UPDATE segments SET status='done' WHERE id=?", (sid,))
        con.execute(
            "INSERT INTO commands(axis_id, kind, target, speed, status, note) VALUES (?,?,?,?, 'done', ?)",
            (seg["axis_id"], "segment", last, ax["vel_limit"] if ax else 0, seg["name"]),
        )
        log(con, "segment", f"轨迹段 {seg['name']} 跑完 → {last}")
        return {"结果": "轨迹完成", "说明": f"{seg['name']} 末点 {last}"}


def list_events():
    with db() as con:
        return rows(con, "SELECT * FROM events ORDER BY id DESC LIMIT 100")


def list_half():
    with db() as con:
        return rows(con, "SELECT * FROM half_cut ORDER BY id DESC LIMIT 20")


def verify():
    with db() as con:
        axes = rows(con, "SELECT * FROM axes")
        open_cmds = rows(con, "SELECT * FROM commands WHERE status IN ('queued','running','held')")
        e = _estop(con)
        gate = _ensure_door_gate(con)
        door = _door_state(con)
        door_open = bool(door and not door["closed"])
        gate_mode = gate["mode"] if gate["mode"] in GATE_LABELS else GATE_MODE_REJECT
        door_verdict = (
            ("拒动" if gate_mode == GATE_MODE_REJECT else "放行") if door_open else "门合正常"
        )
        bad = []
        for ax in axes:
            if e and e["engaged"] and ax["state"] != "estop":
                bad.append(f"{ax['id']} 急停中却非 estop 态")
            if (not e or not e["engaged"]) and ax["state"] == "estop":
                bad.append(f"{ax['id']} 急停已松仍为 estop")
        for c in open_cmds:
            if e and e["engaged"] and c["status"] == "running":
                bad.append(f"指令 {c['id']} 急停下仍 running")
        # 门开这一拍的账必须闭合：不得有门开期间遗留的在途/排队/冻结令，
        # 也不得有「拒动档却落 done 的开门点动」这类闸账矛盾。
        dangling_door = rows(
            con,
            "SELECT id, axis_id, status, note FROM commands "
            "WHERE status IN ('queued','running','held') AND (note LIKE '%IL-DOOR%' OR note LIKE '%door-open-jog%' OR note LIKE '%开门闸%')",
        )
        for c in dangling_door:
            bad.append(f"门开闸口留下悬挂令 #{c['id']}（{c['status']}）")
        if door_open and gate_mode == GATE_MODE_REJECT:
            contradictory = rows(
                con,
                "SELECT id FROM commands WHERE status='done' AND kind='jog' "
                "AND (note LIKE '%开门闸档「开锁拒动」%' OR note LIKE '%door-open-jog%拒%')",
            )
            # 拒动档的拒动笔一律是 rejected；若出现带拒动闸注记的 done 笔，就是拒动却加角的账错。
            for c in contradictory:
                bad.append(f"拒动档下指令 #{c['id']} 却为 done，闸账矛盾")
        ok = len(bad) == 0
        return {
            "结果": "合缝" if ok else "撕裂",
            "说明": "指令册与轴态一致" if ok else "；".join(bad),
            "对齐": ok,
            "轴数": len(axes),
            "未完指令": len(open_cmds),
            "急停": bool(e and e["engaged"]),
            "动前闸档": gate_mode,
            "动前闸文案": GATE_LABELS[gate_mode],
            "门态": f"{GATE_DOOR_ID} " + ("断开" if door_open else "闭合"),
            "门开本拍判定": door_verdict,
            "门开悬挂令": len(dangling_door),
        }
