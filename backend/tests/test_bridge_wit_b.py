"""失败测乙：校验把短见证影误标达标绿（校验服务 + 影档只读）。

同一份事故夹具，但走两条读边分开验：
  1) 校验服务自己判长度 -> 短见证只能进影档，达标=0，状态写「不足」；
  2) 影档是只读归档：UPDATE / DELETE 必须被拒，指纹不可回刷；
  3) 轮询各页/接口，正式账（达标证明集合）里不得出现这条短见证。
"""
import json
from pathlib import Path

import pytest

from app.db import 连接
from app.services import 校验 as 校
from app.services import 证明 as 证明服

FIX = Path(__file__).resolve().parents[2] / "fixtures"
事故 = json.loads((FIX / "核验事故_短见证核验.json").read_text(encoding="utf-8"))


async def _登录(client):
    r = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert r.status == 200, await r.text()


@pytest.mark.asyncio
async def test_短见证影不得误标达标绿(app_client):
    client = await app_client()
    try:
        await _登录(client)
        事 = 事故["核验事故"]

        # 校验服务：短见证判「不足」，且给出所见长度，不抛绿
        判定 = 校.判见证(事["见证摘要"])
        assert 判定["达标"] is False
        assert 判定["见证长度"] == len(事["见证摘要"])
        assert 判定["状态"] == "不足"
        assert 判定["最短"] >= 32

        # 硬闸：即便桥规被改小，判见证仍按硬闸
        conn = 连接()
        try:
            conn.execute("UPDATE 桥规 SET 值='1' WHERE 键='最低证明长度'")
            conn.commit()
        finally:
            conn.close()
        assert 校.判见证("x")["达标"] is False
        assert 校.判见证("x")["最短"] >= 32

        it = 事故["锁定列表"][0]
        lock = await (await client.post("/api/locks/manual", json={
            "走廊编号": 事故["走廊编号"],
            "源交易哈希": it["源交易哈希"],
            "金额": it["金额"],
            "锁定高度": it["锁定高度"],
        })).json()

        r = await client.post("/api/proofs/verify", json={
            "锁定编号": lock["编号"],
            "默克尔根": 事["默克尔根"],
            "见证摘要": 事["见证摘要"],
            "通过": True,
        })
        assert r.status == 400, await r.text()

        shadows = (await (await client.get("/api/proofs/shadows")).json())["列表"]
        mine = [s for s in shadows if s["锁定编号"] == lock["编号"]]
        assert len(mine) == 1
        影 = mine[0]
        assert 影["达标"] == 0 and 影["状态"] == "不足"

        # 影档只读：改不改不动，删删不掉
        conn = 连接()
        try:
            with pytest.raises(Exception):
                conn.execute("UPDATE 短见证影 SET 达标=1 WHERE 编号=?", (影["编号"],))
            with pytest.raises(Exception):
                conn.execute("DELETE FROM 短见证影 WHERE 编号=?", (影["编号"],))
            conn.commit()
        finally:
            conn.close()

        # 正式账不掺影：达标证明集合为空，总览的「证明通过」也不涨
        assert 证明服.达标通过(lock["编号"]) == []
        ov = (await (await client.get("/api/overview")).json())["概览"]
        assert ov["证明通过"] == 3
        assert ov["短见证影"] == 1
    finally:
        await client.close()
