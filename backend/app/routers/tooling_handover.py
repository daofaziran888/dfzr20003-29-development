"""工具器械批量交接路由：传习所凭工具成组收领回执签收实际入场设备。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import tooling_handover

router = APIRouter(prefix="/api/tooling-handovers", tags=["工具批量交接"])


class HandoverItem(BaseModel):
    tooling_id: int
    quality_check: bool = True
    quality_issue: str | None = None


class ReceiptPayload(BaseModel):
    request_no: str
    workshop_id: int
    group_name: str = "未命名班组"
    confirmed: bool = True
    signer: str = "传习所值班员"
    items: list[HandoverItem] = Field(default_factory=list)


class LossReturnPayload(BaseModel):
    handover_no: str | None = None
    tooling_id: int | None = None
    quality_status: str = "损耗"
    signer: str = "传习所值班员"


@router.post("/receipts")
def submit_receipt(payload: ReceiptPayload) -> dict[str, Any]:
    """提交工具成组收领回执：逐件验收、签收、预留或拒收。"""
    return tooling_handover.submit_receipt(payload.model_dump())


@router.post("/loss-return")
def return_loss_piece(payload: LossReturnPayload) -> dict[str, Any]:
    """损耗件归库：只调整该件的质量状态和占用情况。"""
    result = tooling_handover.return_loss_piece(payload.model_dump())
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result


@router.get("/receipts")
def list_receipts(request_no: str | None = None) -> dict[str, Any]:
    """回执清单：传习所清点入场与归库情况。"""
    rows = tooling_handover.list_receipts(request_no=request_no)
    return {"items": rows, "total": len(rows)}


@router.get("/pieces/{tooling_id}/trail")
def piece_trail(tooling_id: int) -> dict[str, Any]:
    """单件器材交接签字追踪。"""
    result = tooling_handover.piece_trail(tooling_id)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["message"])
    return result
