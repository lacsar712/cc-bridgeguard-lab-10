"""审计日志只读。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from auth import current_user
from db import connect, rows_to_list

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("/shift-book")
def shift_book(user=Depends(current_user), limit: int = Query(200, le=500)):
    """铸赎当班册：对账赎类口径与放行词入册，邻题日切放行词拒入册。"""
    with connect() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM shift_book ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        )


@router.get("")
def list_audit(
    user=Depends(current_user),
    action: str | None = Query(None),
    limit: int = Query(200, le=500),
):
    with connect() as conn:
        q = "SELECT * FROM audit_logs WHERE 1=1"
        args: list = []
        if action:
            q += " AND action LIKE ?"
            args.append(f"%{action}%")
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        return rows_to_list(conn.execute(q, args).fetchall())