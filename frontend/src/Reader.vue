<script setup lang="ts">
defineOptions({ name: 'BidReader' })
import { computed, ref, watch } from 'vue'
import { blocks, position, statuses, type Block, type Book, type Version } from './api'
import Icon from './Icon.vue'

const props = defineProps<{ pid: string; book: Book; version: Version }>()
defineEmits<{ change: [version: string]; revise: [] }>()
const page = ref(1)
const pages = computed(() => Math.ceil(props.version.block_count / 40))
const error = ref('')
const busy = ref(false)
const items = ref<Block[]>([])
const reader = ref<HTMLElement>()
let serial = 0
async function load() {
  const token = ++serial
  items.value = []
  error.value = ''
  if (!props.version.block_count) return
  busy.value = true
  try {
    const result = await blocks(props.pid, props.version.version_id, page.value)
    if (serial === token) {
      items.value = result.items
      reader.value?.scrollTo(0, 0)
    }
  } catch {
    if (serial === token) error.value = '读取原文失败'
  } finally {
    if (serial === token) busy.value = false
  }
}
watch([page, () => props.version.block_count], load, { immediate: true })
</script>
<template>
  <section class="surface reader">
    <div class="reader-title">
      <h2>原文定位</h2>
      <select
        aria-label="文档版本"
        :value="version.version_id"
        @change="$emit('change', ($event.target as HTMLSelectElement).value)"
      >
        <option v-for="v in book.versions" :key="v.version_id" :value="v.version_id">
          V{{ v.version_no }}{{ v === book.versions[0] ? ' · 最新' : '' }}
        </option>
      </select>
      <button class="outline" @click="$emit('revise')"><Icon name="plus" />上传新版本</button>
    </div>
    <div class="metadata">
      <div>
        <strong>{{ version.original_name }}</strong>
        <p>
          {{ (version.byte_size / 1024).toFixed(1) }} KB · {{ statuses[version.parse_status] }} ·
          {{ version.block_count }} 个原文块
        </p>
      </div>
      <a :href="'/api/projects/' + pid + '/versions/' + version.version_id + '/file'" download
        ><Icon name="download" />原件</a
      >
    </div>
    <div v-if="version.gaps.length" class="gaps">
      <p v-for="(g, i) in version.gaps" :key="i">
        {{ g.page ? '第 ' + g.page + ' 页 · ' : '' }}{{ g.reason }}
      </p>
    </div>
    <div ref="reader" class="blocks">
      <p v-if="busy || version.parse_status === 'parsing'">正在读取原文…</p>
      <div v-if="error" class="error">{{ error }} <button @click="load">重试</button></div>
      <div v-for="block in items" :key="block.id" class="block-row" :data-block-id="block.id">
        <span>{{ position(block.locator) }}</span>
        <p>{{ block.content }}</p>
      </div>
    </div>
    <footer v-if="pages > 1">
      <button :disabled="page === 1" aria-label="上一页" @click="page--">
        <Icon name="left" />
      </button>
      {{ page }} / {{ pages }}
      <button :disabled="page >= pages" aria-label="下一页" @click="page++">
        <Icon name="right" />
      </button>
    </footer>
  </section>
</template>
