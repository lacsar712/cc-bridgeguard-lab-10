"""对账赎类复现链 · 夹具乙（先红）：跑批不得把影子赎映成已入账齐套假绿。

影子赎只落分类草案簿；归类确认后原子替换对账累计升正。跑批页禁止
叠绿已入账；对账累计与赎类分栏必须分草案簿，禁把原子替换做成跑批动画。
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

dbmod.DB_PATH = ROOT / "data" / "test_feat_reconcile_shadow_mirage.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def auth(client, user="admin", password="bridge123"):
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
            "book_code": f"RDM-MIR-{tag}-{_stamp()}",
            "intent_id": intent_id,
            "challenge_lock_id": challenge_lock_id,
            "mint_voucher_id": mint_voucher_id,
            "redeem_amount": "900000000000000000",
            "note": "影子草案",
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def ledger(client, h, bridge_id=1):
    r = client.get(f"/api/xchain/reconcile/ledger?bridge_id={bridge_id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_ledger_split_columns(client):
    h = auth(client)
    shadow_book(client, h, "B0")
    body = ledger(client, h, 1)
    for key in (
        "posted_rows",
        "shadow_rows",
        "posted_redeem_rows",
        "shadow_redeem_rows",
        "official_posted_rows",
        "cumulative",
        "pending_class_drafts",
    ):
        assert key in body, f"累计与赎类分栏必须分簿输出：缺 {key}"
    assert body["posted_redeem_rows"] == len(body["posted_rows"])
    assert body["shadow_redeem_rows"] == len(body["shadow_rows"])
    posted_ids = {r["id"] for r in body["posted_rows"]}
    shadow_ids = {r["id"] for r in body["shadow_rows"]}
    assert not (posted_ids & shadow_ids), "同一行不得同时进已入账列与影子列"
    for row in body["posted_rows"]:
        assert row["status"] == "posted"
        assert row["voucher_kind"] == "official"


def test_run_status_needs_classification_not_green(client):
    h = auth(client)
    shadow_book(client, h, "B1", intent_id=3, challenge_lock_id=2, mint_voucher_id=2)
    r = client.post(
        "/api/xchain/reconcile/runs",
        headers=h,
        json={"run_code": f"RC-MIR-{_stamp()}", "bridge_id": 2, "mode": "auto"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["shadow_redeem_rows"] >= 1
    assert body["status"] == "needs_classification"
    assert body["posted_rows_mismatch"] is False
    assert body["green"] is False, "跑批页禁止叠绿已入账"


def test_classify_draft_atomically_swaps_cumulative(client):
    h = auth(client)
    tag = _stamp()
    book = shadow_book(client, h, "B2", intent_id=3, challenge_lock_id=2, mint_voucher_id=2)
    drafts = client.get("/api/xchain/reconcile/class-drafts?bridge_id=2", headers=h).json()
    draft = [d for d in drafts if d["book_id"] == book["id"]][0]
    before = ledger(client, h, 2)
    r = client.post(
        f"/api/xchain/reconcile/class-drafts/{draft['id']}/classify",
        headers=h,
        json={"classify_as": "redeem_posted", "note": f"归类确认 {tag}"},
    )
    assert r.status_code == 200, r.text
    after = ledger(client, h, 2)
    assert after["posted_redeem_rows"] == before["posted_redeem_rows"] + 1
    assert after["cumulative"] > before["cumulative"]
    assert after["pending_class_drafts"] == before["pending_class_drafts"] - 1
    rows = client.get("/api/xchain/redeem-books", headers=h).json()
    assert [x for x in rows if x["id"] == book["id"]][0]["status"] == "posted"


def test_classify_rejects_bad_class(client):
    h = auth(client)
    tag = _stamp()
    shadow_book(client, h, "B3", intent_id=3, challenge_lock_id=2, mint_voucher_id=2)
    drafts = client.get("/api/xchain/reconcile/class-drafts?bridge_id=2", headers=h).json()
    pending = [d for d in drafts if d["status"] == "pending"]
    assert pending, "须有分类草案"
    d = pending[0]
    before = ledger(client, h, 2)
    r = client.post(
        f"/api/xchain/reconcile/class-drafts/{d['id']}/classify",
        headers=h,
        json={"classify_as": "official_posted", "note": "错类"},
    )
    assert r.status_code == 409, r.text
    after = ledger(client, h, 2)
    assert after["cumulative"] == before["cumulative"], "错类败方禁累计"
