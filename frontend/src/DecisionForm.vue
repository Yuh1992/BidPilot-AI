<script setup lang="ts">
import { ref } from 'vue'
import { actions, decide, type Detail, type Action, type Decision } from './reviews'
const props = defineProps<{ pid: string; item: Detail }>()
const emit = defineEmits<{ saved: [value: Decision]; refresh: [] }>()
const action = ref<Action>('confirm')
const comment = ref('')
const saving = ref(false)
const error = ref('')
function refresh() {
  emit('refresh')
  error.value = ''
}
async function save() {
  if (saving.value || !comment.value.trim()) return
  saving.value = true
  error.value = ''
  try {
    const value = await decide(props.pid, props.item, action.value, comment.value.trim())
    emit('saved', value)
    comment.value = ''
  } catch (e) {
    error.value = e instanceof Error ? e.message : '提交失败'
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <form @submit.prevent="save">
    <h3>人工核对</h3>
    <div class="options">
      <button
        v-for="(text, k) in actions"
        :key="k"
        type="button"
        :aria-pressed="action === k"
        :disabled="saving"
        @click="action = k"
      >
        {{ text }}
      </button>
    </div>
    <textarea
      v-model="comment"
      rows="2"
      maxlength="2000"
      required
      :disabled="saving"
      aria-label="人工意见"
      placeholder="填写判断依据或需补充的材料（必填）"
    ></textarea>
    <p v-if="error" class="error" role="alert">
      {{ error }}
      <button type="button" @click="refresh">刷新记录</button>
    </p>
    <footer>
      <small>意见按次保存，机器结论保留。</small
      ><button class="primary" :disabled="saving || !comment.trim()">
        {{ saving ? '保存中…' : '保存意见' }}
      </button>
    </footer>
  </form>
</template>
<style scoped>
form {
  border-top: 1px solid var(--line);
  padding: 18px 0 0;
  gap: 12px;
}
h3 {
  font-weight: 600;
}
.options,
footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.options button,
textarea {
  border-radius: 8px;
  border: 1px solid #ced9e7;
  padding: 8px 12px;
  font-size: 14px;
}
.options button[aria-pressed='true'] {
  background: #eef4ff;
  color: var(--blue);
  border-color: #98bafa;
}
textarea {
  width: 100%;
  resize: vertical;
  min-width: 0;
}
footer {
  justify-content: space-between;
  align-items: center;
  color: var(--mute);
}
</style>
