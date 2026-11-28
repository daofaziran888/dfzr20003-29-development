"""工具器械批量交接领域服务。

传习所开班前按「工具成组收领回执」一次性交接整组工具：
- 回执按领用请求号幂等，同一请求重复传回时已签收器材保持同一交接号；
- 每件实物器材单独占库，上一组未实归前不能再算作第二组已收领；
- 未确认的占用申请只做预留登记，不视为已收领，也不阻挡已确认的补领；
- 损耗归库只调整该件的质量状态与占用情况，不影响同组其他器材。
"""
from __future__ import annotations

import re
from typing import Any

from app.store import store

# 单件器材的质量状态 / 占用情况
QUALITY_OK = "合格"
QUALITY_LOOSE = "刃口松动"
QUALITY_DAMAGED = "损耗"
OCCUPANCY_FREE = "待领用"
OCCUPANCY_RESERVED = "已预留"
OCCUPANCY_HELD = "使用中"
OCCUPANCY_RETURNED = "已归库"

# 回执明细行的交接结论
LINE_SIGNED = "已签收"
LINE_REJECTED = "验收未过"
LINE_RESERVED = "待确认预留"

HANDOVER_TABLE = "tooling_handover"


def _new_handover_id(extra: list[str] | None = None) -> str:
    """逐件生成交接号（形如 JH-2026-0001），每件已签收器材一个唯一交接号。

    extra 传入本次回执内已分配、尚未入库的交接号，避免同一张回执内重号。
    """
    max_seq = 0
    for receipt in store.rows(HANDOVER_TABLE):
        for line in receipt.get("明细", []):
            match = re.search(r"(\d+)$", str(line.get("交接号", "")))
            if match:
                max_seq = max(max_seq, int(match.group(1)))
    for handover_no in extra or []:
        match = re.search(r"(\d+)$", str(handover_no))
        if match:
            max_seq = max(max_seq, int(match.group(1)))
    return f"JH-2026-{max_seq + 1:04d}"


def _find_piece(tooling_id: int) -> dict[str, Any] | None:
    return store.find("tooling", tooling_id)


def _request_lines(request_no: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for receipt in store.rows(HANDOVER_TABLE):
        if receipt.get("领用请求号") == request_no:
            lines.extend(receipt.get("明细", []))
    return lines


def _active_hold(piece_id: int) -> dict[str, Any] | None:
    """查找该件当前仍未实归的签收记录（同一实物未归库前不得二次签收）。"""
    for receipt in store.rows(HANDOVER_TABLE):
        for line in receipt.get("明细", []):
            if int(line.get("工具ID", 0)) == piece_id and line.get("交接结论") == LINE_SIGNED:
                if line.get("归库状态") != OCCUPANCY_RETURNED:
                    return line
    return None


def _reservation(piece_id: int, *, exclude_request: str | None = None) -> dict[str, Any] | None:
    """查找该件尚未确认的占用预留。"""
    for receipt in store.rows(HANDOVER_TABLE):
        if exclude_request and receipt.get("领用请求号") == exclude_request:
            continue
        for line in receipt.get("明细", []):
            if int(line.get("工具ID", 0)) == piece_id and line.get("交接结论") == LINE_RESERVED:
                return line
    return None


def submit_receipt(payload: dict[str, Any]) -> dict[str, Any]:
    """提交一张工具成组收领回执，逐件验收并签收实际入场设备。

    payload 字段：
      request_no      领用请求号（幂等键）
      workshop_id     传习所 ID
      group_name      班组名称，如「早班」
      confirmed       本次申请是否已确认；未确认申请只登记预留
      signer          交接签字人
      items           明细 [{tooling_id, quality_check}]，quality_check=true 表示验收通过
    """
    request_no = str(payload.get("request_no") or "").strip()
    if not request_no:
        return {"ok": False, "message": "领用请求号不能为空"}
    workshop_id = payload.get("workshop_id")
    workshop = store.find("workshop", int(workshop_id)) if workshop_id is not None else None
    if workshop is None:
        return {"ok": False, "message": f"传习所 {workshop_id} 不存在，无法签收回执"}

    raw_items = payload.get("items") or []
    if not raw_items:
        return {"ok": False, "message": "回执至少要包含一件器材的交接明细"}

    confirmed = bool(payload.get("confirmed", True))
    group_name = str(payload.get("group_name") or "未命名班组")
    signer = str(payload.get("signer") or "传习所值班员")

    # 幂等：同一领用请求重复传回，先前已签收的器材保持同一交接号。
    existing = next(
        (r for r in store.rows(HANDOVER_TABLE) if r.get("领用请求号") == request_no),
        None,
    )
    prior_lines = _request_lines(request_no)
    prior_signed = {
        int(line["工具ID"]): line
        for line in prior_lines
        if line.get("交接结论") == LINE_SIGNED
    }

    detail: list[dict[str, Any]] = []
    conflict_messages: list[str] = []
    signed_count = 0
    reserved_count = 0
    rejected_count = 0

    for raw in raw_items:
        tooling_id = int(raw.get("tooling_id"))
        piece = _find_piece(tooling_id)
        if piece is None:
            detail.append({
                "工具ID": tooling_id,
                "工具名称": f"工具 {tooling_id}",
                "登记编号": "",
                "交接号": "",
                "交接结论": LINE_REJECTED,
                "质量状态": "",
                "归库状态": "",
                "签字人": signer,
                "说明": "器材不存在，无法交接",
            })
            conflict_messages.append(f"工具 {tooling_id} 不存在")
            rejected_count += 1
            continue

        common = {
            "领用请求号": request_no,
            "工具ID": tooling_id,
            "工具名称": piece.get("工具名称", ""),
            "登记编号": piece.get("登记编号", ""),
            "签字人": signer,
        }

        # 重复请求：已签收过的实物直接沿用原交接号，不重复占库。
        if tooling_id in prior_signed:
            old = prior_signed[tooling_id]
            detail.append({
                **common,
                "交接号": old["交接号"],
                "交接结论": LINE_SIGNED,
                "质量状态": old.get("质量状态", piece.get("质量状态", QUALITY_OK)),
                "归库状态": old.get("归库状态", OCCUPANCY_HELD),
                "说明": "同一领用请求重复传回，保持原交接号",
            })
            signed_count += 1
            continue

        quality_passed = raw.get("quality_check", True)
        if not quality_passed:
            # 验收未过（如刃口松动）：不签收、不占库，只记录验收结论。
            detail.append({
                **common,
                "交接号": "",
                "交接结论": LINE_REJECTED,
                "质量状态": str(raw.get("quality_issue") or QUALITY_LOOSE),
                "归库状态": piece.get("占用情况", OCCUPANCY_FREE),
                "说明": "验收未过，器材未入场，等待补领",
            })
            rejected_count += 1
            continue

        hold = _active_hold(tooling_id)
        if hold is not None:
            # 同一把实物上一组未实归，不能算作第二组已收领。
            detail.append({
                **common,
                "交接号": "",
                "交接结论": LINE_REJECTED,
                "质量状态": piece.get("质量状态", QUALITY_OK),
                "归库状态": piece.get("占用情况", OCCUPANCY_HELD),
                "说明": f"实物尚未实归（交接号 {hold.get('交接号')}），不能重复收领",
            })
            conflict_messages.append(
                f"{piece.get('工具名称')} 被交接号 {hold.get('交接号')} 占用且未归库"
            )
            rejected_count += 1
            continue

        if not confirmed:
            # 未确认的领用申请：只做占用预留，不生成交接号、不算已收领。
            reservation = _reservation(tooling_id)
            if reservation is not None:
                reservation_request = reservation.get("领用请求号") or "其他班组"
                detail.append({
                    **common,
                    "交接号": "",
                    "交接结论": LINE_REJECTED,
                    "质量状态": piece.get("质量状态", QUALITY_OK),
                    "归库状态": OCCUPANCY_RESERVED,
                    "说明": f"已被请求 {reservation_request} 预留，待传习所协调",
                })
                conflict_messages.append(
                    f"{piece.get('工具名称')} 已被其他未确认申请预留"
                )
                rejected_count += 1
                continue
            piece["占用情况"] = OCCUPANCY_RESERVED
            detail.append({
                **common,
                "交接号": "",
                "交接结论": LINE_RESERVED,
                "质量状态": piece.get("质量状态", QUALITY_OK),
                "归库状态": OCCUPANCY_RESERVED,
                "说明": "申请尚未确认，先登记占用预留",
            })
            reserved_count += 1
            continue

        # 已确认申请：未确认的预留不阻挡补领，确认收领优先。
        reservation = _reservation(tooling_id, exclude_request=request_no)
        if reservation is not None:
            reservation_request = (
                reservation.get("领用请求号")
                or next(
                    (r.get("领用请求号") for r in store.rows(HANDOVER_TABLE)
                     if reservation in r.get("明细", [])),
                    "未知请求",
                )
            )
            reservation["交接结论"] = LINE_REJECTED
            reservation["归库状态"] = OCCUPANCY_FREE
            reservation["说明"] = (
                f"实物已由{group_name}确认收领，原预留（请求 "
                f"{reservation_request}）自动释放"
            )
            conflict_messages.append(
                f"{piece.get('工具名称')} 的未确认预留已让位于确认收领"
            )

        handover_no = _new_handover_id([line["交接号"] for line in detail])
        piece["占用情况"] = OCCUPANCY_HELD
        detail.append({
            **common,
            "交接号": handover_no,
            "交接结论": LINE_SIGNED,
            "质量状态": piece.get("质量状态", QUALITY_OK),
            "归库状态": OCCUPANCY_HELD,
            "说明": "实物验收通过，凭交接号入场",
        })
        signed_count += 1

    # 凭各自交接号入场：只要有已签收器材即可先行入场（如早班前两把先使用），
    # 冲突明细留给传习所核对；全部未签收的回执不能入场。
    can_enter = signed_count > 0
    receipt = {
        "id": max((int(r.get("id", 0)) for r in store.rows(HANDOVER_TABLE)), default=0) + 1,
        "领用请求号": request_no,
        "传习所ID": int(workshop_id),
        "传习所名称": workshop.get("场所名称", ""),
        "班组名称": group_name,
        "是否确认": confirmed,
        "签字人": signer,
        "明细": detail,
        "签收件数": signed_count,
        "预留件数": reserved_count,
        "验收未过件数": rejected_count,
        "可否入场": can_enter,
        "重复提交": existing is not None,
    }
    store.rows(HANDOVER_TABLE).append(receipt)

    if existing is not None:
        message = f"领用请求 {request_no} 重复传回，已签收器材保持原交接号，本次回执已追加记录"
    elif not confirmed:
        message = f"{group_name}的领用申请尚未确认，已登记 {reserved_count} 件占用预留，暂不生成交接号"
    elif rejected_count:
        message = (
            f"{group_name}回执已处理：签收 {signed_count} 件可凭交接号先行入场，"
            f"另有 {rejected_count} 件未签收，传习所核对项：{'；'.join(conflict_messages)}"
        )
    elif conflict_messages:
        # 全部签收，但存在预留让位等需要知会的核对项
        message = (
            f"{group_name}回执已处理：{signed_count} 件全部签收可凭交接号入场；"
            f"核对提示：{'；'.join(conflict_messages)}"
        )
    else:
        message = (
            f"{group_name}回执已处理：签收 {signed_count} 件、验收未过 {rejected_count} 件，"
            "可凭各自交接号入场"
        )
    return {"ok": True, "message": message, "entry": receipt, "conflicts": conflict_messages}


def return_loss_piece(payload: dict[str, Any]) -> dict[str, Any]:
    """损耗件归库：只调整该件的质量状态和占用情况。

    payload 字段（二选一）：
      handover_no     原交接号，用于已签收器材的归库
      tooling_id      器材 ID，用于验收未过、未生成交接号的损耗件归库
      quality_status  归库质量状态，默认「损耗」
      signer          归库签字人
    """
    handover_no = str(payload.get("handover_no") or "").strip()
    tooling_id = payload.get("tooling_id")
    quality_status = str(payload.get("quality_status") or QUALITY_DAMAGED)
    signer = str(payload.get("signer") or "传习所值班员")
    if not handover_no and tooling_id is None:
        return {"ok": False, "message": "归库必须提供原交接号或器材 ID"}

    target_line: dict[str, Any] | None = None
    piece: dict[str, Any] | None = None

    if handover_no:
        for receipt in store.rows(HANDOVER_TABLE):
            for line in receipt.get("明细", []):
                if line.get("交接号") == handover_no and line.get("交接结论") == LINE_SIGNED:
                    target_line = line
                    break
        if target_line is None:
            return {"ok": False, "message": f"交接号 {handover_no} 没有对应的已签收器材"}
        if target_line.get("归库状态") == OCCUPANCY_RETURNED:
            return {"ok": False, "message": f"交接号 {handover_no} 的器材已实归，不能重复归库"}
        piece = _find_piece(int(target_line["工具ID"]))
    else:
        piece = _find_piece(int(tooling_id))
        if piece is None:
            return {"ok": False, "message": f"工具 {tooling_id} 不存在"}
        if _active_hold(int(tooling_id)) is not None:
            return {
                "ok": False,
                "message": f"工具 {tooling_id} 仍有未实归的交接号，应凭交接号办理归库",
            }
        # 验收未过的器材没有交接号，取回该件最近一条验收记录补记归库结论。
        for receipt in reversed(store.rows(HANDOVER_TABLE)):
            for line in reversed(receipt.get("明细", [])):
                if int(line.get("工具ID", 0)) == int(tooling_id):
                    target_line = line
                    break
            if target_line is not None:
                break

    # 只动这一件：质量状态与占用情况，同组其他器材不受影响。
    piece["质量状态"] = quality_status
    piece["占用情况"] = OCCUPANCY_RETURNED
    if target_line is not None:
        target_line["质量状态"] = quality_status
        target_line["归库状态"] = OCCUPANCY_RETURNED
        target_line["说明"] = f"{signer} 办理损耗归库，质量状态调整为「{quality_status}」"

    label = target_line.get("工具名称") if target_line else piece.get("工具名称")
    return {
        "ok": True,
        "message": (
            f"{label} 已损耗归库，仅调整该件质量状态与占用情况，同组其他器材不受影响"
        ),
        "entry": target_line or piece,
    }


def list_receipts(request_no: str | None = None) -> list[dict[str, Any]]:
    """回执清单，可按领用请求号过滤，供传习所清点入场和归库。"""
    rows = store.rows(HANDOVER_TABLE)
    if request_no:
        rows = [r for r in rows if r.get("领用请求号") == request_no]
    return rows


def piece_trail(tooling_id: int) -> dict[str, Any]:
    """单件器材的交接签字追踪：每件接收记录都能追到交接签字。"""
    piece = _find_piece(tooling_id)
    if piece is None:
        return {"ok": False, "message": f"工具 {tooling_id} 不存在"}
    trail = []
    for receipt in store.rows(HANDOVER_TABLE):
        for line in receipt.get("明细", []):
            if int(line.get("工具ID", 0)) == tooling_id:
                trail.append({
                    "领用请求号": receipt.get("领用请求号"),
                    "班组名称": receipt.get("班组名称"),
                    "传习所名称": receipt.get("传习所名称"),
                    **line,
                })
    return {
        "ok": True,
        "工具": {
            "id": piece.get("id"),
            "工具名称": piece.get("工具名称"),
            "登记编号": piece.get("登记编号"),
            "质量状态": piece.get("质量状态"),
            "占用情况": piece.get("占用情况"),
        },
        "交接记录": trail,
    }
