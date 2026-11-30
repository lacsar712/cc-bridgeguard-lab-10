"""中继写闸资源争用锁 — lock_events 表。"""
from __future__ import annotations

import os
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import current_user, require_roles
from db import audit, connect, row_to_dict, rows_to_list

router = APIRouter(prefix="/api/locks", tags=["locks"])


class LockBody(BaseModel):
    resource_key: str
    reason: str = ""


def _holder(conn, resource_key: str) -> str | None:
    row = conn.execute(
        """
        SELECT holder FROM lock_events
        WHERE resource_key=? AND action='acquire'
        AND id > COALESCE(
          (SELECT MAX(id) FROM lock_events WHERE resource_key=? AND action='release'), 0
        )
        ORDER BY id DESC LIMIT 1
        """,
        (resource_key, resource_key),
    ).fetchone()
    return row["holder"] if row else None


def try_acquire(
    conn,
    resource_key: str,
    holder: str,
    reason: str = "",
    *,
    commit: bool = False,
    placeholder: bool = True,
) -> bool:
    """原子争取资源位。返回是否由调用方持有。

    BEGIN IMMEDIATE 串行化持有者判定与占位写入，避免双抢无锁双成。
    commit=True 时单请求路径立即提交成功占位；失败落「争用占位」后同样提交。
    """
    conn.execute("BEGIN IMMEDIATE")
    existing = _holder(conn, resource_key)
    if existing and existing != holder:
        if placeholder:
            _contended(conn, resource_key, holder, existing, reason)
        if commit:
            conn.commit()
        return False
    if existing:
        if commit:
            conn.commit()
        return True
    code = f"LK-{int(time.time() * 1000) % 10_000_000:07d}-{os.urandom(2).hex()}"
    conn.execute(
        "INSERT INTO lock_events(code,resource_key,holder,action,reason,created_at) "
        "VALUES(?,?,?,?,?,?)",
        (code, resource_key, holder, "acquire", reason, time.time()),
    )
    if commit:
        conn.commit()
    return True


def _contended(conn, resource_key: str, holder: str, existing: str, reason: str) -> None:
    """互斥落败只写争用占位，不占正式桥锁、不覆盖持有者。"""
    code = f"LKC-{int(time.time() * 1000) % 10_000_000:07d}-{os.urandom(2).hex()}"
    conn.execute(
        "INSERT INTO lock_events(code,resource_key,holder,action,reason,created_at) "
        "VALUES(?,?,?,?,?,?)",
        (code, resource_key, holder, "contended", f"{existing}|{reason}", time.time()),
    )


def record_contended(conn, resource_key: str, holder: str, reason: str = "") -> None:
    existing = _holder(conn, resource_key) or "未知"
    _contended(conn, resource_key, holder, existing, reason)


def release(conn, resource_key: str, holder: str | None = None) -> None:
    cur = _holder(conn, resource_key)
    if not cur:
        return
    if holder and cur != holder:
        raise HTTPException(409, "仅持有者方可释放")
    code = f"LKR-{int(time.time() * 1000) % 10_000_000:07d}-{os.urandom(2).hex()}"
    conn.execute(
        "INSERT INTO lock_events(code,resource_key,holder,action,reason,created_at) "
        "VALUES(?,?,?,?,?,?)",
        (code, resource_key, holder or cur, "release", "", time.time()),
    )


@router.get("")
def list_lock_events(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(
            conn.execute("SELECT * FROM lock_events ORDER BY id DESC LIMIT 200").fetchall()
        )


@router.get("/active")
def list_active(user=Depends(current_user)):
    with connect() as conn:
        keys = conn.execute(
            "SELECT DISTINCT resource_key FROM lock_events"
        ).fetchall()
        out = []
        for k in keys:
            h = _holder(conn, k["resource_key"])
            if h:
                out.append({"resource_key": k["resource_key"], "holder": h})
        return out


@router.post("/acquire")
def acquire_lock(body: LockBody, user=Depends(require_roles("operator", "admin"))):
    with connect() as conn:
        ok = try_acquire(conn, body.resource_key, user["username"], body.reason, commit=True)
        if not ok:
            row = conn.execute(
                """
                SELECT holder FROM lock_events
                WHERE resource_key=? AND action='acquire'
                ORDER BY id DESC LIMIT 1
                """,
                (body.resource_key,),
            ).fetchone()
            raise HTTPException(409, f"中继写闸占用中：{row['holder'] if row else '未知'}")
        audit(conn, user["username"], "lock.acquire", body.resource_key, body.reason)
        conn.commit()
        return {"ok": True, "resource_key": body.resource_key}


@router.post("/release")
def release_lock(body: LockBody, user=Depends(require_roles("operator", "admin"))):
    with connect() as conn:
        release(conn, body.resource_key, user["username"])
        audit(conn, user["username"], "lock.release", body.resource_key, body.reason)
        conn.commit()
        return {"ok": True}
