"""对账赎类复现链 · 夹具甲（先红）：影子赎回不得计入已入账列。

甲路径：对账若把影子赎计入已入账 → 整笔拒写，对账正式累计零增。
乙路径：影子赎只落分类草案簿；归类确认后才允许原子替换对账累计升正。
对账只许甲拒写或乙替换，禁止错类升栏。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

dbmod.DB_PATH = ROOT / "data" / "test_feat_reconcile_shadow_write.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def auth(client, user="operator", password="mint123"):
    r = client.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _stamp() -> int:
    return int(time.time() * 1000) % 10_000_000


def shadow_book(client, h, tag, intent_id=1, challenge_lock_id=1, mint_voucher_id=1):
    r = client.post(
        "/api/xchain/redeem-books/shadow",
        headers=h,
        json={
            "book_code": f"RDM-SHADOW-{tag}-{_stamp()}",
            "intent_id": intent_id,
            "challenge_lock_id": challenge_lock_id,
            "mint_voucher_id": mint_voucher_id,
            "redeem_amount": "777000000000000000",
            "note": "影子赎草案",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "draft"
    return body


def ledger(client, h, bridge_id=1):
    r = client.get(f"/api/xchain/reconcile/ledger?bridge_id={bridge_id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_shadow_redeem_not_counted_into_posted(client):
    h = auth(client)
    before = client.get("/api/dashboard", headers=h).json()["posted_redeems"]
    shadow_book(client, h, "A0")
    after = client.get("/api/dashboard", headers=h).json()["posted_redeems"]
    assert after == before, f"影子赎回计入已入账：{before} -> {after}"


def test_posted_mode_rejects_entire_write(client):
    """甲：影子赎存在时按已入账口径跑批，整笔拒写，正式累计零增。"""
    h = auth(client)
    shadow_book(client, h, "A1")
    before = ledger(client, h, 1)
    r = client.post(
        "/api/xchain/reconcile/runs",
        headers=auth(client, "admin", "bridge123"),
        json={
            "run_code": f"RC-REJECT-{_stamp()}",
            "bridge_id": 1,
            "mode": "posted",
            "note": "甲拒写",
        },
    )
    assert r.status_code == 409, r.text
    after = ledger(client, h, 1)
    assert after["posted_redeem_rows"] == before["posted_redeem_rows"]
    assert after["cumulative"] == before["cumulative"], "甲拒写不得推进正式累计"
    detail = r.json()["detail"]
    assert detail["split"]["shadow_redeem_rows"] >= 1, "拒写须留赎类分列对照"
    assert detail["split"]["posted_redeem_rows"] == before["posted_redeem_rows"]
    audits = client.get("/api/audit?action=reconcile.reject", headers=h).json()
    assert audits, "对账拒写须留赎类分列对照审计"


def test_auto_run_keeps_shadow_out_of_posted(client):
    """乙：影子只落分类草案簿，跑批不得叠绿，正式已入账零增。"""
    h = auth(client)
    shadow_book(client, h, "A2")
    before = ledger(client, h, 1)
    r = client.post(
        "/api/xchain/reconcile/runs",
        headers=auth(client, "admin", "bridge123"),
        json={
            "run_code": f"RC-AUTO-{_stamp()}",
            "bridge_id": 1,
            "mode": "auto",
            "note": "乙替换",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["shadow_redeem_rows"] >= 1
    assert body["posted_redeem_rows"] == before["posted_redeem_rows"]
    assert body["official_posted_rows"] == body["posted_redeem_rows"]
    assert body["posted_rows_mismatch"] is False
    assert body["status"] == "needs_classification", "影子未归类前跑批不得叠绿 done"
    after = ledger(client, h, 1)
    assert after["posted_redeem_rows"] == before["posted_redeem_rows"]
    assert after["pending_class_drafts"] >= 1


def test_shift_book_records_reconcile_rule(client):
    h = auth(client)
    rows = client.get("/api/audit/shift-book", headers=h).json()
    text = " ".join(f"{r.get('action','')} {r.get('detail','')}" for r in rows)
    assert "对账不得把影子赎回计入已入账" in text, "须写进铸赎当班册"


def test_lock_amount_readonly(client):
    h = auth(client)
    before = client.get("/api/xchain/lock-intents/1/guard-summary", headers=h).json()
    assert before["locked_amount_readonly"] is True
    r = client.put(
        "/api/xchain/lock-intents/1/amount",
        headers=h,
        json={"amount_wei": "1"},
    )
    assert r.status_code == 405, r.text
    after = client.get("/api/xchain/lock-intents/1/guard-summary", headers=h).json()
    assert after["locked_amount_wei"] == before["locked_amount_wei"], "锁额只读不得被篡改"
