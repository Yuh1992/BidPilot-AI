<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import * as api from './api'
import type { Project, Book, Kind } from './api'
import Icon from './Icon.vue'
import BlankSlate from './BlankSlate.vue'
import Reader from './Reader.vue'
import ReviewPanel from './ReviewPanel.vue'
import { pages, type View } from './workspace'
const page = ref<View>('desk')
const help = ref<HTMLDialogElement>()
function showHelp() {
  drawer.value = false
  help.value?.showModal()
}
function navigate(next: View) {
  drawer.value = false
  page.value = next
  window.scrollTo(0, 0)
}

const projects = ref<Project[]>([])
const pid = ref('')
const books = ref<Book[]>([])
const selected = ref('')
const versionId = ref('')
const search = ref('')
const drawer = ref(false)
const busy = ref(false)
const loading = ref(true)
const error = ref('')
const notice = ref('')
const dialog = ref<HTMLDialogElement>()
const mode = ref<'project' | 'upload' | 'revise'>('project')
const name = ref('')
const kind = ref<Kind>('tender')
const file = ref<File>()
const input = ref<HTMLInputElement>()
const formError = ref('')
const project = computed(() => projects.value.find((p) => p.id === pid.value))
const book = computed(() => books.value.find((b) => b.id === selected.value))
const current = computed(() => book.value?.versions.find((v) => v.version_id === versionId.value))
const ready = computed(() =>
  books.value.filter((b) => b.versions.some((v) => v.parse_status === 'ready')),
)
const hasTender = computed(() => ready.value.some((b) => b.kind === 'tender'))
const bidCount = computed(() => ready.value.filter((b) => b.kind !== 'tender').length)
const attention = computed(
  () => books.value.filter((b) => b.versions[0]?.parse_status !== 'ready').length,
)
const filtered = computed(() =>
  projects.value.filter((p) => p.name.toLowerCase().includes(search.value.trim().toLowerCase())),
)
const titles = { project: '新建项目', upload: '上传文档', revise: '上传新版本' }
let serial = 0
let timer: number | undefined
let toast: number | undefined
function message(e: unknown) {
  return e instanceof Error ? e.message : '请求失败，请重试'
}
function pick(b: Book) {
  selected.value = b.id
  versionId.value = b.versions[0]!.version_id
}
function focusRevision(id: string, vid: string) {
  selected.value = id
  versionId.value = vid
  void refresh()
}
async function refresh() {
  const token = ++serial
  clearTimeout(timer)
  try {
    const data = await api.books(pid.value)
    if (token !== serial) return
    books.value = data
    if (!current.value && data.length) pick(book.value || data[0]!)
    error.value = ''
    if (data.some((d) => d.versions.some((v) => v.parse_status === 'parsing')))
      timer = window.setTimeout(refresh, 1400)
  } catch (e) {
    if (token === serial) error.value = message(e)
  } finally {
    if (token === serial) loading.value = false
  }
}
function choose(id: string) {
  drawer.value = false
  if (pid.value !== id) navigate('desk')
  pid.value = id
  localStorage.setItem('bidpilot.project', id)
  books.value = []
  selected.value = versionId.value = ''
  loading.value = true
  void refresh()
}
async function load() {
  error.value = ''
  loading.value = true
  try {
    projects.value = await api.projects()
    const previous = localStorage.getItem('bidpilot.project')
    const first = projects.value.find((p) => p.id === previous) || projects.value[0]
    if (first) choose(first.id)
    else loading.value = false
  } catch (e) {
    error.value = message(e)
    loading.value = false
  }
}
function open(action: typeof mode.value) {
  drawer.value = false
  mode.value = action
  name.value = formError.value = ''
  file.value = undefined
  if (input.value) input.value.value = ''
  kind.value = books.value.some((b) => b.kind === 'tender') ? 'technical' : 'tender'
  dialog.value?.showModal()
}
function selectFile(f?: File) {
  file.value = f
  formError.value = ''
  if (!f) return
  if (!/\.(pdf|docx)$/i.test(f.name) || f.size > 50 * 1024 * 1024 || !f.size) {
    formError.value = '请选择非空的 PDF 或 DOCX，单文件最多 50 MiB'
    file.value = undefined
  } else if (!name.value.trim())
    name.value = f.name
      .replace(/\.[^.]+$/, '')
      .replace(/[-_ ]v\d+$/i, '')
      .slice(0, 100)
}
async function submit() {
  if (busy.value) return
  busy.value = true
  formError.value = ''
  try {
    if (mode.value === 'project') {
      const p = await api.create(name.value.trim())
      projects.value.unshift(p)
      search.value = ''
      navigate('desk')
      choose(p.id)
      notice.value = '项目已创建'
    } else {
      if (!file.value) return
      const body = new FormData()
      body.append('file', file.value)
      if (mode.value === 'upload') {
        body.append('kind', kind.value)
        body.append('label', name.value.trim())
      }
      const result = await api.upload(
        pid.value,
        body,
        mode.value === 'revise' ? selected.value : undefined,
      )
      selected.value = result.book
      versionId.value = result.version
      await refresh()
      notice.value = result.duplicate ? '文件已存在，已定位到原版本' : '文档已提交解析'
    }
    dialog.value?.close()
    clearTimeout(toast)
    toast = window.setTimeout(() => {
      notice.value = ''
    }, 3000)
  } catch (e) {
    formError.value = message(e)
  } finally {
    busy.value = false
  }
}
watch(drawer, (visible) => {
  if (visible) search.value = ''
})
onMounted(load)
onUnmounted(() => {
  serial++
  clearTimeout(timer)
  clearTimeout(toast)
})
</script>

<template>
  <div class="shell" @keydown.esc="drawer = false">
    <button v-if="drawer" class="shade" aria-label="收起侧栏" @click="drawer = false"></button>
    <aside :class="{ shown: drawer }">
      <div class="brand">
        <svg width="34" height="34" viewBox="0 0 36 36" aria-hidden="true">
          <rect width="36" height="36" rx="10" fill="#396ef5" />
          <path d="M9 10h14M9 16h9" stroke="white" stroke-width="2.5" stroke-linecap="round" />
          <path d="m11 23 5 4 11-12" stroke="#75f3d5" stroke-width="3" fill="none" /></svg
        >BidPilot <small>标智 AI</small>
      </div>
      <div class="sections" role="navigation" aria-label="工作区">
        <button
          v-for="(item, k) in pages"
          :key="k"
          :aria-current="page === k ? 'page' : undefined"
          @click="navigate(k)"
        >
          <Icon :name="item.icon" />{{ item.title }}
        </button>
      </div>
      <div class="caption">
        我的项目 <span>{{ projects.length }}</span><button
          aria-label="新建项目"
          title="新建项目"
          @click="open('project')"
        >
          <Icon name="plus" />
        </button>
      </div>
      <label class="search"
        ><Icon name="search" /><input v-model="search" placeholder="搜索项目" aria-label="搜索项目"
      /></label>
      <nav>
        <button
          v-for="p in filtered"
          :key="p.id"
          :class="{ active: pid === p.id }"
          :title="p.name"
          @click="choose(p.id)"
        >
          <Icon name="folder" /><span class="cut">{{ p.name }}</span>
        </button>
        <p v-if="!filtered.length && !loading">{{ search ? '没有匹配的项目' : '尚未创建项目' }}</p>
      </nav>
      <button class="guide" @click="showHelp">
        <Icon name="help" />使用指南<Icon name="right" />
      </button>
      <div class="local">
        <span class="badge-user">本</span>
        <div>本地用户<small>单机工作区</small></div>
      </div>
    </aside>
    <main>
      <header>
        <button class="mobile" aria-label="项目列表" @click="drawer = true">
          <Icon name="menu" />
        </button>
        <span class="crumb">工作空间</span><Icon name="right" /><span>{{ pages[page].title }}</span>
        <template v-if="project"
          ><Icon name="right" /><b class="cut">{{ project.name }}</b></template
        >
        <span class="privacy"><Icon name="shield" />本地处理</span>
        <button class="reload" title="刷新工作区" aria-label="刷新工作区" @click="load">
          <Icon name="refresh" />
        </button>
      </header>
      <div class="body">
        <div v-if="error" class="error" role="alert">
          {{ error }} <button @click="project ? refresh() : load()">重试</button>
        </div>
        <ReviewPanel
          v-if="project && page !== 'desk' && !loading"
          :key="pid"
          :pid="pid"
          :books="books"
          :page="page"
          @navigate="navigate"
          @refresh="focusRevision"
        />
        <template v-else>
          <div class="heading">
            <div>
              <h1>{{ pages[page].title }}</h1>
              <p>{{ project ? project.name : pages[page].intro }}</p>
            </div>
            <button v-if="project" class="primary" @click="open('upload')">
              <Icon name="upload" />上传文档
            </button>
          </div>
          <section v-if="loading" class="surface blank">正在读取工作区…</section>
          <BlankSlate
            v-else-if="!project"
            :page="page"
            @guide="help?.showModal()"
            @create="open('project')"
          />
          <section v-else-if="!books.length" class="surface starter">
            <div class="file-start"><Icon name="folder" /></div>
            <h2>准备项目材料</h2>
            <p>先上传招标文件，再添加商务册、技术册或附件。</p>
            <button class="primary" @click="open('upload')"><Icon name="upload" />选择文件</button>
            <small>PDF / DOCX · 每份不超过 50 MiB</small>
          </section>
          <template v-else>
            <div class="surface readiness">
              <div>
                <Icon name="doc" /><span
                  >招标文件<b>{{ hasTender ? '已就绪' : '待准备' }}</b></span
                >
              </div>
              <div>
                <Icon name="stack" /><span
                  >可用投标分册<b>{{ bidCount }} 册</b></span
                >
              </div>
              <div>
                <Icon :name="attention ? 'alert' : 'shield'" /><span
                  >最新版本<b>{{ attention ? attention + ' 册待核对' : '全部已解析' }}</b></span
                >
              </div>
              <button class="primary" @click="navigate('hub')">
                进入质检中心 <Icon name="arrow" />
              </button>
            </div>
            <div class="panes">
              <section class="surface library">
                <h2>
                  <Icon name="folder" />文档列表 <span>{{ books.length }}</span>
                </h2>
                <div class="book-list">
                  <button
                    v-for="d in books"
                    :key="d.id"
                    class="book"
                    :class="{ chosen: d.id === selected }"
                    @click="pick(d)"
                  >
                    <span
                      class="file-icon"
                      :class="{ pdf: d.versions[0]!.original_name.toLowerCase().endsWith('.pdf') }"
                      ><Icon name="doc"
                    /></span>
                    <span class="book-title"
                      ><strong class="cut" :title="d.label">{{ d.label }}</strong>
                      <small>{{ api.kinds[d.kind] }} · 最新 V{{ d.versions[0]!.version_no }}</small>
                    </span>
                    <span class="status" :class="d.versions[0]!.parse_status">{{
                      api.statuses[d.versions[0]!.parse_status]
                    }}</span>
                  </button>
                </div>
              </section>
              <Reader
                v-if="book && current"
                :key="current.version_id"
                :pid="pid"
                :book="book"
                :version="current"
                @change="versionId = $event"
                @revise="open('revise')"
              />
            </div>
          </template>
        </template>
      </div>
    </main>
    <dialog ref="help" class="help" aria-labelledby="how">
      <div class="dialog-title">
        <h2 id="how">使用指南</h2>
        <button aria-label="关闭指南" @click="help?.close()"><Icon name="close" /></button>
      </div>
      <ol>
        <li v-for="item in pages" :key="item.title">
          <Icon :name="item.icon" />
          <div>
            <strong>{{ item.title }}</strong>
            <p>{{ item.guide }}</p>
          </div>
        </li>
      </ol>
      <p>文件与模型在本机处理。报告含原文摘录，请妥善保存，提交前请人工核验。</p>
    </dialog>
    <div v-if="notice" role="status" class="toast">{{ notice }}</div>
    <dialog ref="dialog" aria-labelledby="dialog-title" @cancel="busy && $event.preventDefault()">
      <form @submit.prevent="submit">
        <div class="dialog-title">
          <h2 id="dialog-title">{{ titles[mode] }}</h2>
          <button type="button" :disabled="busy" aria-label="关闭" @click="dialog?.close()">
            <Icon name="close" />
          </button>
        </div>
        <label v-if="mode === 'project'"
          >项目名称<input
            v-model="name"
            required
            maxlength="120"
            placeholder="例如：青屿园区信息屏采购项目"
        /></label>
        <template v-else>
          <p v-if="mode === 'revise'">为「{{ book?.label }}」追加版本，历史原文将保留。</p>
          <label
            class="drop"
            @dragover.prevent
            @drop.prevent="selectFile($event.dataTransfer?.files[0])"
          >
            <Icon name="upload" />{{ file?.name || '点击选择或将文件拖到这里'
            }}<small>PDF / DOCX · 单文件最多 50 MiB</small>
            <input
              ref="input"
              type="file"
              accept=".pdf,.docx"
              class="sr-only"
              @change="selectFile(input?.files?.[0])"
            />
          </label>
          <template v-if="mode === 'upload'">
            <label
              >文档类型<select v-model="kind">
                <option v-for="(text, key) in api.kinds" :key="key" :value="key">{{ text }}</option>
              </select></label
            >
            <label
              >分册名称<input
                v-model="name"
                required
                maxlength="100"
                placeholder="填写易于识别的名称"
            /></label>
          </template>
        </template>
        <p v-if="formError" class="error" role="alert">{{ formError }}</p>
        <footer>
          <button type="button" class="outline" :disabled="busy" @click="dialog?.close()">
            取消
          </button>
          <button
            class="primary"
            :disabled="busy || (mode !== 'revise' && !name.trim()) || (mode !== 'project' && !file)"
          >
            {{ busy ? '提交中…' : mode === 'project' ? '确认创建' : '确认上传' }}
          </button>
        </footer>
      </form>
    </dialog>
  </div>
</template>
