from __future__ import annotations

import math

from fastapi import APIRouter, Body
from app.services import motion as m

router = APIRouter()


def _as_finite_number(v, name: str):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None, f"{name} 必须是数字"
    if not math.isfinite(x):
        return None, f"{name} 必须是有限数字"
    return x, None


@router.get("/轴册")
def axes():
    return m.list_axes()


@router.get("/指令槽")
def commands():
    return m.list_commands()


@router.get("/轨迹段")
def segments():
    return m.list_segments()


@router.get("/限幅钉")
def policy_get():
    return m.get_policy()


@router.post("/限幅钉")
def policy_set(body: dict = Body(...)):
    return m.set_policy(
        str(body.get("soft_limit", "clamp")),
        str(body.get("speed_cap", "cap")),
        bool(body.get("estop_clears_queue", True)),
        bool(body.get("require_interlock", True)),
    )


@router.get("/互锁环")
def interlocks():
    return m.list_interlocks()


@router.get("/互锁环/动前闸")
def door_gate_get():
    return m.get_door_gate()


@router.post("/互锁环/动前闸")
def door_gate_set(body: dict = Body(...)):
    # 兼容多种入参写法：{"档":"reject"} / {"mode":"allow"} / {"档位":"开锁拒动"} / {"mode":true}
    raw = body.get("档", body.get("mode", body.get("gate", body.get("档位", "reject"))))
    if isinstance(raw, bool):
        mode = "allow" if raw else "reject"
    else:
        mode = str(raw).strip()
        if mode in ("开锁拒动", "拒动", "reject", "deny", "false", "0"):
            mode = "reject"
        elif mode in ("开锁仍可动", "仍可动", "可动", "allow", "permit", "true", "1"):
            mode = "allow"
    return m.set_door_gate(mode, by=str(body.get("操作者", body.get("by", "控制台"))))


@router.post("/互锁环/{iid}")
def interlock_set(iid: str, body: dict = Body(...)):
    return m.set_interlock(iid, bool(body.get("closed", True)))


@router.get("/急停柱")
def estop_get():
    return m.get_estop()


@router.post("/急停柱/按下")
def estop_on(body: dict = Body(default={})):
    return m.engage_estop(str(body.get("reason", "手动急停")))


@router.post("/恢复钥")
def estop_off():
    return m.clear_estop()


@router.post("/点动手")
def jog(body: dict = Body(...)):
    axis_id = body.get("axis_id")
    if axis_id is None or str(axis_id).strip() == "":
        return {"结果": "拒动", "说明": "点动参数非法：缺少 axis_id（轴编号）"}
    delta, err = _as_finite_number(body.get("delta", 5), "点动增量 delta")
    if err:
        return {"结果": "拒动", "说明": f"点动参数非法：{err}"}
    speed = body.get("speed")
    if speed is not None:
        speed, err = _as_finite_number(speed, "速度 speed")
        if err:
            return {"结果": "拒动", "说明": f"点动参数非法：{err}"}
        if speed < 0:
            return {"结果": "拒动", "说明": "点动参数非法：速度不能为负"}
    tag = body.get("tag", body.get("场景", body.get("名目", body.get("name"))))
    return m.enqueue_jog(
        str(axis_id),
        delta,
        speed,
        str(tag) if tag else None,
    )


@router.post("/到位令")
def goto(body: dict = Body(...)):
    return m.enqueue_goto(str(body["axis_id"]), float(body["target"]), body.get("speed"))


@router.post("/半截令/起")
def half_start(body: dict = Body(...)):
    return m.start_half(str(body["axis_id"]), float(body["target"]))


@router.post("/半截令/收")
def half_finish(body: dict = Body(...)):
    return m.finish_half(bool(body.get("commit", True)))


@router.get("/半截令")
def half_list():
    return m.list_half()


@router.post("/轨迹段")
def seg_add(body: dict = Body(...)):
    return m.add_segment(str(body["name"]), str(body["axis_id"]), str(body["waypoints"]))


@router.post("/轨迹段/{sid}/跑")
def seg_run(sid: int):
    return m.run_segment(sid)


@router.get("/事记卷")
def events():
    return m.list_events()


@router.get("/安切合缝")
def verify():
    return m.verify()
