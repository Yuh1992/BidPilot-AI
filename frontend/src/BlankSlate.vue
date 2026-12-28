<script setup lang="ts">
import Icon from './Icon.vue'
import { pages, type View } from './workspace'
defineProps<{ page: View }>()
defineEmits<{ create: []; guide: [] }>()
const steps = [
  { icon: 'upload', name: '上传项目材料', note: '上传招标文件和投标分册。' },
  { icon: 'scan', name: '发起智能质检', note: '按六类规则检查投标响应。' },
  { icon: 'compare', name: '核对风险与整改', note: '对照原文，复核修订版本。' },
] as const
</script>
<template>
  <section class="intro surface">
    <div class="copy">
      <span class="eyebrow"><Icon name="shield" />投标文件智能质检</span>
      <h2>{{ page === 'desk' ? '创建第一个投标项目' : '先创建一个投标项目' }}</h2>
      <p>
        {{
          page === 'desk'
            ? '上传招标文件与投标分册，逐条核对投标响应。定位原文依据，追踪每一轮整改。'
            : pages[page].guide
        }}
      </p>
      <div class="actions">
        <button class="primary" @click="$emit('create')"><Icon name="plus" />创建项目</button
        ><button class="more" @click="$emit('guide')">查看指南<Icon name="arrow" /></button>
      </div>
    </div>
    <svg class="hero-art" viewBox="0 0 480 320" aria-hidden="true">
      <defs>
        <linearGradient id="file" x2="0.8" y2="1">
          <stop stop-color="#689dff" />
          <stop offset="1" stop-color="#174cc8" />
        </linearGradient>
        <linearGradient id="paper" x2=".3" y2="1">
          <stop stop-color="#fff" />
          <stop offset="1" stop-color="#eef5ff" />
        </linearGradient>
        <linearGradient id="seal" x2=".7" y2="1">
          <stop stop-color="#47dccc" />
          <stop offset="1" stop-color="#009690" />
        </linearGradient>
        <filter id="lift" x="-60%" y="-60%" width="230%" height="240%">
          <feDropShadow
            dx="1"
            dy="14"
            stdDeviation="12"
            flood-color="#335db6"
            flood-opacity=".23"
          />
        </filter>
        <pattern id="lattice" width="18" height="18" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r="1" fill="#97b8ee" />
        </pattern>
      </defs>
      <rect x="42" y="49" width="405" height="230" fill="url(#lattice)" opacity=".6" />
      <g stroke="#a9caff" fill="none">
        <ellipse cx="244" cy="170" rx="205" ry="73" transform="rotate(-16 244 170)" />
        <circle cx="246" cy="162" r="137" stroke-dasharray="4 6" />
      </g>
      <circle cx="73" cy="226" r="5" fill="#5f93fc" />
      <circle cx="415" cy="101" r="5" fill="#47c8bd" />
      <g transform="rotate(-12 218 161)" filter="url(#lift)">
        <rect x="122" y="61" width="166" height="210" rx="16" fill="url(#file)" />
        <path d="M142 83h51m-51 12h25" stroke="#c7ddff" stroke-width="4" stroke-linecap="round" />
      </g>
      <g transform="rotate(8 248 153)" filter="url(#lift)">
        <rect x="163" y="45" width="171" height="218" rx="13" fill="#accaff" />
        <path
          d="M176 39h114l44 44v160q0 14-14 14H176q-14 0-14-14V53q0-14 14-14"
          fill="url(#paper)"
          stroke="#c5dbff"
        />
        <path d="M290 39v32q0 12 12 12h32" fill="#c6dcff" />
        <rect x="185" y="67" width="58" height="9" rx="4" fill="#285edf" />
        <path d="M188 93h103m-103 12h74" stroke="#d2e1f8" stroke-width="5" stroke-linecap="round" />
        <g v-for="n in 3" :key="n" :transform="'translate(185 ' + (98 + n * 32) + ')'">
          <rect width="17" height="17" rx="5" fill="#deeaff" />
          <path d="M4 8l3 3 6-6" stroke="#326be5" stroke-width="2.4" fill="none" />
          <path d="M29 8h74" stroke="#99b9ed" stroke-width="6" stroke-linecap="round" />
        </g>
      </g>
      <g filter="url(#lift)">
        <path
          d="M332 154l50 20v30q0 43-50 65-50-22-50-65v-30z"
          fill="url(#seal)"
          stroke="white"
          stroke-width="4"
        />
        <path
          d="M311 207l15 15 28-32"
          stroke="#fff"
          stroke-width="9"
          fill="none"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </g>
      <g fill="#5289f9">
        <path d="M378 46l4 12 12 4-12 4-4 12-4-12-12-4 12-4Z" />
        <path d="M86 121l3 9 9 3-9 3-3 9-3-9-9-3 9-3Z" />
      </g>
    </svg>
  </section>
  <section class="surface process">
    <h2>质检流程</h2>
    <div class="flow">
      <div v-for="(step, i) in steps" :key="step.name">
        <span class="stepicon"><Icon :name="step.icon" /></span>
        <div>
          <small>0{{ i + 1 }}</small>
          <h3>{{ step.name }}</h3>
          <p>{{ step.note }}</p>
        </div>
      </div>
    </div>
  </section>
  <div class="tips">
    <Icon name="doc" />支持 PDF、DOCX · 单份上限 50 MiB
    <span>仅解析可读取文本，扫描件需人工核对</span>
  </div>
</template>
<style scoped>
.intro {
  position: relative;
  overflow: hidden;
  background: linear-gradient(109deg, #fff 10%, #f4f8ff 55%, #dceaff);
  padding: clamp(32px, 4vw, 66px);
  min-height: 320px;
  display: flex;
  align-items: center;
  border-color: #d4e2fa;
}
.hero-art {
  position: absolute;
  width: 48%;
  height: 97%;
  right: 1%;
  top: 2%;
}
.copy {
  max-width: min(51%, 430px);
  z-index: 1;
}
.eyebrow,
.actions,
.tips {
  display: flex;
  align-items: center;
  gap: 8px;
}
.eyebrow {
  font-weight: 600;
  color: var(--blue);
  font-size: 13px;
  letter-spacing: 1px;
}
.copy h2 {
  font-size: clamp(25px, 2.3vw, 39px);
  font-weight: 700;
  line-height: 1.4;
  margin: 16px 0 12px;
  letter-spacing: -0.8px;
}
p,
.tips {
  color: var(--mute);
  line-height: 1.85;
}
.copy p {
  font-size: 15px;
}
.actions {
  margin-top: 28px;
  gap: 24px;
}
.actions .primary {
  padding: 0 22px;
  height: 43px;
}
.more {
  color: var(--blue);
  font-weight: 500;
}
.process {
  margin-top: 22px;
  padding: 26px 30px 34px;
}
.flow {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  margin-top: 26px;
}
.flow > div {
  display: flex;
  gap: 16px;
  padding-right: 8%;
}
.flow > div + div {
  border-left: 1px solid var(--line);
  padding-left: 9%;
}
.stepicon {
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  border-radius: 13px;
  background: #eaf1ff;
  color: #305fea;
  flex: none;
}
.flow > div:nth-child(2) .stepicon {
  color: #6e54cf;
  background: #f0edff;
}
.flow > div:last-child .stepicon {
  color: #008975;
  background: #dbf7f1;
}
.stepicon svg {
  width: 24px;
  height: 24px;
}
.flow small {
  color: #8191ac;
  font-weight: 600;
  letter-spacing: 1px;
  font-size: 12px;
}
.flow h3 {
  font-size: 16px;
  font-weight: 600;
  margin: 3px 0 7px;
}
.flow p {
  font-size: 13px;
}
.tips {
  margin: 18px 4px;
  flex-wrap: wrap;
  font-size: 12px;
}
.tips span {
  margin-left: auto;
}
@media (max-width: 1100px) {
  .flow > div {
    display: block;
  }
  .stepicon {
    margin-bottom: 9px;
  }
  .flow small {
    display: none;
  }
}
@media (max-width: 700px) {
  .intro {
    padding: 24px;
    flex-direction: column-reverse;
  }
  .hero-art {
    position: static;
    width: 100%;
    height: 155px;
  }
  .copy {
    max-width: none;
  }
  .copy p {
    font-size: 14px;
  }
  .actions {
    margin-top: 18px;
    gap: 16px;
  }
  .flow {
    grid-template-columns: 1fr;
    gap: 18px;
    margin-top: 15px;
  }
  .flow > div,
  .flow > div + div {
    display: flex;
    border: none;
    padding: 0;
  }
  .flow h3 {
    margin: 0 0 3px;
  }
  .process {
    padding: 20px;
  }
  .tips span {
    margin: 0;
  }
}
</style>
