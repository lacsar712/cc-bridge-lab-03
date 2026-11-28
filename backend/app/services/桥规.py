"""桥索台规则读写。"""
from __future__ import annotations

from app.db import 连接

# 见证长度硬闸：桥规只能抬高、不能压低。脏配置/旧库一律按此下限当场拒。
见证硬闸 = 32


def 列表() -> list[dict]:
    conn = 连接()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM 桥规 ORDER BY 键").fetchall()]
    finally:
        conn.close()


def 读映射() -> dict[str, str]:
    return {r["键"]: r["值"] for r in 列表()}


def 改(键: str, 值: str) -> dict:
    键 = 键.strip()
    值 = 值.strip()
    if not 键:
        raise ValueError("规则键不能空")
    conn = 连接()
    try:
        row = conn.execute("SELECT * FROM 桥规 WHERE 键=?", (键,)).fetchone()
        if not row:
            raise ValueError(f"没有这条桥规：{键}")
        conn.execute("UPDATE 桥规 SET 值=? WHERE 键=?", (值, 键))
        conn.commit()
        out = conn.execute("SELECT * FROM 桥规 WHERE 键=?", (键,)).fetchone()
        return dict(out)
    finally:
        conn.close()


def 是否开启(键: str, 默认: bool = True) -> bool:
    m = 读映射()
    v = m.get(键)
    if v is None:
        return 默认
    return v in ("开", "是", "1", "true", "True")


def 浮值(键: str, 默认: float) -> float:
    m = 读映射()
    try:
        return float(m.get(键, 默认))
    except (TypeError, ValueError):
        return 默认


def 整值(键: str, 默认: int) -> int:
    m = 读映射()
    try:
        return int(m.get(键, 默认))
    except (TypeError, ValueError):
        return 默认


def 见证最短() -> int:
    """当前生效的见证最短长度：配置值与硬闸取大。"""
    return max(见证硬闸, 整值("最低证明长度", 见证硬闸))


def 设最低证明长度(value: str | int) -> dict:
    """写「最低证明长度」，不得低于硬闸。"""
    try:
        数 = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("最低证明长度必须是整数") from exc
    if 数 < 见证硬闸:
        raise ValueError(f"最低证明长度不得低于硬闸 {见证硬闸} 字符")
    return 改("最低证明长度", str(数))
