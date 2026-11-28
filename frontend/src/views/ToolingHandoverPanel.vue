<template>
  <section class="handover-panel" data-testid="tooling-handover-panel">
    <header class="handover-head">
      <div>
        <h3>工具成组收领回执（批量器材交接）</h3>
        <p class="page-desc">
          传习所凭回执逐件清点入场与归库；同一实物未实归前不能被第二组重复收领，
          每件已签收器材都有独立交接号与交接签字。
        </p>
      </div>
      <button class="btn" type="button" data-testid="handover-refresh" @click="reloadAll">
        刷新回执
      </button>
    </header>

    <div v-if="message" class="handover-message" :data-tone="messageTone" data-testid="handover-message">
      {{ message }}
    </div>

    <form class="handover-form" @submit.prevent="submitReceipt">
      <div class="form-grid">
        <label class="create-field">
          <span>领用请求号</span>
          <input v-model="form.request_no" data-testid="receipt-request-no" required placeholder="如 REQ-MORNING-1" />
        </label>
        <label class="create-field">
          <span>班组名称</span>
          <input v-model="form.group_name" data-testid="receipt-group" required placeholder="如 早班" />
        </label>
        <label class="create-field">
          <span>传习所 ID</span>
          <input v-model.number="form.workshop_id" data-testid="receipt-workshop" type="number" min="1" required />
        </label>
        <label class="create-field">
          <span>交接签字人</span>
          <input v-model="form.signer" data-testid="receipt-signer" required />
        </label>
        <label class="create-field inline-field">
          <input v-model="form.confirmed" data-testid="receipt-confirmed" type="checkbox" />
          <span>申请已确认（未确认只登记占用预留，不生成交接号）</span>
        </label>
      </div>

      <table class="data-table pick-table">
        <thead>
          <tr>
            <th>选入回执</th>
            <th>件号</th>
            <th>工具名称</th>
            <th>登记编号</th>
            <th>质量状态</th>
            <th>占用情况</th>
            <th>本次验收</th>
            <th>验收问题</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="tool in tools" :key="String(tool.id)" :data-testid="`pick-${tool.id}`">
            <td>
              <input v-model="pickedIds" :value="Number(tool.id)" type="checkbox" :data-testid="`pick-check-${tool.id}`" />
            </td>
            <td>{{ tool.id }}</td>
            <td>{{ tool['工具名称'] }}</td>
            <td>{{ tool['登记编号'] }}</td>
            <td>{{ tool['质量状态'] ?? '合格' }}</td>
            <td>
              <span :class="['occupancy', occupancyTone(String(tool['占用情况']))]">
                {{ tool['占用情况'] ?? '待领用' }}
              </span>
            </td>
            <td>
              <label class="inline-field">
                <input
                  :checked="qualityMap[Number(tool.id)] !== false"
                  :data-testid="`quality-${tool.id}`"
                  type="checkbox"
                  @change="toggleQuality(Number(tool.id), ($event.target as HTMLInputElement).checked)"
                />
                <span>验收通过</span>
              </label>
            </td>
            <td>
              <input
                v-model="issueMap[Number(tool.id)]"
                :data-testid="`issue-${tool.id}`"
                :disabled="qualityMap[Number(tool.id)] !== false"
                placeholder="如 刃口松动"
              />
            </td>
          </tr>
        </tbody>
      </table>

      <div class="page-actions">
        <button class="btn primary" type="submit" data-testid="submit-receipt" :disabled="submitting || !pickedIds.length">
          {{ submitting ? '提交中…' : '提交收领回执' }}
        </button>
      </div>
    </form>

    <div class="aux-grid">
      <form class="aux-card" @submit.prevent="submitLossReturn">
        <h4>损耗件归库</h4>
        <p class="page-desc">只调整该件质量状态与占用情况，同组其他器材不受影响。</p>
        <label class="create-field">
          <span>交接号（已签收器材）</span>
          <input v-model="lossForm.handover_no" data-testid="loss-handover-no" placeholder="如 JH-2026-0003" />
        </label>
        <label class="create-field">
          <span>或器材 ID（验收未过件）</span>
          <input v-model.number="lossForm.tooling_id" data-testid="loss-tooling-id" type="number" min="1" />
        </label>
        <label class="create-field">
          <span>归库质量状态</span>
          <input v-model="lossForm.quality_status" data-testid="loss-quality" />
        </label>
        <button class="btn" type="submit" data-testid="submit-loss">办理损耗归库</button>
      </form>

      <form class="aux-card" @submit.prevent="lookupTrail">
        <h4>单件器材交接签字追踪</h4>
        <p class="page-desc">接收记录追踪到每一件器材的交接签字。</p>
        <label class="create-field">
          <span>器材 ID</span>
          <input v-model.number="trailId" data-testid="trail-id" type="number" min="1" required />
        </label>
        <button class="btn" type="submit" data-testid="trail-query">查询交接记录</button>
        <div v-if="trail" class="trail-box" data-testid="trail-result">
          <p>
            {{ trail.工具.工具名称 }}（{{ trail.工具.登记编号 }}）：
            {{ trail.工具.占用情况 }} / {{ trail.工具.质量状态 }}
          </p>
          <ul>
            <li v-for="(line, idx) in trail.交接记录" :key="idx">
              {{ line.班组名称 }} · {{ line.交接结论 }} ·
              {{ line.交接号 || '无交接号' }} · 签字：{{ line.签字人 }}
            </li>
          </ul>
        </div>
      </form>
    </div>

    <h4>回执清单（传习所清点入场与归库）</h4>
    <table class="data-table">
      <thead>
        <tr>
          <th>领用请求号</th>
          <th>班组</th>
          <th>确认</th>
          <th>签收/预留/未过</th>
          <th>可否入场</th>
          <th>逐件交接明细</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="receipt in receipts" :key="String(receipt.id)" :data-testid="`receipt-${receipt.id}`">
          <td>{{ receipt.领用请求号 }}<span v-if="receipt.重复提交" class="repeat-tag">重复传回</span></td>
          <td>{{ receipt.班组名称 }}</td>
          <td>{{ receipt.是否确认 ? '已确认' : '未确认' }}</td>
          <td>{{ receipt.签收件数 }} / {{ receipt.预留件数 }} / {{ receipt.验收未过件数 }}</td>
          <td>
            <span :class="['enter-flag', receipt.可否入场 ? 'ok' : 'no']">
              {{ receipt.可否入场 ? '可入场' : '不可入场' }}
            </span>
          </td>
          <td>
            <ul class="line-list">
              <li v-for="(line, idx) in receipt.明细" :key="idx" :data-tone="conclusionTone(line.交接结论)">
                {{ line.工具名称 }}（件{{ line.工具ID }}）：{{ line.交接结论 }}
                <template v-if="line.交接号"> · {{ line.交接号 }}</template>
                · {{ line.质量状态 }} · {{ line.说明 }}
              </li>
            </ul>
          </td>
        </tr>
        <tr v-if="!receipts.length">
          <td colspan="6" class="empty-state">暂无交接回执，先在上方提交一张收领回执</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  listHandoverReceipts,
  loadPieceTrail,
  returnLossPiece,
  submitHandoverReceipt,
} from '@/api/tooling-handover'
import { listEntries } from '@/api/backend-service'
import {
  conclusionTone,
  type HandoverReceipt,
  type PieceTrail,
} from '@/domain/tooling'
import type { EntryRow } from '@/data/types'

const tools = ref<EntryRow[]>([])
const receipts = ref<HandoverReceipt[]>([])
const pickedIds = ref<number[]>([])
const qualityMap = reactive<Record<number, boolean>>({})
const issueMap = reactive<Record<number, string>>({})
const submitting = ref(false)
const message = ref('')
const messageTone = ref<'ok' | 'warn'>('ok')
const trail = ref<PieceTrail | null>(null)
const trailId = ref<number | null>(null)

const form = reactive({
  request_no: '',
  group_name: '',
  workshop_id: 1,
  confirmed: true,
  signer: '传习所值班员',
})

const lossForm = reactive({
  handover_no: '',
  tooling_id: undefined as number | undefined,
  quality_status: '损耗',
})

function occupancyTone(occupancy: string): string {
  if (occupancy === '使用中') return 'held'
  if (occupancy === '已预留') return 'reserved'
  if (occupancy === '已归库') return 'returned'
  return 'free'
}

function toggleQuality(id: number, passed: boolean) {
  qualityMap[id] = passed
}

function flash(text: string, tone: 'ok' | 'warn' = 'ok') {
  message.value = text
  messageTone.value = tone
}

async function loadTools() {
  const page = await listEntries('tooling', {})
  tools.value = page.items
  for (const tool of page.items) {
    const id = Number(tool.id)
    if (qualityMap[id] === undefined) qualityMap[id] = true
  }
}

async function loadReceipts() {
  const data = await listHandoverReceipts()
  receipts.value = data.items
}

async function reloadAll() {
  try {
    await Promise.all([loadTools(), loadReceipts()])
  } catch (error) {
    flash(error instanceof Error ? error.message : '交接数据读取失败', 'warn')
  }
}

async function submitReceipt() {
  if (!pickedIds.value.length) {
    flash('请至少勾选一件器材加入回执', 'warn')
    return
  }
  submitting.value = true
  try {
    const result = await submitHandoverReceipt({
      request_no: form.request_no,
      workshop_id: form.workshop_id,
      group_name: form.group_name,
      confirmed: form.confirmed,
      signer: form.signer,
      items: pickedIds.value.map((id) => ({
        tooling_id: id,
        quality_check: qualityMap[id] !== false,
        quality_issue: qualityMap[id] === false ? issueMap[id] || '刃口松动' : null,
      })),
    })
    flash(result.message, result.entry?.可否入场 ? 'ok' : 'warn')
    pickedIds.value = []
    await reloadAll()
  } catch (error) {
    flash(error instanceof Error ? error.message : '回执提交失败', 'warn')
  } finally {
    submitting.value = false
  }
}

async function submitLossReturn() {
  try {
    const result = await returnLossPiece({
      handover_no: lossForm.handover_no || undefined,
      tooling_id: lossForm.tooling_id,
      quality_status: lossForm.quality_status,
      signer: form.signer,
    })
    flash(result.message, 'ok')
    lossForm.handover_no = ''
    lossForm.tooling_id = undefined
    await reloadAll()
  } catch (error) {
    flash(error instanceof Error ? error.message : '损耗归库失败', 'warn')
  }
}

async function lookupTrail() {
  if (trailId.value == null) return
  try {
    trail.value = await loadPieceTrail(trailId.value)
  } catch (error) {
    flash(error instanceof Error ? error.message : '交接追踪查询失败', 'warn')
  }
}

onMounted(reloadAll)
</script>
