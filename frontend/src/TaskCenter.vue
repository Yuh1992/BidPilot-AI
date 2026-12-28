<script setup lang="ts">
import { computed, ref } from 'vue'
import { states, stages, categoryNames, type Review } from './reviews'
import Icon from './Icon.vue'
import type { Book } from './api'
const props = defineProps<{ tasks: Review[]; books: Book[] }>()
defineEmits<{ view: [task: Review]; revise: [task: Review]; desk: []; start: [] }>()
const usable = computed(() =>
  props.books.filter((b) => b.versions.some((v) => ['ready', 'partial'].includes(v.parse_status))),
)
const tender = computed(() => usable.value.filter((b) => b.kind === 'tender').length)
const bids = computed(() => usable.value.length - tender.value)
const tabs = { all: '全部任务', initial: '首审', recheck: '复核' }
const type = ref<keyof typeof tabs>('all')
const items = computed(() =>
  props.tasks.filter((t) => type.value === 'all' || type.value === t.mode),
)
</script>
<template>
  <div class="surface preflight">
    <div class="stack-icon"><Icon name="stack" /></div>
    <div>
      <h2>{{ tender && bids ? '可发起质检' : '请补齐审查材料' }}</h2>
      <p>可选招标文件 {{ tender }} 份 · 投标分册 {{ bids }} 册</p>
    </div>
    <button class="outline" @click="$emit('desk')">管理文档<Icon name="right" /></button>
  </div>
  <section class="surface ledger">
    <div class="ledger-head">
      <h2>
        任务记录 <small>{{ tasks.length }}</small>
      </h2>
      <div class="tabs">
        <button
          v-for="(text, key) in tabs"
          :key="key"
          :aria-pressed="type === key"
          @click="type = key"
        >
          {{ text }}
        </button>
      </div>
    </div>
    <div v-if="!items.length" class="empty">
      <Icon name="scan" />
      <h2>{{ tasks.length ? '暂无此类任务' : '还没有质检任务' }}</h2>
      <p v-if="!tasks.length">选择文件版本和检查范围，提交后可在这里跟踪进度。</p>
      <button v-if="tender && bids && !tasks.length" class="outline" @click="$emit('start')">
        选择文件与版本<Icon name="arrow" />
      </button>
      <button v-else-if="type !== 'all'" class="outline" @click="type = 'all'">查看全部任务</button>
    </div>
    <div v-for="r in items" :key="r.id" class="task">
      <div class="task-info">
        <b
          ><Icon :name="r.baseline_id ? 'compare' : 'scan'" />{{
            r.baseline_id ? '整改复核' : '首次质检'
          }}
          <span :class="['status', r.status]">{{ states[r.status] }}</span></b
        >
        <p>{{ new Date(r.created_at).toLocaleString('zh-CN', { hour12: false }) }}</p>
      </div>
      <div>
        <strong :title="r.categories.map((k) => categoryNames[k]).join('、')"
          >{{ r.inputs.length }} 份文件 · {{ r.categories.length }} 类检查</strong
        >
        <p class="cut" :title="r.inputs.map((i) => i.label + ' V' + i.version_no).join('、')">
          {{ r.inputs.map((i) => i.label + ' V' + i.version_no).join('、') }}
        </p>
      </div>
      <div v-if="['queued', 'running'].includes(r.status)">
        <strong>{{ r.status === 'queued' ? '排队等待' : stages[r.stage] }}</strong><progress
          :value="r.total_checks ? r.processed_checks : undefined"
          :max="r.total_checks || 1"
        />
      </div>
      <div v-else-if="r.status === 'failed'">
        <strong>任务未完成</strong>
        <p>查看原因并重试</p>
      </div>
      <div v-else>
        <strong>{{ r.processed_checks }} / {{ r.total_checks }} 项已处理</strong>
        <p v-if="r.baseline_id">解决 {{ r.changes.resolved }} · 新增 {{ r.changes.new }}</p>
        <p v-else>偏差 {{ r.outcomes.deviation }} · 缺证 {{ r.outcomes.no_evidence }}</p>
      </div>
      <div class="links">
        <button class="outline" @click="$emit('view', r)">
          {{ ['partial', 'completed'].includes(r.status) ? '查看报告' : '查看任务' }}
        </button>
        <button v-if="['partial', 'completed'].includes(r.status)" @click="$emit('revise', r)">
          发起复核
        </button>
      </div>
    </div>
  </section>
</template>
<style scoped>
.preflight,
.ledger-head,
.tabs,
.links,
.task-info b,
.empty {
  display: flex;
  align-items: center;
  gap: 12px;
}
.preflight,
.ledger-head {
  padding: 20px 24px;
}
.preflight {
  background: linear-gradient(110deg, #edf4ff, white);
  border-color: #d6e4ff;
  margin-bottom: 20px;
}
.stack-icon {
  display: grid;
  place-items: center;
  background: var(--blue);
  border-radius: 12px;
  color: white;
  width: 46px;
  height: 46px;
}
.stack-icon svg {
  width: 24px;
  height: 24px;
}
.preflight button {
  margin-left: auto;
  background: white;
}
p,
small {
  color: var(--mute);
  font-size: 13px;
  margin-top: 5px;
}
small {
  padding: 3px 8px;
  background: #edf2fa;
  border-radius: 5px;
}
.ledger-head {
  justify-content: space-between;
  flex-wrap: wrap;
}
.tabs {
  background: #f1f4f9;
  border-radius: 8px;
  padding: 4px;
  gap: 2px;
}
.tabs button {
  font-size: 13px;
  padding: 6px 12px;
  border-radius: 6px;
  color: var(--mute);
}
.tabs [aria-pressed='true'] {
  background: white;
  box-shadow: 0 2px 5px #1a305419;
  color: var(--blue);
}
.task,
.empty {
  border-top: 1px solid var(--line);
}
.empty {
  padding: 64px 24px;
  flex-direction: column;
  text-align: center;
}
.empty svg:first-child:not(button svg) {
  background: #edf4ff;
  color: var(--blue);
  padding: 14px;
  width: 60px;
  height: 60px;
  border-radius: 16px;
}
.task {
  display: grid;
  grid-template-columns: 1fr 1.3fr 1fr auto;
  gap: 22px;
  align-items: center;
  padding: 24px;
}
.task:hover {
  background: #fafcff;
}
.task > div {
  min-width: 0;
}
.task-info svg,
.links button:not(.outline) {
  color: var(--blue);
}
.task-info b {
  gap: 7px;
  flex-wrap: wrap;
}
.completed {
  background: #ddf7ee;
  color: #04765c;
}
progress {
  width: 100%;
  height: 7px;
  accent-color: var(--blue);
}
@media (max-width: 1150px) {
  .task {
    grid-template-columns: 1fr 1fr;
  }
}
@media (max-width: 640px) {
  .preflight,
  .ledger-head,
  .task {
    padding: 16px;
    gap: 14px;
  }
  .preflight {
    flex-wrap: wrap;
  }
  .preflight button {
    margin-left: 0;
  }
  .task {
    grid-template-columns: minmax(0, 1fr);
  }
  .task-info {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    justify-content: space-between;
  }
  .task p {
    font-size: 12px;
  }
  .tabs button {
    padding-inline: 8px;
  }
}
</style>
