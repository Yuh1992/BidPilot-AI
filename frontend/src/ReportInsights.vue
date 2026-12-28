<script setup lang="ts">
import { computed } from 'vue'
import { categoryNames, labels, riskNames, type Review, type Outcome, type Risk } from './reviews'
import { categoryRows, riskRing } from './insights'

const props = defineProps<{
  task: Review
  baseline: Review | undefined
  group: string
  risk: Risk | ''
}>()
defineEmits<{ category: [key: string]; level: [key: Risk | ''] }>()
const ring = computed(() => riskRing(props.task.risk_counts))
const rows = computed(() => categoryRows(props.task))
const outcomes = Object.keys(labels) as Outcome[]
const colors = {
  deviation: '#dc5748', no_evidence: '#e79a25', needs_review: '#8b6ad3',
  incomplete: '#8796ae', pass: '#18a185',
}
</script>

<template>
  <div class="insights">
    <section class="risk">
      <h2>风险分布 <small>按系统等级</small></h2>
      <div class="risk-body">
        <div class="risk-ring" :style="{ background: ring.fill }">
          <div><strong>{{ ring.total }}</strong>已分级</div>
        </div>
        <div class="legend">
          <button v-for="l in ring.levels" :key="l.key" :disabled="!l.count"
            :aria-pressed="risk === l.key" @click="$emit('level', risk === l.key ? '' : l.key)">
            <i :style="{ background: l.color }"></i>
            {{ riskNames[l.key] }} <b>{{ l.count }}</b>
            <small v-if="baseline">上轮 {{ baseline.risk_counts[l.key] }}</small>
          </button>
        </div>
      </div>
      <small>含已分级缺证项，未分级 {{ (task.total_checks ?? 0) - ring.total }} 项。人工意见单列。</small>
    </section>
    <section>
      <h2>六类检查统计 <small>点击类别筛选清单</small></h2>
      <div class="categories">
        <button v-for="row in rows" :key="row.key" :disabled="!row.total"
          :aria-pressed="group === row.key" :title="row.description"
          :aria-label="row.description" @click="$emit('category', group === row.key ? '' : row.key)">
          <span>{{ categoryNames[row.key] }}</span>
          <span class="track">
            <i v-for="k in outcomes" :key="k"
              :style="{ background: colors[k], width: row.widths[k] + '%' }"></i>
          </span>
          <b>{{ row.total || row.state }}</b>
        </button>
      </div>
      <small v-if="group" class="breakdown">{{ rows.find(r => r.key === group)?.description }}</small>
      <div v-else class="key">
        <small v-for="k in outcomes" :key="k"><i :style="{background: colors[k]}"></i>{{ labels[k] }}</small>
      </div>
    </section>
  </div>
</template>

<style scoped>
.insights {
  display: grid;
  grid-template-columns: minmax(285px, 0.82fr) minmax(0, 1.6fr);
  gap: 24px;
  margin: 18px 0;
  border-top: 1px solid var(--line);
  padding-top: 17px;
}
section+section {
  border-left: 1px solid var(--line);
  padding-left: 24px;
}
h2, .risk-body, .risk-ring, .risk-ring div, .key, .key small, .legend button, .categories button {
  display: flex;
  align-items: center;
}
h2 {
  justify-content: space-between;
  font-size: 15px;
  margin-bottom: 10px;
}
small {
  font-size: 12px;
  color: var(--mute);
  font-weight: 400;
}
.risk-body {
  gap: 16px;
  margin: 21px 0;
  justify-content: space-evenly;
}
.risk-ring {
  width: 116px;
  aspect-ratio: 1;
  border-radius: 50%;
  justify-content: center;
  flex-shrink: 0;
}
.risk-ring div {
  background: white;
  border-radius: 50%;
  width: 74%;
  height: 74%;
  flex-direction: column;
  justify-content: center;
  font-size: 12px;
  color: var(--mute);
}
strong {
  font-size: 29px;
  color: #173154;
  line-height: 1.18;
}
.legend {
  flex: 1;
  max-width: 240px;
}
.legend button, .categories button {
  width: 100%;
  font-size: 13px;
  gap: 8px;
  border-radius: 6px;
  padding: 7px;
  white-space: nowrap;
}
.legend b {
  margin-left: auto;
}
.legend i, .key i {
  width: 9px;
  height: 9px;
  border-radius: 3px;
  flex-shrink: 0;
}
.categories button {
  padding: 3px 6px;
  gap: 10px;
}
.categories button span:first-child {
  width: 86px;
  text-align: left;
}
.categories b {
  width: 40px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
button:disabled {
  opacity: 1;
  color: var(--mute);
}
button:disabled b {
  font-size: 12px;
  font-weight: 400;
}
button:not(:disabled):hover, button[aria-pressed=true] {
  background: #edf4ff;
  color: var(--blue);
}
.track {
  display: flex;
  flex: 1;
  height: 9px;
  border-radius: 4px;
  overflow: hidden;
  background: #edf1f7;
}
.breakdown {
  display: block;
  margin-top: 10px;
  color: var(--blue);
}
.key {
  flex-wrap: wrap;
  gap: 4px 13px;
  margin-top: 10px;
}
.key small {
  gap: 5px;
}
@media (max-width: 1050px) {
  .insights {
    grid-template-columns: 1fr;
    gap: 16px;
  }
  section+section {
    border: 0;
    padding: 0;
  }
  .risk-body {
    margin: 8px 0;
    justify-content: start;
    gap: 22px;
  }
  .risk-ring {
    width: 100px;
  }
}
@media (max-width: 430px) {
  .risk-body {
    gap: 9px;
  }
  .risk-ring {
    width: 88px;
  }
  .legend button {
    gap: 5px;
    padding: 6px 2px;
  }
}
</style>
