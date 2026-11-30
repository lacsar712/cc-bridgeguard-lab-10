"""对账赎类复现链 · 夹具丙（先红）：对账赎类互斥双抢不得无锁双成。

并发争用占位键「对账赎类互斥」。互斥落败方禁正式占桥锁，只写争用占位；
双请求并发跑批时只许一方进入正式写入，另一方被争用占位拒绝。
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

dbmod.DB_PATH = ROOT / "data" / "test_feat_reconcile_shadow_race.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402

RACE_KEY = "对账赎类互斥"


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


def test_race_feat_reconcile_shadow(client):
    h = auth(client)
    barrier = threading.Barrier(2)
    results = {}
    errors = []

    def worker(slot: str):
        try:
            barrier.wait(timeout=5)
            r = client.post(
                "/api/xchain/reconcile/runs",
                headers=h,
                json={
                    "run_code": f"RC-RACE-{slot}-{_stamp()}",
                    "bridge_id": 1,
                    "mode": "auto",
                    "note": f"race {slot}",
                },
            )
            results[slot] = r
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(s,)) for s in ("甲", "乙")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)
    assert not errors, errors

    codes = sorted(r.status_code for r in results.values())
    assert codes == [200, 409], f"双抢不得无锁双成：{ {k: v.status_code for k, v in results.items()} }"

    winner = [r for r in results.values() if r.status_code == 200][0]
    loser = [r for r in results.values() if r.status_code == 409][0]
    assert winner.json()["run_code"].startswith("RC-RACE-")
    detail = loser.json()["detail"]
    assert detail["resource_key"] == RACE_KEY
    assert detail["contended"] is True
    assert detail.get("bridge_lock_acquired") is False, "互斥落败禁正式占桥锁"

    events = client.get("/api/locks", headers=h).json()
    race_events = [e for e in events if e["resource_key"] == RACE_KEY]
    assert race_events, "争用占位须落锁事件"
    # 落败方只写争用占位（contended），不得写正式 acquire 占桥锁
    losers = [e for e in race_events if e["action"] == "contended"]
    assert losers, "互斥落败只写争用占位"


def test_single_run_acquires_reconcile_slot(client):
    h = auth(client)
    r = client.post(
        "/api/xchain/reconcile/runs",
        headers=h,
        json={"run_code": f"RC-ONE-{_stamp()}", "bridge_id": 1, "mode": "auto"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["slot"] == RACE_KEY
