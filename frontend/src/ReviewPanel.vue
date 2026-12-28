<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import ReportInsights from './ReportInsights.vue'
import ExcerptDialog from './ExcerptDialog.vue'
import TaskCenter from './TaskCenter.vue'
import { pages, type View } from './workspace'
import { matchChecks, versionChanges } from './workspace'
import DecisionForm from './DecisionForm.vue'
import { upload, kinds, statuses, position, type Book } from './api'
import * as api from './reviews'
import type { Review, Check, Detail, Outcome } from './reviews'
import Icon from './Icon.vue'

const props = defineProps<{ pid: string; books: Book[]; page: View }>()
const excerpt = ref<InstanceType<typeof ExcerptDialog>>()
const history = ref<Review[]>([])
const current = ref<Review>()
const checks = ref<Check[]>([])
const active = ref<Check>()
const emit = defineEmits<{ refresh: [book: string, version: string]; navigate: [page: View] }>()
const latest = ref<Detail>()
const prior = ref<Detail>()
const base = ref<Review>()
const parent = computed(() => history.value.find((r) => r.id === current.value?.baseline_id))
const change = ref<api.Change>()
const original = (id: string) => base.value?.inputs.find((i) => i.document_id === id)
function versionStatus(id: string) {
  const old = original(id)
  const next = selected.value[id]
  if (!old) return next ? '新增' : '未选'
  return 'V' + old.version_no + ' · ' + (!next ? '移除' : old.version_id === next ? '沿用' : '替换')
}
async function revise(book: Book, event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || busy.value) return
  input.value = ''
  busy.value = true
  error.value = ''
  try {
    const form = new FormData()
    form.append('file', file)
    const result = await upload(props.pid, form, book.id)
    selected.value[book.id] = result.version
    emit('refresh', book.id, result.version)
  } catch (e) {
    error.value = msg(e)
  } finally {
    busy.value = false
  }
}
const selected = ref<Record<string, string>>({})
const tender = ref('')
const categories = ref(Object.keys(api.categoryNames))
const accept = ref(false)
const loading = ref(true)
const busy = ref(false)
const reading = ref(false)
const error = ref('')
const dialog = ref<HTMLDialogElement>()
const filter = ref<Outcome | 'all'>('all')
const tenders = computed(() => props.books.filter((b) => b.kind === 'tender'))
const bids = computed(() => props.books.filter((b) => b.kind !== 'tender'))
const body = computed(() => ({
  tender_version_id: tender.value,
  bid_version_ids: Object.values(selected.value).filter(Boolean),
  categories: categories.value,
  accept_partial: accept.value,
}))
const partial = computed(() =>
  props.books.some((b) =>
    b.versions.some(
      (v) =>
        v.parse_status === 'partial' &&
        [tender.value, ...body.value.bid_version_ids].includes(v.version_id),
    ),
  ),
)
const valid = computed(
  () =>
    !!tender.value &&
    body.value.bid_version_ids.length &&
    body.value.bid_version_ids.every((id) =>
      bids.value.some((b) =>
        b.versions.some(
          (v) => v.version_id === id && ['ready', 'partial'].includes(v.parse_status),
        ),
      ),
    ) &&
    categories.value.length &&
    (!partial.value || accept.value),
)
const pending = computed(
  () => current.value && ['queued', 'running'].includes(current.value.status),
)
const group = ref('')
const query = ref('')
const risk = ref<api.Risk | ''>('')
const visible = computed(() =>
  matchChecks(checks.value, {
    query: query.value,
    risk: risk.value,
    group: group.value,
    change: change.value,
    filter: filter.value,
  }),
)
const comparing = computed(() => props.page === 'recheck')
const versionDiff = computed(() =>
  current.value && parent.value ? versionChanges(parent.value.inputs, current.value.inputs) : [],
)
const detailPane = ref<HTMLElement>()
function resetFilters() {
  group.value = ''
  query.value = ''
  risk.value = ''
  pickFilter('all')
}
function drill(category: string, level: api.Risk | '' = '') {
  group.value = category
  risk.value = level
  query.value = ''
  pickFilter('all')
}
function selectCheck(c: Check) {
  void inspect(c)
  if (window.matchMedia('(max-width:730px)').matches)
    void nextTick(() => detailPane.value?.scrollIntoView({ block: 'start' }))
}
function refreshResults() {
  if (!visible.value.some((c) => c.id === active.value?.id)) {
    if (visible.value[0]) void inspect(visible.value[0])
    else active.value = undefined
  }
}
const label = (r: Review) =>
  (r.mode === 'recheck' ? '复核 · ' : '首审 · ') +
  new Date(r.created_at).toLocaleString('zh-CN', { hour12: false }) +
  ' · ' +
  api.states[r.status]
let timer: number | undefined
let turn = 0
let previous = '',
  key = ''
function msg(e: unknown) {
  return e instanceof Error ? e.message : '加载失败，请重试'
}
function open(r?: Review) {
  base.value = r
  categories.value = r ? [...r.categories] : Object.keys(api.categoryNames)
  selected.value = {}
  tender.value =
    tenders.value.filter((b) => ['ready', 'partial'].includes(b.versions[0]!.parse_status))[0]
      ?.versions[0]?.version_id || ''
  for (const b of bids.value) {
    const v = b.versions[0]!
    selected.value[b.id] = v.parse_status === 'ready' ? v.version_id : ''
  }
  if (r) {
    tender.value = r.tender_version_id
    for (const b of bids.value) selected.value[b.id] = original(b.id)?.version_id || ''
  }
  accept.value = false
  error.value = ''
  dialog.value?.showModal()
}
async function inspect(c: Check, keepDraft = false) {
  active.value = c
  if (!keepDraft) latest.value = undefined
  prior.value = undefined
  reading.value = true
  error.value = ''
  try {
    const baseline = current.value?.baseline_id
    const [data, old] = await Promise.all([
      api.detail(props.pid, c.review_id, c.id),
      baseline && c.previous_check_id
        ? api.detail(props.pid, baseline, c.previous_check_id)
        : undefined,
    ])
    if (active.value?.id === c.id) {
      latest.value = data
      prior.value = old
    }
  } catch (e) {
    if (active.value?.id === c.id) error.value = msg(e)
  } finally {
    if (active.value?.id === c.id) reading.value = false
  }
}
function pickFilter(value: Outcome | 'all', delta?: api.Change) {
  change.value = delta
  filter.value = value
  refreshResults()
}
async function show(r: Review) {
  const token = ++turn
  clearTimeout(timer)
  active.value = undefined
  latest.value = undefined
  prior.value = undefined
  checks.value = []
  error.value = ''
  group.value = ''
  query.value = ''
  risk.value = ''
  filter.value = 'all'
  change.value = undefined
  current.value = r
  if (props.page === 'hub') {
    monitor()
    return
  }
  if (pending.value) {
    timer = window.setTimeout(async () => {
      try {
        const t = await api.task(props.pid, r.id)
        if (token !== turn) return
        history.value = history.value.map((x) => (x.id === t.id ? t : x))
        await show(t)
      } catch (e) {
        if (token === turn) error.value = msg(e)
      }
    }, 2000)
  } else if (r.status !== 'failed') {
    try {
      const items = await api.checks(props.pid, r.id)
      if (token !== turn) return
      checks.value = items
      pickFilter('all')
    } catch (e) {
      if (token === turn) error.value = msg(e)
    }
  }
}
function monitor() {
  clearTimeout(timer)
  const token = turn
  const running = history.value.filter((r) => ['queued', 'running'].includes(r.status))
  if (!running.length) return
  timer = window.setTimeout(async () => {
    try {
      const updates = await Promise.all(running.map((r) => api.task(props.pid, r.id)))
      if (token !== turn) return
      history.value = history.value.map((r) => updates.find((t) => t.id === r.id) ?? r)
      current.value = history.value.find((r) => r.id === current.value?.id)
      monitor()
    } catch (e) {
      if (token === turn) error.value = msg(e)
    }
  }, 2000)
}
function preferred() {
  if (comparing.value)
    return (
      history.value.find((r) => r.mode === 'recheck') ??
      history.value.find((r) => ['completed', 'partial'].includes(r.status)) ??
      history.value[0]
    )
  return history.value[0]
}
function viewTask(r: Review) {
  current.value = r
  emit('navigate', r.mode === 'recheck' ? 'recheck' : 'report')
}
watch(
  () => props.page,
  async (next, old) => {
    if (loading.value) return
    const target =
      next === 'recheck' && (old !== 'hub' || current.value?.mode !== 'recheck')
        ? preferred()
        : (current.value ?? preferred())
    if (target) await show(target)
  },
)
async function load() {
  loading.value = true
  error.value = ''
  try {
    history.value = await api.history(props.pid)
    const target = history.value.find((r) => r.id === current.value?.id) || preferred()
    if (target) await show(target)
  } catch (e) {
    error.value = msg(e)
  } finally {
    loading.value = false
  }
}
async function submit(retry?: string) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  const signature = retry || JSON.stringify([base.value?.id, body.value])
  if (previous !== signature) {
    previous = signature
    key = crypto.randomUUID()
  }
  try {
    const r = await api.start(props.pid, body.value, key, retry, base.value?.id)
    previous = ''
    dialog.value?.close()
    history.value = [r, ...history.value.filter((t) => t.id !== r.id)]
    const dest = r.mode === 'recheck' ? 'recheck' : 'report'
    if (props.page === dest) await show(r)
    else viewTask(r)
  } catch (e) {
    error.value = msg(e)
  } finally {
    busy.value = false
  }
}
onMounted(load)
onUnmounted(() => {
  turn++
  clearTimeout(timer)
})
</script>

<template>
  <div class="review">
    <div class="heading">
      <div>
        <h1>{{ pages[page].title }}</h1>
        <p>{{ pages[page].intro }}</p>
      </div>
      <button v-if="page === 'hub'" class="primary" :disabled="busy || loading" @click="open()">
        <Icon name="plus" />新建质检
      </button>
    </div>
    <div v-if="error" class="error" role="alert">
      {{ error }} <button @click="load">重新加载</button>
    </div>
    <div v-if="loading" class="surface blank">加载中…</div>
    <TaskCenter
      v-else-if="page === 'hub'"
      :books="books"
      :tasks="history"
      @view="viewTask"
      @desk="emit('navigate', 'desk')"
      @revise="open"
      @start="open()"
    />
    <div v-else-if="!current" class="surface blank">
      <Icon name="stack" />
      <h2>{{ comparing ? '先完成一轮质检' : '还没有风险报告' }}</h2>
      <p>请准备一份招标文件及至少一份投标分册。任务创建后，本轮文件版本将固定。</p>
      <button class="primary" @click="emit('navigate', 'hub')">进入质检中心</button>
    </div>
    <template v-else>
      <section
        v-if="comparing && !current.baseline_id && !pending && current.status !== 'failed'"
        class="surface baseline"
      >
        <Icon name="compare" />
        <div>
          <h2>选择下方任务作为复核基线</h2>
          <p>上传修订分册，保留原招标版本和检查范围。</p>
        </div>
        <button class="primary" @click="open(current)">发起复核<Icon name="arrow" /></button>
      </section>
      <section class="surface overview">
        <div class="bar">
          <label
            >任务记录
            <select
              aria-label="任务记录"
              :value="current.id"
              @change="
                show(history.find((r) => r.id === ($event.target as HTMLSelectElement).value)!)
              "
            >
              <option v-for="r in history" :key="r.id" :value="r.id">{{ label(r) }}</option>
            </select>
          </label>
          <div v-if="!pending && current.status !== 'failed'" class="bar" title="导出本轮全部检查项，不受清单筛选影响">
            <a
              class="outline"
              :href="'/api/projects/' + pid + '/reviews/' + current.id + '/report/export'"
              download
              ><Icon name="download" />导出报告 · HTML</a
            >
            <a class="outline" download
              :href="'/api/projects/' + pid + '/reviews/' + current.id + '/report/export?format=csv'">
              <Icon name="download" />整改清单 · CSV
            </a>
            <button
              v-if="!comparing || current.baseline_id"
              class="primary"
              :disabled="busy"
              @click="open(current)"
            >
              <Icon name="compare" />{{ comparing ? '再次复核' : '整改复核' }}
            </button>
          </div>
          <button
            v-if="current.status === 'partial' || current.status === 'failed'"
            class="outline"
            :disabled="busy"
            @click="submit(current.id)"
          >
            按原输入重试
          </button>
        </div>
        <button v-if="parent" class="link" @click="show(parent)">
          上一轮 · {{ label(parent) }}
        </button>
        <div v-if="parent" class="compare-grid">
          <div v-for="v in versionDiff" :key="v.id" :class="{ changed: v.status !== '沿用' }">
            <span class="cut" :title="v.label">{{ v.label }}</span><b
              >{{ v.before }} → {{ v.after }}</b
            ><em>{{ v.status }}</em>
          </div>
        </div>
        <div v-else class="chips">
          <span v-for="i in current.inputs" :key="i.version_id"
            ><Icon name="doc" />{{ i.label }} · V{{ i.version_no }}</span
          >
        </div>
        <p v-if="current.gaps.length" class="gaps">
          存在 {{ current.gaps.length }} 处解析缺口，报告仅覆盖可读取内容。
        </p>
        <small v-for="(gap, n) in current.gaps" :key="n"
          >{{ current.inputs.find((i) => i.version_id === gap.version_id)?.label }}
          {{ gap.page ? '第 ' + gap.page + ' 页' : '' }} · {{ gap.reason }}</small
        >
        <p v-if="current.error_code" class="error">
          {{ api.errors[current.error_code] || '执行异常，请检查服务后重试。' }}
        </p>
        <div v-if="pending" class="progress" role="status">
          <span
            >{{ api.stages[current.stage] }} ·
            {{
              current.total_checks
                ? current.processed_checks + ' / ' + current.total_checks + ' 项'
                : '等待生成清单'
            }}</span
          >
          <ol class="stages">
            <li
              v-for="(name, k, i) in api.stages"
              :key="k"
              :class="{
                done: i < Object.keys(api.stages).indexOf(current.stage),
                here: k === current.stage,
              }"
            >
              <i>{{ i + 1 }}</i>{{ name }}
            </li>
          </ol>
          <progress
            :value="current.total_checks ? current.processed_checks : undefined"
            :max="current.total_checks || 1"
          />
        </div>
        <ReportInsights v-else-if="current.status !== 'failed'" :task="current" :baseline="parent"
          :group="group" :risk="risk" @category="drill($event)" @level="drill('', $event)" />
        <div v-if="!pending && current.status !== 'failed'" class="metrics">
          <button :class="{ on: filter === 'all' && !change && !risk && !query && !group }" @click="resetFilters">
            全部检查 <b>{{ current.total_checks }}</b>
            <span v-if="parent">上轮 {{ parent.total_checks }}</span>
          </button>
          <button
            v-for="(text, k) in api.labels"
            :key="k"
            :class="[k, { on: filter === k }]"
            @click="pickFilter(k)"
          >
            {{ text }} <b>{{ current.outcomes[k] }}</b>
            <span v-if="parent">上轮 {{ parent.outcomes[k] }} · {{
              current.outcomes[k] > parent.outcomes[k] ? '+' : ''
            }}{{ current.outcomes[k] - parent.outcomes[k] }}</span>
          </button>
        </div>
        <div
          v-if="current.baseline_id && !pending && current.status !== 'failed'"
          class="bar deltas"
        >
          <b>整改变化</b>
          <button
            v-for="(text, k) in api.changes"
            :key="k"
            :aria-pressed="change === k"
            @click="pickFilter('all', change === k ? undefined : k)"
          >
            {{ text }} <b>{{ current.changes[k] }}</b>
          </button>
        </div>
      </section>
      <div v-if="!pending && current.status !== 'failed'" class="results">
        <section class="surface checklist">
          <h2 aria-live="polite">
            检查清单 <small>{{ visible.length }} / {{ checks.length }}</small>
          </h2>
          <label class="find"
            ><Icon name="search" /><input
              v-model="query"
              type="search"
              placeholder="搜索检查项或原因"
              aria-label="搜索检查项或原因"
              @input="refreshResults"
          /></label>
          <select
            class="group"
            v-model="group"
            aria-label="筛选检查类别"
            @change="pickFilter('all')"
          >
            <option value="">全部类别</option>
            <option v-for="k in current.categories" :key="k" :value="k">
              {{ api.categoryNames[k] }} · {{ checks.filter((c) => c.category === k).length }}
            </option>
          </select>
          <div class="risk-tools">
            <select v-model="risk" aria-label="风险等级" @change="refreshResults">
              <option value="">全部等级</option>
              <option v-for="(name,k) in api.riskNames" :key="k" :value="k">{{ name }}</option>
            </select>
            <button @click="resetFilters">清除筛选</button>
          </div>
          <small v-if="current.categories.some((k) => !checks.some((c) => c.category === k))"
            >未单列检查项的类别包括{{
              current.categories
                .filter((k) => !checks.some((c) => c.category === k))
                .map((k) => api.categoryNames[k])
                .join('、')
            }}。同一要求可能合并检查。</small
          >
          <button
            v-for="c in visible"
            :key="c.id"
            :class="['item', { selected: active?.id === c.id }]"
            @click="selectCheck(c)"
            :aria-pressed="active?.id === c.id"
          >
            <span
              ><i v-if="c.severity" class="severe" :class="c.severity">{{ api.riskNames[c.severity][0] }}</i>{{ c.subject
              }}<small
                >{{ api.categoryNames[c.category] }}
                <strong v-if="c.change"> · {{ api.changes[c.change] }}</strong></small
              ></span
            >
            <b :class="c.outcome">{{ api.labels[c.outcome] }}</b>
          </button>
          <p v-if="!visible.length">该分类下没有检查项。</p>
        </section>
        <section v-if="active" ref="detailPane" class="surface detail">
          <h2>
            {{ active.subject }}
            <small :class="active.outcome">{{ api.labels[active.outcome] }}</small>
          </h2>
          <p v-if="prior" class="transition-row">
            <span>上轮 · {{ api.labels[prior.outcome] }}</span> → <b>本轮 · {{ api.labels[active.outcome] }}</b>
          </p>
          <div class="resultReason" :class="active.outcome">
            <Icon :name="active.outcome === 'pass' ? 'check' : 'alert'" />
            <p>{{ active.reason }}</p>
          </div>
          <p v-if="active.suggestion" class="advice"><b>处理建议</b> {{ active.suggestion }}</p>
          <p v-if="reading">读取证据中…</p>
          <template v-for="item in [latest, prior]" :key="item?.id">
            <template v-if="item">
              <h3 v-if="prior" class="round">
                {{
                  item.id === active.id
                    ? '本轮 · ' + api.changes[active.change!]
                    : '上一轮 · ' + api.labels[item.outcome]
                }}
              </h3>
              <p v-if="item.id !== active.id">{{ item.reason }}</p>
              <div v-if="['top_score', 'visibility'].includes(item.category)" class="scoring">
                <b>{{ api.categoryNames[item.category] }}</b>
                <div v-if="item.scoring && item.scoring.observed !== null" class="numbers">
                  <span
                    >去重编号 <strong>{{ item.scoring.observed }}</strong></span
                  >
                  <span v-if="item.category === 'top_score'"
                    >满档所需 <strong>{{ item.scoring.target ?? '待核实' }}</strong></span
                  >
                  <span v-if="item.category === 'top_score'"
                    >数量差距 <strong>{{ item.scoring.gap ?? '待核实' }}</strong></span
                  >
                </div>
                <p v-if="item.scoring?.duplicates.length">
                  重复编号 · {{ item.scoring.duplicates.join('、') }}
                </p>
                <p v-if="item.scoring?.missing.length">
                  未核实字段 · {{ item.scoring.missing.join('、') }}
                </p>
                <small>仅核对材料可见性与数量，不代表评委得分。</small>
              </div>
              <div class="sources" :class="{ single: api.evidenceGroups(item).length === 1 }">
                <div v-for="section in api.evidenceGroups(item)" :key="section.key">
                  <h3>{{ section.title }} <small>{{ section.rows.length }} 条证据</small></h3>
                  <article v-for="(e,n) in section.rows" :key="e.block_id + ':' + e.start_offset" class="citation" :class="e.side">
                    <div class="source-id">{{ e.side === 'bid' ? '投标' : '招标' }} · {{ n + 1 }} · {{ e.label }}</div>
                    <a
                      :href="'/api/projects/' + pid + '/versions/' + e.version_id + '/file'"
                      download
                      >{{ e.original_name }} · V{{ e.version_no }} <Icon name="download"
                    /></a>
                    <small v-if="e.locator.section_path?.length">{{ e.locator.section_path.join(' / ') }}</small>
                    <small>{{ position(e.locator) }} · 第 {{ e.start_offset + 1 }}–{{ e.end_offset }} 字</small>
                    <blockquote>{{ e.quote }}</blockquote>
                    <button class="context" @click="excerpt?.open(e)">
                      查看原文<Icon name="right" />
                    </button>
                  </article>
                  <p v-if="!section.rows.length">暂无可核验的原文引用。</p>
                </div>
              </div>
              <small v-if="!item.evidence.length && item.category === 'consistency'"
                >缺少可对照的分册原文。</small
              >
              <article v-for="d in item.decisions" :key="d.revision" class="opinion">
                <b>{{ api.actions[d.action] }}</b><small
                  >#{{ d.revision }} · {{ d.actor_id }} ·
                  {{ new Date(d.created_at).toLocaleString('zh-CN') }}</small
                >
                <p>{{ d.comment }}</p>
              </article>
            </template>
          </template>
          <DecisionForm
            v-if="latest"
            :key="latest.id"
            :pid="pid"
            :item="latest"
            @saved="latest.decisions.push($event)"
            @refresh="inspect(active, true)"
          />
          <small>仅列出已抽取的检查项，送审前请复核原件与未覆盖内容。</small>
        </section>
        <section v-else class="surface noMatch">
          <Icon name="search" />没有符合当前条件的检查项<button
            class="outline"
            @click="resetFilters"
          >
            查看全部
          </button>
        </section>
      </div>
    </template>
    <ExcerptDialog ref="excerpt" :pid="pid" />
    <dialog ref="dialog" aria-labelledby="new-check" @cancel="busy && $event.preventDefault()">
      <form @submit.prevent="submit()">
        <div class="dialog-title">
          <h2 id="new-check">{{ base ? '整改复核' : '新建质检' }}</h2>
          <button type="button" aria-label="关闭" :disabled="busy" @click="dialog?.close()">
            <Icon name="close" />
          </button>
        </div>
        <p v-if="base">
          基线为
          {{
            label(base)
          }}。沿用招标版本和检查范围，请选择本轮完整分册。上传的修订版会保留在项目文档中。
        </p>
        <h3 class="formStep">01 · 确认文件版本</h3>
        <label
          >招标文件<select v-model="tender" :disabled="!!base" required>
            <option value="">请选择招标版本</option>
            <optgroup v-for="b in tenders" :key="b.id" :label="b.label">
              <option
                v-for="v in b.versions"
                :key="v.version_id"
                :value="v.version_id"
                :disabled="!['ready', 'partial'].includes(v.parse_status)"
              >
                {{ b.label }} · V{{ v.version_no }} · {{ statuses[v.parse_status] }}
              </option>
            </optgroup>
          </select></label
        >
        <div v-for="b in bids" :key="b.id" class="book">
          <label
            >{{ kinds[b.kind] }} · {{ b.label }} {{ base ? versionStatus(b.id) : '' }}
            <select v-model="selected[b.id]">
              <option value="">不参加本轮</option>
              <option
                v-for="v in b.versions"
                :key="v.version_id"
                :value="v.version_id"
                :disabled="!['ready', 'partial'].includes(v.parse_status)"
              >
                V{{ v.version_no }} · {{ v.original_name }} · {{ statuses[v.parse_status] }}
              </option>
            </select>
          </label>
          <label v-if="base" class="link"
            ><Icon name="upload" />上传修订版<input
              type="file"
              class="sr-only"
              :disabled="busy"
              accept=".pdf,.docx"
              @change="revise(b, $event)"
          /></label>
          <small
            v-if="
              b.versions.some(
                (v) =>
                  v.version_id === selected[b.id] && ['parsing', 'failed'].includes(v.parse_status),
              )
            "
            >请等待解析完成，若解析失败请重新选择。</small
          >
        </div>
        <p v-if="!bids.length || !tenders.length">请先在项目文档中上传招标文件和投标分册。</p>
        <h3 class="formStep">02 · 检查范围 · 已选 {{ categories.length }} 类</h3>
        <div class="choices">
          <label v-for="(name, k) in api.categoryNames" :key="k"
            ><input v-model="categories" :disabled="!!base" type="checkbox" :value="k" />{{
              name
            }}</label
          >
        </div>
        <label v-if="partial" class="accept"
          ><input type="checkbox" v-model="accept" />确认仅审查已解析部分</label
        >
        <p v-if="error" class="error">{{ error }}</p>
        <p v-else-if="!categories.length" class="error">请至少选择一类检查。</p>
        <footer>
          <span>{{ body.bid_version_ids.length }} 册投标文件</span
          ><button class="outline" type="button" :disabled="busy" @click="dialog?.close()">
            取消
          </button>
          <button class="primary" :disabled="!valid || busy">
            {{ base ? '开始复核' : '开始质检' }}
          </button>
        </footer>
      </form>
    </dialog>
  </div>
</template>

<style scoped>
.context {
  color: var(--blue);
  font-size: 12px;
  gap: 2px;
  margin-top: 10px;
}
.context svg {
  width: 13px;
}
.context:hover {
  text-decoration: underline;
}
.bar.deltas button {
  border: 1px solid var(--line);
  flex: 1;
  white-space: nowrap;
}
.bar.deltas button:hover {
  background: #edf4ff;
}
.bar.deltas button[aria-pressed='true'] {
  border-color: #8cb0ff;
}
.bar.deltas button b {
  font-size: 16px;
}
.bar.deltas button:nth-child(2) b {
  color: #087a62;
}
.bar.deltas button:nth-child(3) b,
.bar.deltas button:nth-child(5) b {
  color: #ba3827;
}
@media (max-width: 730px) {
  .bar.deltas {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px;
  }
  .bar.deltas > b {
    width: 100%;
  }
  .bar.deltas button {
    padding: 6px;
    font-size: 12px;
  }
}

.review dialog {
  width: min(590px, 94vw);
  max-height: 91dvh;
}
.review dialog form {
  gap: 14px;
}
.review dialog footer {
  position: sticky;
  bottom: -26px;
  background: white;
  border-top: 1px solid var(--line);
  padding: 16px 0;
  z-index: 1;
}
.review dialog footer span {
  color: var(--mute);
  margin-right: auto;
  font-size: 12px;
}
.review dialog .book {
  padding: 12px;
  background: #f6f8fc;
  border-radius: 10px;
}
.review dialog select {
  background: white;
}
.formStep {
  color: var(--blue);
  margin: 5px 0 0;
  border-top: 1px solid var(--line);
  padding-top: 14px;
}
.choices label {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 10px;
  cursor: pointer;
  font-size: 13px;
}
.choices label:has(input:checked) {
  background: #f0f5ff;
  border-color: #bfd3fa;
  color: #1e54c9;
}
.choices input,
.accept input {
  width: 16px !important;
  height: 16px;
}
.baseline,
.compare-grid,
.compare-grid > div,
.risk-tools,
.risk-tools label,
.find,
.resultReason,
.stages,
.stages li,
.noMatch,
.checklist h2 {
  display: flex;
  align-items: center;
  gap: 10px;
}
.baseline {
  margin-bottom: 14px;
  padding: 16px 20px;
  background: #eef5ff;
  border-color: #cce0ff;
  flex-wrap: wrap;
}
.baseline > svg {
  color: var(--blue);
  width: 28px;
  height: 28px;
}
.baseline p {
  color: var(--mute);
  margin-top: 3px;
  font-size: 13px;
}
.baseline button {
  margin-left: auto;
}
.compare-grid {
  margin: 15px 0;
  flex-wrap: wrap;
}
.compare-grid > div {
  background: #f5f7fb;
  border-radius: 7px;
  padding: 9px 12px;
  color: #576984;
  max-width: 100%;
  font-size: 13px;
}
.compare-grid b,
.compare-grid em {
  flex: none;
  font-style: normal;
}
.compare-grid .changed {
  color: #1f57bf;
  background: #eaf2ff;
}
.stages {
  margin: 16px 0;
  flex-wrap: wrap;
  justify-content: space-between;
}
.stages li {
  color: var(--mute);
  font-size: 13px;
  gap: 6px;
}
.stages i {
  background: #edf1f6;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-style: normal;
  width: 24px;
  height: 24px;
}
.stages .here {
  color: var(--blue);
  font-weight: 600;
}
.stages .done i {
  color: #02725b;
  background: #def5ee;
}
.stages .here i {
  background: var(--blue);
  color: white;
}
.checklist h2,
.risk-tools {
  justify-content: space-between;
}
.risk-tools {
  margin-bottom: 12px;
  color: var(--mute);
  font-size: 12px;
}
.risk-tools button {
  color: var(--blue);
}
.find {
  padding: 9px 10px;
  background: #f6f8fc;
  border-radius: 7px;
  margin-bottom: 10px;
  color: var(--mute);
}
.find input {
  min-width: 0;
  flex: 1;
  outline: none;
}
.find:focus-within {
  box-shadow: 0 0 0 2px #85afff;
}
.checklist {
  position: sticky;
  top: 14px;
  max-height: calc(100dvh - 28px);
  overflow: auto;
}
.risk-tools select {
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 5px 8px;
}
.metrics button span {
  width: 100%;
  font-size: 12px;
  color: var(--mute);
}
.transition-row {
  font-size: 13px;
  margin-bottom: 10px;
  color: var(--mute);
}
.transition-row b {
  color: var(--blue);
}
.sources h3 {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
}
.citation {
  border-left: 3px solid #548ae8;
  background: #f3f7ff;
}
.citation.bid {
  border-color: #23a48d;
  background: #f0f9f7;
}
.source-id {
  font-size: 12px;
  font-weight: 600;
  color: #325e9e;
  margin-bottom: 6px;
}
.bid .source-id {
  color: #06715f;
}
.severe.medium {
  background: #fff2d5;
  color: #965300;
}
.severe.low {
  background: #e4efff;
  color: #295baf;
}
.severe {
  display: inline-block;
  color: #b83327;
  background: #ffe4df;
  font-size: 11px;
  font-style: normal;
  margin-right: 5px;
  border-radius: 4px;
  padding: 1px 4px;
}
.resultReason {
  align-items: start;
  background: #f6f8fc;
  padding: 13px 15px;
  border-radius: 8px;
}
.resultReason svg {
  margin-top: 3px;
}
.resultReason.deviation {
  background: #fff4ef;
}
.resultReason.pass {
  background: #eaf9f3;
}
.resultReason.no_evidence {
  background: #fff8e9;
}
.advice {
  margin-top: 12px;
}
.advice b {
  color: #263e62;
  margin-right: 8px;
}
.item:hover {
  background: #f1f6ff;
}
.item.selected {
  box-shadow: inset 3px 0 var(--blue);
}
.detail {
  scroll-margin-top: 10px;
}
.noMatch {
  flex-direction: column;
  justify-content: center;
  min-height: 220px;
  color: var(--mute);
}
@media (max-width: 730px) {
  .checklist {
    position: static;
    max-height: 435px;
  }
  .review dialog form {
    padding: 18px;
  }
  .review dialog footer {
    bottom: -18px;
  }
  .review dialog footer span {
    display: none;
  }
  .review .choices {
    gap: 6px;
  }
  .choices label {
    padding: 7px;
    font-size: 12px;
  }
  .compare-grid > div {
    width: 100%;
  }
  .compare-grid span {
    margin-right: auto;
  }
  .baseline button {
    margin: 0;
  }
}

.group {
  width: 100%;
  padding: 9px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  margin-bottom: 10px;
}
.scoring {
  margin: 16px 0;
  padding: 16px;
  background: #f1f6ff;
  border-radius: 10px;
  font-size: 14px;
  overflow-wrap: anywhere;
}
.scoring b {
  color: #254b96;
}
.numbers {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin: 12px 0;
}
.numbers span {
  flex: 1;
  min-width: 72px;
  color: var(--mute);
  font-size: 13px;
}
.numbers strong {
  display: block;
  color: #18365f;
  font-size: 22px;
}
.numbers span:nth-child(3) strong {
  color: #a65411;
}

.book {
  min-width: 0;
  overflow-wrap: anywhere;
}
.link {
  display: inline-flex;
  cursor: pointer;
  color: var(--blue);
  margin-top: 8px;
  font-size: 13px;
}
.link:focus-within {
  outline: 2px solid var(--blue);
}
.bar a {
  display: flex;
  align-items: center;
  gap: 6px;
  text-decoration: none;
}
.deltas {
  margin-top: 14px;
  border-top: 1px solid var(--line);
  padding-top: 12px;
  justify-content: start;
  font-size: 14px;
}
.deltas button {
  padding: 6px 10px;
  border-radius: 6px;
}
.deltas button[aria-pressed='true'],
.round {
  color: var(--blue);
  background: #edf4ff;
}
.round {
  padding: 8px 12px;
  border-radius: 6px;
  margin-top: 16px;
}
.opinion p {
  white-space: pre-wrap;
}
.item strong {
  color: var(--blue);
}

.overview,
.detail,
.results > section {
  padding: 20px;
}
.bar,
.bar label,
.chips,
.chips span,
.choices,
.choices label,
.accept,
.detail a {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.bar {
  justify-content: space-between;
}
.bar select,
.chips span {
  background: #f0f5fc;
  color: #325488;
  border-radius: 6px;
  padding: 7px 10px;
  max-width: 100%;
}
.chips {
  margin: 14px 0;
}
.chips span {
  background: #f6f8fb;
  color: #495f7c;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.progress {
  display: grid;
  gap: 10px;
  color: var(--blue);
}
progress {
  width: 100%;
  accent-color: var(--blue);
}
.metrics {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 8px;
}
.metrics button {
  flex-wrap: wrap;
  padding: 10px 5px;
  border: 1px solid var(--line);
  border-radius: 8px;
  font-size: 13px;
}
.metrics b {
  font-size: 22px;
  font-variant-numeric: tabular-nums;
}
.metrics .on,
.selected {
  background: #eef4ff;
  border-color: #a5c0ff;
}
.results,
.sources {
  display: grid;
  grid-template-columns: minmax(284px, 31%) minmax(0, 1fr);
  gap: 18px;
  margin-top: 18px;
  align-items: start;
}
.results h2 {
  margin-bottom: 14px;
}
.item {
  width: 100%;
  padding: 14px 10px;
  text-align: left;
  justify-content: space-between;
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.item b {
  font-size: 12px;
  flex: none;
}
small {
  display: block;
  font-size: 12px;
  color: var(--mute);
  margin-top: 6px;
}
.deviation {
  color: #b93828;
}
.pass {
  color: #087a62;
}
.needs_review,
.no_evidence {
  color: #965606;
}
.incomplete {
  color: #66768f;
}
.detail h2 small {
  display: inline;
  margin-left: 8px;
}
.detail p,
.results p {
  line-height: 1.8;
  overflow-wrap: anywhere;
}
.advice {
  color: var(--mute);
  font-size: 13px;
}
.sources {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  margin-bottom: 22px;
}
h3 {
  font-weight: 600;
  margin: 6px 0 12px;
}
article {
  background: #f6f8fc;
  border-radius: 8px;
  padding: 15px;
  margin-bottom: 10px;
  overflow-wrap: anywhere;
}
.detail a {
  justify-content: start;
  color: var(--blue);
  font-size: 13px;
}
blockquote {
  line-height: 1.85;
  margin-top: 12px;
  white-space: pre-wrap;
}
.sources.single {
  grid-template-columns: 1fr;
}
.sources > div {
  min-width: 0;
  overflow-wrap: anywhere;
}
.choices {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
input {
  accent-color: var(--blue);
}
@media (max-width: 1150px) {
  .metrics {
    grid-template-columns: repeat(3, 1fr);
  }
  .sources {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 730px) {
  .results {
    grid-template-columns: 1fr;
  }
  .metrics {
    grid-template-columns: repeat(2, 1fr);
  }
  .bar label {
    min-width: 0;
  }
  .overview,
  .results > section {
    padding: 14px;
  }
}
</style>
