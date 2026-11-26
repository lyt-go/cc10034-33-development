<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <section v-if="meta.key === 'deploy_policy'" class="pilot-entry-panel" data-testid="deploy-pilot-entry">
      <RouterLink class="btn primary" to="/pilot_deploy" data-testid="open-pilot-page">打开灰度试点工作台</RouterLink>
      <span>先生成试点放行单，观察节点实际启用版本，再按后端复核结果扩大下发。</span>
    </section>

    <section v-if="meta.key === 'gradient_encrypt'" class="pilot-confirm-panel" data-testid="gradient-pilot-panel">
      <div class="panel-head">
        <h3>实际启用版本确认与试点回写</h3>
        <RouterLink class="link" to="/pilot_deploy" data-testid="back-to-pilot">查看试点放行单</RouterLink>
      </div>

      <form class="manual-confirm-form" data-testid="manual-confirm-form" @submit.prevent="submitManualConfirm">
        <label>
          <span>放行单 ID/编号</span>
          <input v-model="manualConfirm.release_id" aria-label="放行单" data-testid="confirm-release-id" placeholder="PLT-0001 或数字 ID" />
        </label>
        <label>
          <span>试点节点</span>
          <input v-model="manualConfirm.node" aria-label="试点节点" data-testid="confirm-node" placeholder="node-1" />
        </label>
        <label>
          <span>实际启用版本</span>
          <input v-model="manualConfirm.actual_version" aria-label="实际启用版本" data-testid="actual-version-input" placeholder="v2.4.1" />
        </label>
        <button class="btn primary" type="submit" data-testid="confirm-actual-version" :disabled="confirming">
          {{ confirming ? '回写中…' : '确认实际启用版本' }}
        </button>
      </form>

      <div v-if="pilotConfirmItems.length" class="confirm-list" data-testid="pilot-confirm-list">
        <div
          v-for="item in pilotConfirmItems"
          :key="`${item.release.id}-${item.target.node}`"
          class="confirm-item"
          :data-testid="`pilot-confirm-${item.target.node}`"
          :data-confirmed="String(Boolean(item.target.confirmed))"
        >
          <div class="confirm-meta">
            <strong>{{ item.release.release_no }} / {{ item.target.name }}（{{ item.target.node }}）</strong>
            <span>{{ item.target.config_code }} · 当前配置状态：{{ item.target.config_status || '未知' }}</span>
            <span>
              实际启用版本：
              <em :data-testid="`writeback-version-${item.target.node}`">{{ item.target.actual_version || '尚未回写' }}</em>
              <strong v-if="item.target.actual_version" class="ok-text" :data-testid="`writeback-ok-${item.target.node}`">已回写</strong>
              <template v-if="item.target.enable_count"> · 启用次数 {{ item.target.enable_count }}</template>
            </span>
          </div>
          <input
            v-model="versionDrafts[versionKey(item)]"
            :data-testid="`version-input-${item.target.node}`"
            :aria-label="`实际启用版本-${item.target.node}`"
            :placeholder="item.target.expected_version || '输入节点上实际启用的版本'"
          />
          <button
            class="btn primary"
            type="button"
            :data-testid="`confirm-version-${item.target.node}`"
            :disabled="confirming"
            @click="confirmItem(item)"
          >
            确认实际启用版本
          </button>
          <button
            class="btn ghost"
            type="button"
            :data-testid="`disable-config-${item.target.node}`"
            :disabled="!item.target.config_id || item.target.config_status === '已停用'"
            @click="setItemConfigStatus(item, '停用配置')"
          >
            停用配置
          </button>
          <button
            class="btn"
            type="button"
            :data-testid="`enable-config-${item.target.node}`"
            :disabled="!item.target.config_id || item.target.config_status !== '已停用'"
            @click="setItemConfigStatus(item, '启用配置')"
          >
            启用配置
          </button>
        </div>
      </div>
      <p v-else class="muted">暂无试点放行单；可先到「试点下发」页选择两个试点节点和一个扩展节点。</p>
      <p v-if="pilotMessage" :class="pilotOk ? 'ok-text' : 'error-text'" data-testid="gradient-pilot-message">{{ pilotMessage }}</p>
    </section>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  confirmGradientActualVersion,
  createEntry,
  downloadEntries,
  listEntries,
  listPilotReleases,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const route = useRoute()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const pilotReleases = ref<Record<string, any>[]>([])
const pilotMessage = ref('')
const pilotOk = ref(true)
const confirming = ref(false)
const versionDrafts = reactive<Record<string, string>>({})
const manualConfirm = reactive<{ release_id: string; node: string; actual_version: string }>({
  release_id: '',
  node: '',
  actual_version: '',
})
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

type PilotConfirmItem = { release: Record<string, any>; target: Record<string, any> }

const pilotConfirmItems = computed<PilotConfirmItem[]>(() => {
  if (meta.key !== 'gradient_encrypt') return []
  // 梯度加密页默认处理最近一张放行单，避免多张单出现重复节点按钮；历史单可用手动表单按 ID 回写。
  const activeRelease = pilotReleases.value[pilotReleases.value.length - 1]
  if (!activeRelease) return []
  const items: PilotConfirmItem[] = []
  for (const target of activeRelease.pilot_results || []) {
    items.push({ release: activeRelease, target })
  }
  return items
})

function versionKey(item: PilotConfirmItem): string {
  return `${item.release.id}:${item.target.node}`
}

async function loadPilotReleases() {
  if (meta.key !== 'gradient_encrypt') return
  try {
    const data = await listPilotReleases()
    pilotReleases.value = data.items || []
    for (const item of pilotConfirmItems.value) {
      const key = versionKey(item)
      if (!versionDrafts[key]) {
        versionDrafts[key] = String(item.target.actual_version || item.target.expected_version || '')
      }
    }
    if (!manualConfirm.release_id && route.query.release) {
      manualConfirm.release_id = String(route.query.release)
    }
    if (!manualConfirm.node && route.query.node) manualConfirm.node = String(route.query.node)
  } catch {
    // 梯度加密主表仍可独立使用；试点面板读取失败不阻断页面。
  }
}

async function confirmItem(item: PilotConfirmItem) {
  const key = versionKey(item)
  const actualVersion = versionDrafts[key] || item.target.expected_version
  confirming.value = true
  pilotMessage.value = ''
  try {
    const result = await confirmGradientActualVersion({
      release_id: item.release.id,
      node: item.target.node,
      actual_version: actualVersion,
    })
    pilotOk.value = Boolean(result.ok)
    pilotMessage.value = result.message || (result.ok ? '实际启用版本已回写' : '确认失败')
    await Promise.all([loadPilotReleases(), reload()])
  } catch (error) {
    pilotOk.value = false
    pilotMessage.value = error instanceof Error ? error.message : '确认实际启用版本失败'
  } finally {
    confirming.value = false
  }
}

async function setItemConfigStatus(item: PilotConfirmItem, action: '停用配置' | '启用配置') {
  if (!item.target.config_id) return
  pilotMessage.value = ''
  try {
    const result = await applyAction('gradient_encrypt', Number(item.target.config_id), action)
    pilotOk.value = Boolean(result.ok)
    pilotMessage.value = result.message || `配置已${action === '停用配置' ? '停用' : '启用'}`
    await Promise.all([loadPilotReleases(), reload()])
  } catch (error) {
    pilotOk.value = false
    pilotMessage.value = error instanceof Error ? error.message : `${action}失败`
  }
}

async function submitManualConfirm() {
  confirming.value = true
  pilotMessage.value = ''
  try {
    const result = await confirmGradientActualVersion({ ...manualConfirm })
    pilotOk.value = Boolean(result.ok)
    pilotMessage.value = result.message || ''
    if (!result.ok) throw new Error(result.message || '确认失败')
    await Promise.all([loadPilotReleases(), reload()])
  } catch (error) {
    pilotOk.value = false
    pilotMessage.value = error instanceof Error ? error.message : '确认实际启用版本失败'
  } finally {
    confirming.value = false
  }
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
    if (meta.key === 'gradient_encrypt') await loadPilotReleases()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(() => {
  void reload()
  void loadPilotReleases()
})
</script>

<style scoped>
.pilot-entry-panel,
.pilot-confirm-panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  margin: 12px 0;
}
.pilot-entry-panel { display: flex; align-items: center; gap: 14px; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.panel-head h3 { margin: 0; font-size: 16px; }
.manual-confirm-form { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)) auto; gap: 10px; align-items: end; margin: 12px 0; }
.manual-confirm-form label { font-size: 12px; color: var(--muted); display: flex; flex-direction: column; gap: 4px; }
.manual-confirm-form input,
.confirm-item input { border: 1px solid var(--border); border-radius: 6px; padding: 7px 9px; }
.confirm-list { display: flex; flex-direction: column; gap: 10px; }
.confirm-item { display: grid; grid-template-columns: minmax(220px, 1fr) minmax(150px, 210px) auto auto auto; gap: 8px; align-items: center; padding: 10px; border: 1px solid var(--border); border-radius: 8px; }
.confirm-meta { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.muted { color: var(--muted); font-size: 13px; }
.ok-text { color: #15803d; }
.error-text { color: #b42318; }
@media (max-width: 1000px) {
  .manual-confirm-form,
  .confirm-item { grid-template-columns: 1fr; }
}
</style>
