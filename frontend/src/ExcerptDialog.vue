<script setup lang="ts">
import { ref } from 'vue'
import type { Evidence } from './reviews'
import { originalBlock, position } from './api'
import { highlight } from './workspace'
import Icon from './Icon.vue'
const props = defineProps<{ pid: string }>()
const modal = ref<HTMLDialogElement>()
const evidence = ref<Evidence>()
const content = ref<ReturnType<typeof highlight>>()
const error = ref('')
const mark = ref<HTMLElement>()
let serial = 0
async function open(e: Evidence) {
  const turn = ++serial
  content.value = undefined
  error.value = ''
  evidence.value = e
  modal.value?.showModal()
  try {
    const block = await originalBlock(props.pid, e.version_id, e.block_id)
    if (turn !== serial) return
    content.value = highlight(block.content, e.quote, e.start_offset, e.end_offset)
    requestAnimationFrame(() => mark.value?.scrollIntoView({ block: 'center' }))
  } catch (err) {
    if (turn === serial) error.value = err instanceof Error ? err.message : '原文加载失败'
  }
}
defineExpose({ open })
</script>
<template>
  <dialog ref="modal" aria-label="原文定位" @close="serial++">
    <div class="dialog-title">
      <h2>原文定位</h2>
      <button aria-label="关闭原文" @click="modal?.close()"><Icon name="close" /></button>
    </div>
    <template v-if="evidence">
      <h3>{{ evidence.original_name }} · V{{ evidence.version_no }}</h3>
      <p>{{ evidence.label }} · {{ position(evidence.locator) }}</p>
      <div v-if="error" role="alert" class="error">{{ error }}</div>
      <div v-else-if="content" class="excerpt">
        {{ content.before }}<mark ref="mark">{{ content.quote }}</mark
        >{{ content.after }}
      </div>
      <p v-else role="status">正在读取原文…</p>
      <a
        class="outline"
        download
        :href="'/api/projects/' + pid + '/versions/' + evidence.version_id + '/file'"
        ><Icon name="download" />下载此版本</a
      >
    </template>
  </dialog>
</template>
<style scoped>
dialog {
  width: min(640px, 94vw);
  padding: 24px;
  overflow-wrap: anywhere;
}
h3 {
  margin-top: 20px;
  font-weight: 600;
}
p {
  color: var(--mute);
  margin: 5px 0 16px;
  font-size: 13px;
}
.excerpt {
  padding: 18px;
  line-height: 2.1;
  background: #f5f8fc;
  border-radius: 10px;
  max-height: 50dvh;
  overflow: auto;
  white-space: pre-wrap;
}
mark {
  background: #ffe79b;
  color: #583400;
  border-radius: 3px;
}
a {
  margin: 20px 0 0 auto;
  width: max-content;
}
</style>
