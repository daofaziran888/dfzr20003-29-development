import { request } from './client'
import type { HandoverReceipt, PieceTrail, ReceiptInput } from '@/domain/tooling'

const BASE = '/api/tooling-handovers'

export type HandoverActionResult<T> = {
  ok: boolean
  message: string
  entry?: T
  conflicts?: string[]
}

/** 提交工具成组收领回执：逐件验收、签收、预留或拒收。 */
export async function submitHandoverReceipt(
  input: ReceiptInput,
): Promise<HandoverActionResult<HandoverReceipt>> {
  const response = await request(`${BASE}/receipts`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
  if (!response.ok) throw new Error('回执提交失败')
  return await response.json()
}

/** 损耗件归库：凭交接号或器材 ID，只调整该件质量状态与占用情况。 */
export async function returnLossPiece(input: {
  handover_no?: string
  tooling_id?: number
  quality_status?: string
  signer?: string
}): Promise<HandoverActionResult<unknown>> {
  const response = await request(`${BASE}/loss-return`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => ({ detail: '损耗归库失败' }))
    throw new Error(detail.detail ?? '损耗归库失败')
  }
  return await response.json()
}

/** 回执清单，可按领用请求号过滤。 */
export async function listHandoverReceipts(requestNo?: string): Promise<{
  items: HandoverReceipt[]
  total: number
}> {
  const query = requestNo ? `?request_no=${encodeURIComponent(requestNo)}` : ''
  const response = await request(`${BASE}/receipts${query}`)
  if (!response.ok) throw new Error('交接回执读取失败')
  return await response.json()
}

/** 单件器材交接签字追踪。 */
export async function loadPieceTrail(toolingId: number): Promise<PieceTrail> {
  const response = await request(`${BASE}/pieces/${toolingId}/trail`)
  if (!response.ok) throw new Error('器材交接追踪读取失败')
  return await response.json()
}
