"""中继节点心跳与路由。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import current_user, require_roles
from db import audit, connect, row_to_dict, rows_to_list
from locks import _holder, record_contended

router = APIRouter(prefix="/api/xchain/relayers", tags=["relayers"])


class HeartbeatBody(BaseModel):
    relayer_id: int
    status: str = "online"


@router.get("")
def list_relayers(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT r.*, b.bridge_code FROM relayers r JOIN bridges b ON b.id=r.bridge_id ORDER BY r.id"
            ).fetchall()
        )


@router.post("/heartbeat")
def heartbeat(body: HeartbeatBody, user=Depends(require_roles("operator", "admin"))):
    with connect() as conn:
        row = conn.execute("SELECT * FROM relayers WHERE id=?", (body.relayer_id,)).fetchone()
        if not row:
            raise HTTPException(404, "中继不存在")
        conn.execute(
            "UPDATE relayers SET status=?, last_heartbeat=? WHERE id=?",
            (body.status, time.time(), body.relayer_id),
        )
        # 中继判口径：对账赎类互斥占用时，中继只登记争用占位，不共振正式赎类。
        contended = False
        holder = _holder(conn, "对账赎类互斥")
        if body.status == "degraded" and holder:
            record_contended(conn, "对账赎类互斥", f"relayer:{body.relayer_id}", "中继判口径")
            audit(conn, user["username"], "relayer.contended", row["relayer_code"], "对账赎类互斥占用")
            contended = True
        conn.commit()
        out = row_to_dict(conn.execute("SELECT * FROM relayers WHERE id=?", (body.relayer_id,)).fetchone())
        out["reconcile_contended"] = contended
        return out
