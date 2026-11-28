"""失败测甲：过短见证仍核验通过（证明核验服务的硬闸）。

夹具事故：fixtures/核验事故_短见证核验.json
把桥规「最低证明长度」直接压到 0（模拟脏数据/旧配置），再用 3 字符见证核验，
证明服务必须按硬闸当场拒，页面口径写「见证不足」，锁定不得转已证，铸入不得吃进假证明。
"""
import json
from pathlib import Path

import pytest

from app.db import 连接

FIX = Path(__file__).resolve().parents[2] / "fixtures"
事故 = json.loads((FIX / "核验事故_短见证核验.json").read_text(encoding="utf-8"))


async def _登录(client):
    r = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert r.status == 200, await r.text()


def _压桥规到零():
    conn = 连接()
    try:
        conn.execute("UPDATE 桥规 SET 值='0' WHERE 键='最低证明长度'")
        conn.commit()
    finally:
        conn.close()


async def _装载事故锁定(client):
    it = 事故["锁定列表"][0]
    r = await client.post("/api/locks/manual", json={
        "走廊编号": 事故["走廊编号"],
        "源交易哈希": it["源交易哈希"],
        "金额": it["金额"],
        "资产符号": it["资产符号"],
        "锁定高度": it["锁定高度"],
    })
    assert r.status == 200, await r.text()
    return await r.json()


@pytest.mark.asyncio
async def test_过短见证按硬闸当场拒(app_client):
    client = await app_client()
    try:
        await _登录(client)
        _压桥规到零()
        lock = await _装载事故锁定(client)
        事 = 事故["核验事故"]

        r = await client.post("/api/proofs/verify", json={
            "锁定编号": lock["编号"],
            "默克尔根": 事["默克尔根"],
            "见证摘要": 事["见证摘要"],
            "通过": True,
        })
        assert r.status == 400, await r.text()
        assert "见证不足" in (await r.json())["错误"]

        # 锁定仍在待证，未被假证明推成已证
        locks = (await (await client.get("/api/locks")).json())["列表"]
        assert {x["编号"]: x["状态"] for x in locks}[lock["编号"]] == "待证"

        # 正式证明单不得出现通过（含任何达标=1 的绿单）
        proofs = (await (await client.get(
            "/api/proofs?锁定编号=" + lock["编号"])).json())["列表"]
        assert [p for p in proofs if p["状态"] == "通过"] == []
        assert [p for p in proofs if p.get("达标") == 1] == []

        # 短见证必须落影档，且明确不达标
        shadows = (await (await client.get("/api/proofs/shadows")).json())["列表"]
        mine = [s for s in shadows if s["锁定编号"] == lock["编号"]]
        assert mine and all(s["达标"] == 0 for s in mine)
        assert all(s["见证长度"] == len(事["见证摘要"]) for s in mine)

        # 铸入只准走达标证明集合，影档不得放行
        r = await client.post("/api/mints", json={
            "锁定编号": lock["编号"],
            "目标交易哈希": 事故["铸入事故"]["目标交易哈希"],
        })
        assert r.status == 400, await r.text()

        # 桥规页也不许把门槛压到硬闸以下
        r = await client.post("/api/rules", json={"键": "最低证明长度", "值": "0"})
        assert r.status == 400
        assert "硬闸" in (await r.json())["错误"]
    finally:
        await client.close()
