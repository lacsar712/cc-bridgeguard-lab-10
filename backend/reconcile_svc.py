"""桥两侧余额对账跑批 — 对账赎类分栏。

铁律：对账不得把影子赎回计入已入账列。
- 甲路径：影子赎存在时按已入账口径跑批 → 整笔拒写，正式累计零增。
- 乙路径：影子赎只落分类草案簿；归类确认后原子替换对账累计升正。
对账累计与赎类分栏分草案簿，禁把原子替换做成跑批动画。
"""
from __future__ import annotations

import sqlite3
import threading
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from auth import current_user, require_roles
from db import audit, connect, record_change, row_to_dict, rows_to_list
from locks import record_contended, release, try_acquire

router = APIRouter(prefix="/api/xchain/reconcile", tags=["reconcile"])

SLOT_KEY = "对账赎类互斥"
CLASSIFY_REDEEM_POSTED = "redeem_posted"

# 进程内非阻塞闸：同进程并发双请求只放行一方；跨进程再以 lock_events 复核。
_slot_gate = threading.Lock()


class ReconcileBody(BaseModel):
    run_code: str = Field(min_length=2, max_length=32)
    bridge_id: int
    mode: str = "auto"
    note: str = ""

    @field_validator("mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        if v not in ("auto", "posted"):
            raise ValueError("mode 仅支持 auto / posted")
        return v


class ClassifyBody(BaseModel):
    classify_as: str
    note: str = ""


_POSTED_SQL = """
SELECT rb.id, rb.book_code, rb.intent_id, rb.challenge_lock_id, rb.mint_voucher_id,
       rb.status, rb.redeem_amount, rb.posted_at, rb.posted_by,
       mv.voucher_kind, mv.status AS voucher_status
FROM redeem_books rb
JOIN lock_intents li ON li.id = rb.intent_id
JOIN mint_vouchers mv ON mv.id = rb.mint_voucher_id
WHERE li.bridge_id = ?
ORDER BY rb.id
"""


def _split(conn: sqlite3.Connection, bridge_id: int) -> dict:
    """按赎类分栏：已入账列只收 posted + 正式凭证；影子单列，联剔跨表。"""
    rows = rows_to_list(conn.execute(_POSTED_SQL, (bridge_id,)).fetchall())
    posted_status = [r for r in rows if r["status"] == "posted"]
    posted_rows = [
        r for r in posted_status if r["voucher_kind"] == "official" and r["voucher_status"] == "active"
    ]
    shadow_rows = [r for r in rows if r["status"] == "draft"]
    mismatch = any(
        r["voucher_kind"] != "official" or r["voucher_status"] != "active" for r in posted_status
    )
    cumulative = 0
    for r in posted_rows:
        try:
            cumulative += int(r["redeem_amount"] or 0)
        except (TypeError, ValueError):
            continue
    pending = conn.execute(
        "SELECT COUNT(*) c FROM reconcile_class_drafts WHERE bridge_id=? AND status='pending'",
        (bridge_id,),
    ).fetchone()["c"]
    return {
        "bridge_id": bridge_id,
        "posted_rows": posted_rows,
        "shadow_rows": shadow_rows,
        "posted_redeem_rows": len(posted_rows),
        "shadow_redeem_rows": len(shadow_rows),
        "official_posted_rows": len(posted_rows),
        "posted_rows_mismatch": mismatch,
        "cumulative": cumulative,
        "pending_class_drafts": pending,
        "green": (len(shadow_rows) == 0 and not mismatch),
    }


def _sync_class_drafts(conn: sqlite3.Connection, bridge_id: int) -> None:
    """影子行落分类草案簿（联剔跨表，幂等）。"""
    conn.execute(
        """
        INSERT OR IGNORE INTO reconcile_class_drafts(book_id, bridge_id, intent_id, status, created_at)
        SELECT rb.id, li.bridge_id, rb.intent_id, 'pending', ?
        FROM redeem_books rb
        JOIN lock_intents li ON li.id = rb.intent_id
        WHERE li.bridge_id = ? AND rb.status = 'draft'
        """,
        (time.time(), bridge_id),
    )


@router.get("/runs")
def list_runs(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(conn.execute("SELECT * FROM reconcile_runs ORDER BY id DESC").fetchall())


@router.get("/ledger")
def ledger(bridge_id: int, user=Depends(current_user)):
    """对账累计与赎类分栏分簿输出；后续看板只读此口径。"""
    with connect() as conn:
        if not conn.execute("SELECT id FROM bridges WHERE id=?", (bridge_id,)).fetchone():
            raise HTTPException(404, "桥不存在")
        return _split(conn, bridge_id)


@router.get("/class-drafts")
def list_class_drafts(bridge_id: int, user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM reconcile_class_drafts WHERE bridge_id=? ORDER BY id",
                (bridge_id,),
            ).fetchall()
        )


def _contention_409(conn, holder: str, reason: str) -> None:
    """互斥落败：只写争用占位，禁正式占桥锁。"""
    record_contended(conn, SLOT_KEY, holder, reason)
    audit(conn, holder, "reconcile.contended", SLOT_KEY, reason)
    conn.commit()
    raise HTTPException(
        409,
        detail={
            "error": "对账赎类互斥占用中",
            "resource_key": SLOT_KEY,
            "contended": True,
            "bridge_lock_acquired": False,
        },
    )


@router.post("/runs")
def start_run(body: ReconcileBody, user=Depends(require_roles("admin"))):
    holder = f"{user['username']}:{body.run_code}"
    if not _slot_gate.acquire(blocking=False):
        with connect() as conn:
            _contention_409(conn, holder, body.run_code)
    try:
        with connect() as conn:
            bridge = conn.execute("SELECT id FROM bridges WHERE id=?", (body.bridge_id,)).fetchone()
            if not bridge:
                raise HTTPException(404, "桥不存在")
            return _execute_run(conn, body, user, holder)
    finally:
        _slot_gate.release()


def _execute_run(conn: sqlite3.Connection, body: ReconcileBody, user: dict, holder: str):
    split = _split(conn, body.bridge_id)

    # 甲路径：影子赎存在时按已入账口径跑批 → 整笔拒写，正式累计零增。
    if body.mode == "posted" and split["shadow_redeem_rows"] > 0:
        audit(
            conn,
            user["username"],
            "reconcile.reject",
            body.run_code,
            f"影子赎 {split['shadow_redeem_rows']} 行不得计入已入账；正式累计 {split['cumulative']} 零增",
        )
        conn.commit()
        raise HTTPException(
            409,
            detail={
                "error": "对账不得把影子赎回计入已入账",
                "run_code": body.run_code,
                "bridge_id": body.bridge_id,
                "rejected": True,
                "cumulative_delta": 0,
                "split": {
                    "posted_redeem_rows": split["posted_redeem_rows"],
                    "shadow_redeem_rows": split["shadow_redeem_rows"],
                    "official_posted_rows": split["official_posted_rows"],
                    "cumulative": split["cumulative"],
                },
            },
        )

    # 乙路径：影子只落分类草案簿；跑批不得叠绿。
    if not try_acquire(conn, SLOT_KEY, holder, "对账跑批", placeholder=False):
        # 落败只写争用占位（单一事件），禁正式占桥锁。
        conn.rollback()
        _contention_409(conn, holder, body.run_code)

    _sync_class_drafts(conn, body.bridge_id)
    split = _split(conn, body.bridge_id)
    status = "needs_classification" if split["shadow_redeem_rows"] else "done"
    green = status == "done" and not split["posted_rows_mismatch"]
    try:
        cur = conn.execute(
            "INSERT INTO reconcile_runs(run_code,bridge_id,status,mismatch_count,started_at,finished_at,note,"
            "posted_redeem_rows,shadow_redeem_rows,cumulative,green) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                body.run_code,
                body.bridge_id,
                status,
                split["shadow_redeem_rows"],
                time.time(),
                time.time(),
                body.note,
                split["posted_redeem_rows"],
                split["shadow_redeem_rows"],
                split["cumulative"],
                1 if green else 0,
            ),
        )
    except sqlite3.IntegrityError:
        release(conn, SLOT_KEY, holder)
        conn.rollback()
        raise HTTPException(409, "跑批号重复")
    release(conn, SLOT_KEY, holder)
    audit(
        conn,
        user["username"],
        "reconcile.run",
        body.run_code,
        f"已入账 {split['posted_redeem_rows']} / 影子 {split['shadow_redeem_rows']} / 累计 {split['cumulative']}",
    )
    conn.commit()
    row = row_to_dict(
        conn.execute("SELECT * FROM reconcile_runs WHERE id=?", (cur.lastrowid,)).fetchone()
    )
    row.update(
        {
            "slot": SLOT_KEY,
            "posted_redeem_rows": split["posted_redeem_rows"],
            "shadow_redeem_rows": split["shadow_redeem_rows"],
            "official_posted_rows": split["official_posted_rows"],
            "posted_rows_mismatch": split["posted_rows_mismatch"],
            "cumulative": split["cumulative"],
            "pending_class_drafts": split["pending_class_drafts"],
            "green": green,
        }
    )
    return row


@router.post("/class-drafts/{draft_id}/classify")
def classify_draft(draft_id: int, body: ClassifyBody, user=Depends(require_roles("admin"))):
    """归类确认后原子替换：影子草案升正，对账累计一次性推进。"""
    if body.classify_as != CLASSIFY_REDEEM_POSTED:
        raise HTTPException(409, "归类口径不合法：影子赎只许归类为 redeem_posted")
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        draft = conn.execute(
            "SELECT * FROM reconcile_class_drafts WHERE id=?", (draft_id,)
        ).fetchone()
        if not draft:
            raise HTTPException(404, "分类草案不存在")
        if draft["status"] != "pending":
            raise HTTPException(409, "分类草案已处理")
        book = conn.execute(
            "SELECT * FROM redeem_books WHERE id=?", (draft["book_id"],)
        ).fetchone()
        if not book or book["status"] != "draft":
            raise HTTPException(409, "影子册状态不可升正")
        mint = conn.execute(
            "SELECT * FROM mint_vouchers WHERE id=? AND voucher_kind='official' AND status='active'",
            (book["mint_voucher_id"],),
        ).fetchone()
        if not mint or mint["intent_id"] != book["intent_id"]:
            raise HTTPException(409, "须持有效正式凭证方可升正")
        chal = conn.execute(
            "SELECT * FROM challenge_locks WHERE id=? AND intent_id=? AND status='active'",
            (book["challenge_lock_id"], book["intent_id"]),
        ).fetchone()
        if not chal:
            raise HTTPException(409, "须在挑战期内方可升正")
        conn.execute(
            "UPDATE redeem_books SET status='posted', posted_at=?, posted_by=? WHERE id=?",
            (time.time(), user["username"], book["id"]),
        )
        conn.execute(
            "UPDATE reconcile_class_drafts SET status='classified', classify_as=?, classified_at=?, "
            "classified_by=? WHERE id=?",
            (body.classify_as, time.time(), user["username"], draft_id),
        )
        record_change(
            conn, "redeem_books", book["id"], "status", "draft", "posted", user["username"]
        )
        audit(
            conn,
            user["username"],
            "reconcile.classify",
            book["book_code"],
            f"影子赎归类确认 → 已入账；{body.note}".strip(),
        )
        split = _split(conn, draft["bridge_id"])
        conn.commit()
        return {
            "draft_id": draft_id,
            "book_id": book["id"],
            "classify_as": body.classify_as,
            "status": "classified",
            "posted_redeem_rows": split["posted_redeem_rows"],
            "cumulative": split["cumulative"],
            "pending_class_drafts": split["pending_class_drafts"],
        }
