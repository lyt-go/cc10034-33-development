<template>
  <section class="page pilot-page" data-testid="pilot-deploy-page">
    <header class="page-head">
      <div>
        <h2>试点下发</h2>
        <p class="page-desc">
          先选择少量试点节点，后端分别校验试点与后续节点的梯度加密配置并生成试点放行单；
          梯度加密页确认实际启用版本后回写放行单，扩展前会再次核对每个目标的当前资格。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/gradient_encrypt" data-testid="goto-gradient">前往梯度加密确认版本</RouterLink>
        <button class="btn" type="button" data-testid="refresh-releases" @click="loadReleases()">刷新放行单</button>
        <button class="btn ghost" type="button" data-testid="reset-demo" @click="resetDemoState">重置演示数据</button>
      </div>
    </header>

    <form class="pilot-create card" data-testid="pilot-create-form" @submit.prevent="createRelease">
      <div class="form-grid">
        <label class="create-field">
          <span>策略分发 ID（可选）</span>
          <input v-model="form.policy_id" aria-label="策略分发ID" data-testid="policy-id" placeholder="例如 1 或 DEPL-0001" />
        </label>
        <label class="create-field">
          <span>试点节点（逗号分隔，至少一个）</span>
          <input v-model="pilotText" aria-label="试点节点" data-label-alias="pilotNodes" data-testid="pilot-nodes-input" placeholder="node-1,node-2" />
        </label>
        <label class="create-field">
          <span>后续 / 扩展节点（逗号分隔）</span>
          <input v-model="followText" aria-label="后续节点" data-label-alias="扩展节点" data-testid="follow-nodes-input" placeholder="node-3" />
        </label>
      </div>

      <div class="node-picker" data-testid="node-picker">
        <div v-for="node in nodeConfigs" :key="String(node.node_id)" class="node-choice">
          <strong>{{ node.name }}</strong>
          <code>{{ node.node_id }}</code>
          <span class="muted">{{ node.config_code }} · {{ node.status }} · 合格版本 {{ node.version }}</span>
          <div class="choice-buttons">
            <button type="button" class="link" :data-testid="`set-pilot-${node.node_id}`" @click="addNode('pilot', node.node_id)">设为试点</button>
            <button type="button" class="link" :data-testid="`set-follow-${node.node_id}`" @click="addNode('follow', node.node_id)">留待扩展</button>
          </div>
        </div>
      </div>

      <div class="page-actions">
        <button class="btn primary" type="submit" data-testid="generate-release" :disabled="submitting">
          {{ submitting ? '校验并生成中…' : '生成试点放行单' }}
        </button>
        <span v-if="message" class="inline-message" data-testid="create-message">{{ message }}</span>
      </div>
    </form>

    <div class="pilot-layout">
      <aside class="release-list card" data-testid="release-list">
        <h3>放行单</h3>
        <button
          v-for="item in releases"
          :key="String(item.id)"
          type="button"
          class="release-item"
          :class="{ active: release && release.id === item.id }"
          :data-testid="`release-option-${item.id}`"
          @click="selectRelease(item.id)"
        >
          <strong>{{ item.release_no }}</strong>
          <span>{{ item.status }}</span>
          <small>试点 {{ item.pilot_nodes?.length || 0 }} · 扩展 {{ item.follow_nodes?.length || 0 }}</small>
        </button>
        <p v-if="!releases.length" class="empty-state">暂无放行单</p>
      </aside>

      <article v-if="release" class="release-detail card" data-testid="release-detail" :data-release-id="release.id">
        <header class="release-head">
          <div>
            <h3 data-testid="release-no">试点放行单 {{ release.release_no }}</h3>
            <p class="muted">{{ release.status_text || release.status }}</p>
          </div>
          <div class="page-actions">
            <button class="btn" type="button" data-testid="refresh-eligibility" @click="refreshEligibility">复核扩展资格</button>
            <button class="btn primary" type="button" data-testid="expand-extension" @click="expand">提交扩展并扩大下发</button>
            <button class="btn" type="button" data-testid="retry-failed" @click="retry">重试失败节点</button>
          </div>
        </header>

        <div class="summary-grid">
          <div class="summary-item"><span>试点节点</span><strong>{{ release.pilot_nodes?.length || 0 }}</strong></div>
          <div class="summary-item"><span>试点当前通过</span><strong data-testid="pilot-passed-count">{{ release.pilot_passed_count }}</strong></div>
          <div class="summary-item"><span>扩展合格</span><strong data-testid="eligible-count">{{ release.eligible_nodes?.length || 0 }}</strong></div>
          <div class="summary-item"><span>失败节点</span><strong data-testid="failed-count">{{ release.failed_nodes?.length || 0 }}</strong></div>
          <div class="summary-item"><span>可重试范围</span><strong data-testid="retryable-count">{{ release.retryable_nodes?.length || 0 }}</strong></div>
        </div>

        <section class="validation-columns">
          <div data-testid="pilot-validation">
            <h4>试点配置校验</h4>
            <p>合格：<span data-testid="pilot-qualified">{{ (release.pilot_validation?.qualified_nodes || []).join('、') || '无' }}</span></p>
            <p>不合格：<span class="danger" data-testid="pilot-unqualified">{{ (release.pilot_validation?.unqualified_nodes || []).join('、') || '无' }}</span></p>
          </div>
          <div data-testid="follow-validation">
            <h4>后续节点配置校验</h4>
            <p>合格：<span data-testid="follow-qualified">{{ (release.follow_validation?.qualified_nodes || []).join('、') || '无' }}</span></p>
            <p>不合格：<span class="danger" data-testid="follow-unqualified">{{ (release.follow_validation?.unqualified_nodes || []).join('、') || '无' }}</span></p>
          </div>
        </section>

        <div class="table-wrap">
          <table class="data-table target-table" data-testid="target-table">
            <thead>
              <tr>
                <th>目标节点</th>
                <th>分组</th>
                <th>当前配置资格</th>
                <th>配置/状态</th>
                <th>实际使用版本</th>
                <th>确认/启用</th>
                <th>扩展资格</th>
                <th>重试</th>
                <th>原因</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="target in release.targets || []"
                :key="target.node"
                :data-testid="`target-row-${target.node}`"
                :data-node="target.node"
                :data-eligible="String(Boolean(target.eligible))"
                :data-confirmed="String(Boolean(target.confirmed))"
              >
                <td><strong>{{ target.name }}</strong><br /><code>{{ target.node }}</code></td>
                <td>{{ target.phase === 'pilot' ? '试点' : '扩展' }}</td>
                <td :class="target.current_qualified ? 'ok-text' : 'danger'">
                  {{ target.current_qualified ? '合格' : '不合格' }}
                </td>
                <td>{{ target.config_code || '—' }}<br /><small>{{ target.config_status || '—' }}</small></td>
                <td data-testid="actual-version-cell">{{ target.actual_version || target.enabled_version || '未回写' }}</td>
                <td>
                  <span :data-testid="`confirmed-${target.node}`">{{ target.confirmed ? '已确认' : '未确认' }}</span>
                  <small v-if="target.enable_count">；启用次数 {{ target.enable_count }}</small>
                </td>
                <td :class="target.eligible ? 'ok-text' : 'danger'" data-testid="target-eligibility">
                  {{ target.dispatched ? '已下发' : target.eligible ? '可扩展' : '不可扩展' }}
                </td>
                <td>{{ target.retryable ? '可重试' : '—' }}</td>
                <td class="reason-cell">{{ target.reason || target.status_text || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <section class="result-lists">
          <p data-testid="extension-eligibility">
            <strong>扩展资格：</strong>
            可扩展 [{{ (release.eligible_nodes || []).join(', ') || '无' }}]；
            暂不合格 [{{ (release.ineligible_nodes || []).join(', ') || '无' }}]
          </p>
          <p data-testid="failed-nodes"><strong>失败节点：</strong>{{ (release.failed_nodes || []).join(', ') || '无' }}</p>
          <p data-testid="retryable-nodes"><strong>可重试范围：</strong>{{ (release.retryable_nodes || []).join(', ') || '无' }}</p>
          <p data-testid="skipped-confirmed"><strong>重试跳过的已确认节点：</strong>{{ (release.skipped_confirmed_nodes || []).join(', ') || '无' }}</p>
          <p v-if="actionMessage" class="inline-message" data-testid="action-message">{{ actionMessage }}</p>
        </section>
      </article>

      <div v-else class="card empty-detail" data-testid="empty-release">
        <p>生成或选择一张试点放行单后，可在此核对每个目标的资格、实际版本、失败节点和重试范围。</p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  createPilotRelease,
  expandPilotRelease,
  listPilotNodes,
  listPilotReleases,
  pilotEligibility,
  resetPilotState,
  retryPilotRelease,
} from '@/api/backend-service'

type AnyRecord = Record<string, any>

const route = useRoute()
const nodeConfigs = ref<AnyRecord[]>([])
const releases = ref<AnyRecord[]>([])
const release = ref<AnyRecord | null>(null)
const pilotText = ref('node-1,node-2')
const followText = ref('node-3')
const message = ref('')
const actionMessage = ref('')
const submitting = ref(false)
const form = ref<{ policy_id: string }>({ policy_id: '' })

const pilotNodes = computed(() => pilotText.value.split(/[,，\n]/).map((x) => x.trim()).filter(Boolean))
const followNodes = computed(() => followText.value.split(/[,，\n]/).map((x) => x.trim()).filter(Boolean))

function addNode(kind: 'pilot' | 'follow', nodeId: string | number) {
  const value = String(nodeId)
  if (kind === 'pilot') {
    const nodes = new Set(pilotNodes.value)
    nodes.add(value)
    pilotText.value = [...nodes].join(',')
    followText.value = followNodes.value.filter((node) => node !== value).join(',')
  } else {
    const nodes = new Set(followNodes.value)
    nodes.add(value)
    followText.value = [...nodes].join(',')
    pilotText.value = pilotNodes.value.filter((node) => node !== value).join(',')
  }
}

async function loadNodes() {
  try {
    const data = await listPilotNodes()
    nodeConfigs.value = data.items || []
  } catch (error) {
    message.value = error instanceof Error ? error.message : '节点配置读取失败'
  }
}

async function resetDemoState() {
  await resetPilotState()
  release.value = null
  actionMessage.value = '试点演示数据已重置'
  await loadNodes()
  await loadReleases()
}

async function loadReleases(selectId?: string | number) {
  try {
    const data = await listPilotReleases()
    releases.value = data.items || []
    const queryId = selectId ?? route.query.release
    if (queryId) {
      await selectRelease(String(queryId))
    } else if (!release.value && releases.value.length) {
      release.value = releases.value[releases.value.length - 1]
    } else if (release.value) {
      const fresh = releases.value.find((item) => item.id === release.value?.id)
      if (fresh) release.value = fresh
    }
  } catch (error) {
    actionMessage.value = error instanceof Error ? error.message : '放行单读取失败'
  }
}

async function selectRelease(id: string | number) {
  const data = await pilotEligibility(id)
  release.value = data.release || data
  actionMessage.value = data.message || ''
}

async function createRelease() {
  submitting.value = true
  message.value = ''
  try {
    const result = await createPilotRelease({
      policy_id: form.value.policy_id || undefined,
      pilot_nodes: pilotNodes.value,
      follow_nodes: followNodes.value,
    })
    message.value = result.message || ''
    if (!result.ok) throw new Error(result.message || '生成失败')
    release.value = result.release || result
    await loadReleases(result.id)
  } catch (error) {
    message.value = error instanceof Error ? error.message : '生成试点放行单失败'
  } finally {
    submitting.value = false
  }
}

async function refreshEligibility() {
  if (!release.value) return
  const result = await pilotEligibility(release.value.id)
  release.value = result.release || result
  actionMessage.value = '已按最新配置状态复核扩展资格'
}

async function expand() {
  if (!release.value) return
  const releaseId = release.value.id
  try {
    const result = await expandPilotRelease(releaseId, {})
    release.value = result.release || result
    actionMessage.value = result.message || ''
    await loadReleases(releaseId)
  } catch (error) {
    actionMessage.value = error instanceof Error ? error.message : '扩大下发失败'
  }
}

async function retry() {
  if (!release.value) return
  const releaseId = release.value.id
  try {
    const result = await retryPilotRelease(releaseId, {})
    release.value = result.release || result
    actionMessage.value = result.message || ''
    await loadReleases(releaseId)
  } catch (error) {
    actionMessage.value = error instanceof Error ? error.message : '重试失败'
  }
}

onMounted(async () => {
  await Promise.all([loadNodes(), loadReleases()])
})
</script>

<style scoped>
.pilot-page { display: flex; flex-direction: column; gap: 16px; }
.card { background: var(--panel, #fff); border: 1px solid var(--border, #e5e7eb); border-radius: 14px; padding: 18px; }
.form-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.node-picker { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }
.node-choice { display: flex; flex-direction: column; gap: 6px; padding: 12px; border: 1px solid #e5e7eb; border-radius: 10px; }
.choice-buttons { display: flex; gap: 12px; }
.pilot-layout { display: grid; grid-template-columns: 280px minmax(0, 1fr); gap: 16px; align-items: start; }
.release-list { display: flex; flex-direction: column; gap: 10px; }
.release-item { display: flex; flex-direction: column; gap: 4px; width: 100%; text-align: left; padding: 10px; border: 1px solid #e5e7eb; border-radius: 10px; background: #fff; cursor: pointer; }
.release-item.active { border-color: #2563eb; box-shadow: 0 0 0 2px rgba(37, 99, 235, .12); }
.release-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.release-head .page-actions { flex-wrap: wrap; justify-content: flex-end; }
.summary-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin: 16px 0; }
.summary-item { padding: 12px; border-radius: 10px; background: #f8fafc; display: flex; flex-direction: column; gap: 4px; }
.summary-item strong { font-size: 22px; }
.validation-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 14px; }
.validation-columns > div { padding: 12px; border-radius: 10px; background: #f8fafc; }
.table-wrap { overflow-x: auto; }
.target-table { min-width: 980px; }
.reason-cell { max-width: 260px; }
.result-lists p { margin: 8px 0; line-height: 1.6; }
.inline-message { color: #1d4ed8; }
.ok-text { color: #15803d; font-weight: 600; }
.danger { color: #b91c1c; font-weight: 600; }
.muted { color: #64748b; font-size: 12px; }
.empty-detail { color: #64748b; }
@media (max-width: 1100px) {
  .form-grid, .node-picker, .summary-grid, .validation-columns, .pilot-layout { grid-template-columns: 1fr; }
}
</style>
