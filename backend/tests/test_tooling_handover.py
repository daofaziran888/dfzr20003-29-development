"""工具器械批量交接测试。

完整演练传习所开班交接场景：
早班借三把凿，A/B 到场、C 刃口松动验收未过；备用凿 D 同时被早班补领（已确认）
和晚班占用（未确认）争抢；随后办理 C 的损耗归库并核对最终归属与签收件号。
"""
from __future__ import annotations

from app.services import tooling_handover as handover
from app.store import store

A_ID, B_ID, C_ID, D_ID = 4, 5, 6, 7
WORKSHOP_ID = 1


def _line(receipt: dict, tooling_id: int) -> dict:
    matches = [line for line in receipt["明细"] if line["工具ID"] == tooling_id]
    assert matches, f"回执中缺少工具 {tooling_id} 的明细"
    return matches[0]


class TestFirstReceiptInspection:
    """早班第一次回执：A/B 验收通过，C 刃口松动拒收。"""

    def test_ab_signed_c_rejected(self):
        result = handover.submit_receipt({
            "request_no": "REQ-MORNING-1",
            "workshop_id": WORKSHOP_ID,
            "group_name": "早班",
            "confirmed": True,
            "signer": "王传习",
            "items": [
                {"tooling_id": A_ID, "quality_check": True},
                {"tooling_id": B_ID, "quality_check": True},
                {"tooling_id": C_ID, "quality_check": False, "quality_issue": "刃口松动"},
            ],
        })
        assert result["ok"] is True
        receipt = result["entry"]

        line_a = _line(receipt, A_ID)
        line_b = _line(receipt, B_ID)
        line_c = _line(receipt, C_ID)
        assert line_a["交接结论"] == handover.LINE_SIGNED
        assert line_b["交接结论"] == handover.LINE_SIGNED
        assert line_c["交接结论"] == handover.LINE_REJECTED
        assert line_c["质量状态"] == "刃口松动"

        # 每件已签收器材都有独立交接号，可追踪到交接签字
        assert line_a["交接号"].startswith("JH-")
        assert line_b["交接号"].startswith("JH-")
        assert line_a["交接号"] != line_b["交接号"]
        assert line_a["签字人"] == "王传习"
        # 验收未过不生成交接号、不占库
        assert line_c["交接号"] == ""

    def test_signed_pieces_occupied_and_rejected_piece_free(self):
        assert store.find("tooling", A_ID)["占用情况"] == handover.OCCUPANCY_HELD
        assert store.find("tooling", B_ID)["占用情况"] == handover.OCCUPANCY_HELD
        # C 未入场，仍是待领用，只在回执里留下验收未过记录
        assert store.find("tooling", C_ID)["占用情况"] == handover.OCCUPANCY_FREE

    def test_morning_first_two_can_enter(self):
        receipts = handover.list_receipts(request_no="REQ-MORNING-1")
        assert receipts[0]["可否入场"] is True
        assert receipts[0]["签收件数"] == 2
        assert receipts[0]["验收未过件数"] == 1


class TestSamePieceCannotBeDoubleReceived:
    """同一把实物在上一组未实归之前，不能算作第二组已收领。"""

    def test_second_group_cannot_sign_occupied_piece(self):
        result = handover.submit_receipt({
            "request_no": "REQ-OTHER-1",
            "workshop_id": WORKSHOP_ID,
            "group_name": "插班练习组",
            "confirmed": True,
            "items": [{"tooling_id": A_ID, "quality_check": True}],
        })
        assert result["ok"] is True
        line = _line(result["entry"], A_ID)
        assert line["交接结论"] == handover.LINE_REJECTED
        assert "尚未实归" in line["说明"]
        assert result["entry"]["可否入场"] is False
        # A 仍归早班占用，没有产生第二张交接号
        assert store.find("tooling", A_ID)["占用情况"] == handover.OCCUPANCY_HELD


class TestIdempotentResubmit:
    """同一领用请求重复传回：先前已签收器材保持同一交接号。"""

    def test_resubmit_keeps_handover_numbers(self):
        first = handover.list_receipts(request_no="REQ-MORNING-1")[0]
        first_no_a = _line(first, A_ID)["交接号"]
        first_no_b = _line(first, B_ID)["交接号"]

        result = handover.submit_receipt({
            "request_no": "REQ-MORNING-1",
            "workshop_id": WORKSHOP_ID,
            "group_name": "早班",
            "confirmed": True,
            "signer": "王传习",
            "items": [
                {"tooling_id": A_ID, "quality_check": True},
                {"tooling_id": B_ID, "quality_check": True},
                {"tooling_id": C_ID, "quality_check": False, "quality_issue": "刃口松动"},
            ],
        })
        assert result["ok"] is True
        assert result["entry"]["重复提交"] is True
        assert "保持原交接号" in result["message"]
        assert _line(result["entry"], A_ID)["交接号"] == first_no_a
        assert _line(result["entry"], B_ID)["交接号"] == first_no_b
        # 重复传回不重复占库
        assert store.find("tooling", A_ID)["占用情况"] == handover.OCCUPANCY_HELD


class TestConcurrentDReservationAndSupplement:
    """早班补领 D（已确认）与晚班占用 D（未确认）同时提交。"""

    def test_late_shift_unconfirmed_only_reserves(self):
        result = handover.submit_receipt({
            "request_no": "REQ-EVENING-1",
            "workshop_id": WORKSHOP_ID,
            "group_name": "晚班",
            "confirmed": False,
            "signer": "李值守",
            "items": [{"tooling_id": D_ID, "quality_check": True}],
        })
        assert result["ok"] is True
        line = _line(result["entry"], D_ID)
        assert line["交接结论"] == handover.LINE_RESERVED
        assert line["交接号"] == ""
        assert result["entry"]["签收件数"] == 0
        assert result["entry"]["可否入场"] is False
        assert store.find("tooling", D_ID)["占用情况"] == handover.OCCUPANCY_RESERVED

    def test_morning_confirmed_supplement_preempts_reservation(self):
        result = handover.submit_receipt({
            "request_no": "REQ-MORNING-2",
            "workshop_id": WORKSHOP_ID,
            "group_name": "早班",
            "confirmed": True,
            "signer": "王传习",
            "items": [{"tooling_id": D_ID, "quality_check": True}],
        })
        assert result["ok"] is True
        line = _line(result["entry"], D_ID)
        assert line["交接结论"] == handover.LINE_SIGNED
        assert line["交接号"].startswith("JH-")
        assert result["entry"]["可否入场"] is True
        # D 最终被早班实际收领
        assert store.find("tooling", D_ID)["占用情况"] == handover.OCCUPANCY_HELD

        # 晚班的未确认预留自动释放，且晚班始终没有拿到交接号
        evening = handover.list_receipts(request_no="REQ-EVENING-1")[0]
        evening_line = _line(evening, D_ID)
        assert evening_line["交接结论"] == handover.LINE_REJECTED
        assert evening_line["交接号"] == ""
        assert "早班确认收领" in evening_line["说明"]
        assert "自动释放" in evening_line["说明"]

    def test_late_shift_cannot_enter_with_receipt(self):
        evening = handover.list_receipts(request_no="REQ-EVENING-1")[0]
        assert evening["签收件数"] == 0
        assert evening["可否入场"] is False


class TestLossReturnOnlyTouchesOnePiece:
    """归还损耗件时只调整该件的质量状态和占用情况。"""

    def test_c_loss_return_without_handover_no(self):
        # C 验收未过、没有交接号，凭器材 ID 办理损耗归库
        result = handover.return_loss_piece({
            "tooling_id": C_ID,
            "quality_status": "损耗",
            "signer": "王传习",
        })
        assert result["ok"] is True
        piece_c = store.find("tooling", C_ID)
        assert piece_c["质量状态"] == "损耗"
        assert piece_c["占用情况"] == handover.OCCUPANCY_RETURNED

    def test_group_members_unchanged_after_c_return(self):
        # 同组 A/B/D 仍在使用中，质量状态未受影响
        for tooling_id in (A_ID, B_ID, D_ID):
            piece = store.find("tooling", tooling_id)
            assert piece["占用情况"] == handover.OCCUPANCY_HELD
            assert piece["质量状态"] == handover.QUALITY_OK

    def test_loss_return_requires_identifier(self):
        result = handover.return_loss_piece({})
        assert result["ok"] is False
        assert "交接号或器材 ID" in result["message"]

    def test_loss_return_unknown_piece(self):
        result = handover.return_loss_piece({"tooling_id": 999})
        assert result["ok"] is False
        assert "不存在" in result["message"]


class TestFinalAudit:
    """场景收尾核对：D 发给谁、早班实际签收了哪些件号。"""

    def test_d_final_owner_is_morning_shift(self):
        trail = handover.piece_trail(D_ID)
        assert trail["ok"] is True
        assert trail["工具"]["占用情况"] == handover.OCCUPANCY_HELD
        signed = [r for r in trail["交接记录"] if r["交接结论"] == handover.LINE_SIGNED]
        assert len(signed) == 1
        assert signed[0]["班组名称"] == "早班"
        assert signed[0]["领用请求号"] == "REQ-MORNING-2"
        assert signed[0]["交接号"].startswith("JH-")

    def test_morning_actual_signed_piece_numbers(self):
        # 早班实际签收：A、B（首单）+ D（补单），C 从未签收
        signed_pieces: set[int] = set()
        for request_no in ("REQ-MORNING-1", "REQ-MORNING-2"):
            for receipt in handover.list_receipts(request_no=request_no):
                for line in receipt["明细"]:
                    if line["交接结论"] == handover.LINE_SIGNED:
                        signed_pieces.add(line["工具ID"])
        assert signed_pieces == {A_ID, B_ID, D_ID}

        c_lines = []
        for receipt in handover.list_receipts():
            c_lines.extend(
                line for line in receipt["明细"]
                if line["工具ID"] == C_ID and line["交接结论"] == handover.LINE_SIGNED
            )
        assert c_lines == []

    def test_every_signed_line_has_signature_and_handover_no(self):
        # 接收记录须追踪到每一件器材的交接签字
        for receipt in handover.list_receipts():
            for line in receipt["明细"]:
                if line["交接结论"] == handover.LINE_SIGNED:
                    assert line["交接号"]
                    assert line["签字人"]
                    assert line["登记编号"]


class TestReturnedPieceCanBeReceivedAgain:
    """损耗归库释放占用后，同一实物可被下一组凭新交接号收领。"""

    def test_returned_c_can_be_re_signed_with_new_handover_no(self):
        # C 已损耗归库（见 TestLossReturnOnlyTouchesOnePiece），占用已释放
        result = handover.submit_receipt({
            "request_no": "REQ-NEXT-1",
            "workshop_id": WORKSHOP_ID,
            "group_name": "次日早班",
            "confirmed": True,
            "signer": "赵值守",
            "items": [{"tooling_id": C_ID, "quality_check": True}],
        })
        assert result["ok"] is True
        line = _line(result["entry"], C_ID)
        assert line["交接结论"] == handover.LINE_SIGNED
        # 归库后的再收领生成新交接号，历史签收记录仍保留可追溯
        assert line["交接号"].startswith("JH-")


class TestToolingRegistrationDefaults:
    """单件器材登记后应自带质量状态与占用情况，供批量交接使用。"""

    def test_new_tool_defaults_to_qualified_and_free(self):
        from app.services import SERVICES

        service = SERVICES["tooling"]
        entry, missing = service.create_entry({
            "工具名称": "新登记圆凿",
            "制作材质": "高碳钢",
            "维护周期": "每月保养",
        })
        assert missing == []
        assert entry is not None
        assert entry["质量状态"] == handover.QUALITY_OK
        assert entry["占用情况"] == handover.OCCUPANCY_FREE

        # 新登记的合格器材立即可被回执收领
        result = handover.submit_receipt({
            "request_no": "REQ-NEW-TOOL-1",
            "workshop_id": WORKSHOP_ID,
            "group_name": "试用组",
            "confirmed": True,
            "items": [{"tooling_id": entry["id"], "quality_check": True}],
        })
        assert result["entry"]["签收件数"] == 1
