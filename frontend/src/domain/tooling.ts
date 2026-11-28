/**
 * 工具器械批量交接领域模块（纯前端）。
 *
 * 承载工具成组收领回执的业务差异：传习所按回执逐件验收、签收、预留或拒收，
 * 同一实物未实归前不能被第二组重复收领；状态文案与结论文案集中在这里维护，
 * 后端返回的原始数据保持中文键，页面不散落业务判断。
 */

export type HandoverConclusion = '已签收' | '验收未过' | '待确认预留'

export type QualityStatus = '合格' | '刃口松动' | '损耗'

export type OccupancyStatus = '待领用' | '已预留' | '使用中' | '已归库'

export type HandoverLine = {
  领用请求号: string
  工具ID: number
  工具名称: string
  登记编号: string
  交接号: string
  交接结论: HandoverConclusion
  质量状态: string
  归库状态: string
  签字人: string
  说明: string
}

/** 单件器材追踪记录：在交接明细之上补充回执级的班组与传习所信息。 */
export type PieceTrailLine = HandoverLine & {
  班组名称: string
  传习所名称: string
}

export type HandoverReceipt = {
  id: number
  领用请求号: string
  传习所ID: number
  传习所名称: string
  班组名称: string
  是否确认: boolean
  签字人: string
  明细: HandoverLine[]
  签收件数: number
  预留件数: number
  验收未过件数: number
  可否入场: boolean
  重复提交: boolean
}

export type ReceiptItemInput = {
  tooling_id: number
  quality_check: boolean
  quality_issue?: string | null
}

export type ReceiptInput = {
  request_no: string
  workshop_id: number
  group_name: string
  confirmed: boolean
  signer: string
  items: ReceiptItemInput[]
}

export type PieceTrail = {
  ok: boolean
  工具: {
    id: number
    工具名称: string
    登记编号: string
    质量状态: string
    占用情况: string
  }
  交接记录: PieceTrailLine[]
}

export const CONCLUSION_LABELS: Record<HandoverConclusion, string> = {
  已签收: '已签收（凭交接号入场）',
  验收未过: '验收未过（未入场）',
  待确认预留: '待确认预留（未生成交接号）',
}

export const OCCUPANCY_LABELS: Record<OccupancyStatus, string> = {
  待领用: '待领用',
  已预留: '已预留',
  使用中: '使用中（未实归）',
  已归库: '已归库',
}

/** 交接结论对应的展示色调，用于面板状态点。 */
export function conclusionTone(conclusion: string): 'ok' | 'warn' | 'muted' {
  if (conclusion === '已签收') return 'ok'
  if (conclusion === '验收未过') return 'warn'
  return 'muted'
}

/** 同一把实物在上一组未实归之前不能算作第二组已收领。 */
export function isPieceHeld(occupancy: string): boolean {
  return occupancy === '使用中' || occupancy === '已预留'
}

/** 从回执集合里汇总某班组实际签收过的器材件号（每件都带独立交接号）。 */
export function signedPieceIds(receipts: HandoverReceipt[], groupName?: string): number[] {
  const ids = new Set<number>()
  for (const receipt of receipts) {
    if (groupName && receipt.班组名称 !== groupName) continue
    for (const line of receipt.明细) {
      if (line.交接结论 === '已签收') ids.add(line.工具ID)
    }
  }
  return [...ids].sort((a, b) => a - b)
}
