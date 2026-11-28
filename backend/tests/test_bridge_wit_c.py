"""争用失败测丙：短见证双核验各留通过单。

两路并发核验同一锁定（都是短见证），必须都当场拒：
不得各留一张通过单、不得把锁定推成已证、不得让铸入吃进假证明。
另外核对跨表双写：正式证明单与短见证影一增一增，不互相覆盖；影档按指纹冻结，重复核验不新增。
"""
import asyncio
import json
from pathlib import Path

import pytest

from app.db import 连接

FIX = Path(__file__).resolve().parents[2] / "fixtures"
事故 = json.loads((FIX / "核验事故_短见证核验.json").read_text(encoding="utf-8"))


async def _登录(client):
    r = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert r.status == 200, await r.text()


@pytest.mark.asyncio
async def test_短见证双核验不得各留通过单(app_client):
    client = await app_client()
    try:
        await _登录(client)
        it = 事故["锁定列表"][0]
        lock = await (await client.post("/api/locks/manual", json={
            "走廊编号": 事故["走廊编号"],
            "源交易哈希": it["源交易哈希"],
            "金额": it["金额"],
            "锁定高度": it["锁定高度"],
        })).json()
        事 = 事故["核验事故"]
        payload = {
            "锁定编号": lock["编号"],
            "默克尔根": 事["默克尔根"],
            "见证摘要": 事["见证摘要"],
            "通过": True,
        }

        async def 一路():
            r = await client.post("/api/proofs/verify", json=payload)
            return r.status, await r.text()

        结果 = await asyncio.gather(一路(), 一路())
        assert [s for s, _ in 结果] == [400, 400], 结果
        assert all("见证不足" in t for _, t in 结果)

        # 正式账两轨都干净：0 条通过、0 条达标
        proofs = (await (await client.get(
            "/api/proofs?锁定编号=" + lock["编号"])).json())["列表"]
        assert [p for p in proofs if p["状态"] == "通过"] == []
        assert [p for p in proofs if p.get("达标") == 1] == []
        # 双核验的审计轨都留痕（各 1 条，状态不足），不因并发丢
        assert len([p for p in proofs if p["状态"] == "不足"]) == 2

        # 影档按指纹冻结：并发写同一短见证也只留 1 条
        shadows = (await (await client.get("/api/proofs/shadows")).json())["列表"]
        mine = [s for s in shadows if s["锁定编号"] == lock["编号"]]
        assert len(mine) == 1
        assert mine[0]["达标"] == 0

        locks = (await (await client.get("/api/locks")).json())["列表"]
        assert {x["编号"]: x["状态"] for x in locks}[lock["编号"]] == "待证"

        r = await client.post("/api/mints", json={
            "锁定编号": lock["编号"],
            "目标交易哈希": 事故["铸入事故"]["目标交易哈希"],
        })
        assert r.status == 400, await r.text()

        # 跨表双写对账：正式审计轨条数 == 影档条数（各轨独立、不被覆盖）
        conn = 连接()
        try:
            审计 = conn.execute(
                "SELECT COUNT(*) FROM 证明单 WHERE 锁定编号=? AND 状态='不足'",
                (lock["编号"],),
            ).fetchone()[0]
            影 = conn.execute(
                "SELECT COUNT(*) FROM 短见证影 WHERE 锁定编号=?",
                (lock["编号"],),
            ).fetchone()[0]
        finally:
            conn.close()
        assert 审计 == 2 and 影 == 1
    finally:
        await client.close()
