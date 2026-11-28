"""跨链证明核验。"""
from __future__ import annotations

import hashlib
import uuid

from app.db import 连接
from app.services import 锁定 as 锁定服
from app.services import 校验 as 校
from app.services.时间 import 此刻


def 列表(锁定编号: str | None = None) -> list[dict]:
    conn = 连接()
    try:
        if 锁定编号:
            rows = conn.execute(
                "SELECT *, length(见证摘要) AS 见证长度 FROM 证明单 WHERE 锁定编号=?"
                " ORDER BY 核验于 DESC",
                (锁定编号,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT *, length(见证摘要) AS 见证长度 FROM 证明单 ORDER BY 核验于 DESC"
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def 影列表(锁定编号: str | None = None) -> list[dict]:
    conn = 连接()
    try:
        if 锁定编号:
            rows = conn.execute(
                "SELECT * FROM 短见证影 WHERE 锁定编号=? ORDER BY 核验于 DESC", (锁定编号,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM 短见证影 ORDER BY 核验于 DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def 达标通过(锁定编号: str) -> list[dict]:
    """下游唯一读边：正式账里状态=通过且达标=1 的证明。影档永不进入。"""
    conn = 连接()
    try:
        rows = conn.execute(
            "SELECT * FROM 证明单 WHERE 锁定编号=? AND 状态='通过' AND 达标=1"
            " ORDER BY 核验于 DESC",
            (锁定编号,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def 取(编号: str) -> dict:
    conn = 连接()
    try:
        row = conn.execute("SELECT * FROM 证明单 WHERE 编号=?", (编号,)).fetchone()
        if not row:
            raise ValueError(f"证明单不存在：{编号}")
        return dict(row)
    finally:
        conn.close()


def _指纹(锁定编号: str, 摘要: str) -> str:
    return hashlib.sha256(f"{锁定编号}\x1f{摘要}".encode("utf-8")).hexdigest()


def _落影(conn, 锁定编号: str, 根: str, 判定: dict, 核验人: str) -> None:
    """短见证只读归档，按指纹冻结；同指纹重复提交不再新增。"""
    指纹 = _指纹(锁定编号, 判定["见证摘要"])
    conn.execute(
        "INSERT OR IGNORE INTO 短见证影(编号, 锁定编号, 见证指纹, 见证长度, 最短,"
        " 默克尔根, 核验人, 状态, 达标, 核验于) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            "WS-" + uuid.uuid4().hex[:8].upper(),
            锁定编号,
            指纹,
            判定["见证长度"],
            判定["最短"],
            根,
            核验人 or "值班",
            "不足",
            0,
            此刻(),
        ),
    )


def 核验(payload: dict, 核验人: str) -> dict:
    锁定编号 = str(payload.get("锁定编号", "")).strip()
    lock = 锁定服.取(锁定编号)
    校.断言锁定可证(lock["状态"])
    根 = 校.检查哈希(str(payload.get("默克尔根", "")), "默克尔根")
    判定 = 校.判见证(str(payload.get("见证摘要", "")))
    通过 = bool(payload.get("通过", True))
    备注 = str(payload.get("备注", "")).strip()
    人 = 核验人 or "值班"

    # 见证长度硬闸：短见证当场拒，两条轨都落，但绝不落绿。
    if not 判定["达标"]:
        conn = 连接()
        try:
            _落影(conn, 锁定编号, 根, 判定, 人)
            conn.execute(
                "INSERT INTO 证明单(编号, 锁定编号, 默克尔根, 见证摘要, 核验人, 状态,"
                " 核验于, 备注, 达标) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    "PF-" + uuid.uuid4().hex[:8].upper(),
                    锁定编号,
                    根,
                    判定["见证摘要"],
                    人,
                    "不足",
                    此刻(),
                    f"{备注}｜{判定['说明']}".strip("｜"),
                    0,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        raise ValueError(判定["说明"])

    编号 = "PF-" + uuid.uuid4().hex[:8].upper()
    状态 = "通过" if 通过 else "驳回"
    锁定新状态 = "已证" if 通过 else "驳回"
    conn = 连接()
    try:
        exist = conn.execute(
            "SELECT 编号 FROM 证明单 WHERE 锁定编号=? AND 状态='通过' AND 达标=1",
            (锁定编号,),
        ).fetchone()
        if exist and 通过:
            raise ValueError("该锁定已有通过证明，勿重复核验")
        conn.execute(
            "INSERT INTO 证明单(编号, 锁定编号, 默克尔根, 见证摘要, 核验人, 状态,"
            " 核验于, 备注, 达标) VALUES (?,?,?,?,?,?,?,?,?)",
            (编号, 锁定编号, 根, 判定["见证摘要"], 人, 状态, 此刻(), 备注, 1 if 通过 else 0),
        )
        conn.execute("UPDATE 锁定收据 SET 状态=? WHERE 编号=?", (锁定新状态, 锁定编号))
        conn.commit()
    finally:
        conn.close()
    return 取(编号)
