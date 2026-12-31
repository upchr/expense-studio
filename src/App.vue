<script setup>
import { ref, reactive, computed, watch, onMounted, onUnmounted } from 'vue'
import { invoke } from '@tauri-apps/api/core'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { open as openDialog } from '@tauri-apps/plugin-dialog'
import iconUrl from './assets/icon.png'
import usageText from '../使用说明.txt?raw'

const isTauri = typeof window !== 'undefined' && !!window.__TAURI_INTERNALS__

function pad(n) { return String(n).padStart(2, '0') }
function todayStr(d = new Date()) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
function dtLocal(d = new Date()) {
  return `${todayStr(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}
function dateAt(base, hour, min = 0, sec = 0) {
  const d = new Date(base)
  d.setHours(hour, min, sec, 0)
  return dtLocal(d)
}

const today = todayStr()
const now = new Date()

function toMinTime(v) {
  return String(v || '').slice(0, 16)
}
function toSecTime(v) {
  const s = String(v || '')
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(s)) return s + ':00'
  return s.slice(0, 19)
}
function applyPrecision(v, prec) {
  return prec === 'sec' ? toSecTime(v) : toMinTime(v)
}

function autoTripStart(platform, startVal, prec = 'min') {
  if (!startVal) return ''
  if (platform === 'gaode') {
    if (!/T\d{2}:\d{2}/.test(startVal)) return ''
    return applyPrecision(startVal, prec)
  }
  const day = String(startVal).slice(0, 10)
  return `${day}T09:00${prec === 'sec' ? ':00' : ''}`
}

function blankTrip(platform, startVal, prec = 'min') {
  const startTime = autoTripStart(platform, startVal, prec) || applyPrecision(dateAt(now, 9, 0, 0), prec)
  return {
    车型: '',
    上车时间: startTime,
    城市: '',
    起点: '',
    终点: '',
    金额: '',
    ...(platform === 'didi' ? { 里程: '', 备注: '' } : {}),
  }
}

function defaultForm(platform) {
  if (platform === 'gaode') {
    const start = dateAt(now, 9, 0, 0)
    return {
      申请日期: today,
      服务商: '',
      行程人手机号: '',
      开始: start,
      结束: dateAt(now, 10, 0, 0),
      rangePrecision: 'sec',
      tripPrecision: 'min',
      billBasePrecision: 'sec',
      withBill: false,
      billBase: '',
      trips: [blankTrip('gaode', start, 'min')],
    }
  }
  return {
    申请日期: today,
    行程人手机号: '',
    开始: today,
    结束: today,
    tripPrecision: 'min',
    billBasePrecision: 'min',
    withBill: false,
    billBase: '',
    trips: [blankTrip('didi', today, 'min')],
  }
}

// mode: itinerary | bill ; platform: gaode | didi (两处共用，左侧仅两个入口)
const mode = ref('itinerary')
const platform = ref('gaode')
const zipEnabled = ref(false)
const previewWidth = ref(400)
try {
  const w = parseInt(localStorage.getItem('expense-preview-width') || '', 10)
  if (w >= 330 && w <= 760) previewWidth.value = w
} catch (e) { /* ignore */ }
const splitDragging = ref(false)
let splitStartX = 0
let splitStartW = 0

function clampPreviewWidth(w) {
  const max = Math.max(330, Math.min(760, window.innerWidth - 270 - 360))
  return Math.min(max, Math.max(330, Math.round(w)))
}
function onSplitStart(e) {
  splitDragging.value = true
  splitStartX = e.clientX
  splitStartW = previewWidth.value
  document.body.style.userSelect = 'none'
  e.preventDefault()
}
function onSplitMove(e) {
  if (!splitDragging.value) return
  previewWidth.value = clampPreviewWidth(splitStartW + (splitStartX - e.clientX))
}
function onSplitEnd() {
  if (!splitDragging.value) return
  splitDragging.value = false
  document.body.style.userSelect = ''
  try { localStorage.setItem('expense-preview-width', String(previewWidth.value)) } catch (e) { /* ignore */ }
}
function onWinResize() {
  previewWidth.value = clampPreviewWidth(previewWidth.value)
}
const shellStyle = computed(() => ({
  gridTemplateColumns: `270px minmax(0, 1fr) ${previewWidth.value}px`,
}))
const splitterStyle = computed(() => ({
  right: Math.max(0, previewWidth.value - 5) + 'px',
}))

const theme = ref('dark')
try {
  const savedTheme = localStorage.getItem('expense-theme')
  if (savedTheme === 'light' || savedTheme === 'dark') theme.value = savedTheme
} catch (e) { /* ignore */ }
watch(theme, (t) => {
  try { localStorage.setItem('expense-theme', t) } catch (e) { /* ignore */ }
  document.documentElement.classList.toggle('light', t === 'light')
  document.documentElement.style.colorScheme = t
}, { immediate: true })
function toggleTheme() {
  theme.value = theme.value === 'dark' ? 'light' : 'dark'
}
const forms = reactive({
  gaode: defaultForm('gaode'),
  didi: defaultForm('didi'),
  bill: { 金额: '', 支付时间: '', 乘车时间: '' },
})
const form = computed(() => (mode.value === 'itinerary' ? forms[platform.value] : forms.bill))
const billForm = computed(() => forms.bill)
const outDir = ref('')
const loading = ref(false)
const error = ref('')
const result = ref(null)
const previewTab = ref('doc')
const toast = ref('')
let toastTimer = null
const aboutOpen = ref(false)
const helpOpen = ref(false)
const appVersion = __APP_VERSION__
const repoUrl = 'https://github.com/upchr/expense-studio'

// ---------------- history ----------------
const historyOpen = ref(false)
const historyList = ref([])
try {
  const raw = localStorage.getItem('expense-history-v1')
  if (raw) {
    const arr = JSON.parse(raw)
    if (Array.isArray(arr)) {
      historyList.value = arr.filter((x) => x && x.id && x.mode && x.platform && x.data).slice(0, 30)
    }
  }
} catch (e) { /* ignore */ }

function cloneData(o) {
  return JSON.parse(JSON.stringify(o))
}
function persistHistory() {
  try { localStorage.setItem('expense-history-v1', JSON.stringify(historyList.value.slice(0, 30))) } catch (e) { /* ignore */ }
}
function historySummary(modeV, platformV, data) {
  if (modeV === 'bill') {
    const plat = platformV === 'gaode' ? '高德打车账单' : '滴滴出行账单'
    const amtRaw = String(data.金额 || '').trim()
    const amt = amtRaw && !amtRaw.startsWith('-') ? '-' + amtRaw : amtRaw
    const t = String(data.支付时间 || '').replace('T', ' ')
    return `${plat} · ${amt || '—'} 元 · ${t.slice(0, 10) || '未填日期'}`
  }
  if (platformV === 'gaode') {
    const svc = String(data.服务商 || '').trim() || '未填服务商'
    const start = String(data.开始 || '').slice(0, 10)
    return `高德行程单 · ${svc} · ${start || '未填日期'} · ${(data.trips || []).length} 单`
  }
  const start = String(data.开始 || '').slice(0, 10)
  const end = String(data.结束 || '').slice(0, 10)
  return `滴滴行程单 · ${start || '—'} 至 ${end || '—'} · ${(data.trips || []).length} 笔`
}
function recordHistory(modeV, platformV, data) {
  try {
    const payload = cloneData(data)
    const sig = JSON.stringify([modeV, platformV, payload])
    const list = historyList.value.filter((item) => item.sig !== sig)
    list.unshift({
      id: Date.now() + '-' + Math.random().toString(36).slice(2, 7),
      ts: Date.now(),
      mode: modeV,
      platform: platformV,
      summary: historySummary(modeV, platformV, payload),
      data: payload,
      sig,
    })
    historyList.value = list.slice(0, 30)
    persistHistory()
  } catch (e) { /* ignore */ }
}
function normalizePrecision(f, plat) {
  if (!f || !f.trips) return f
  if (plat === 'gaode') {
    if (f.rangePrecision !== 'min' && f.rangePrecision !== 'sec') f.rangePrecision = 'sec'
    if (f.tripPrecision !== 'min' && f.tripPrecision !== 'sec') f.tripPrecision = 'min'
    if (f.billBasePrecision !== 'min' && f.billBasePrecision !== 'sec') f.billBasePrecision = 'sec'
    f.开始 = applyPrecision(f.开始, f.rangePrecision)
    f.结束 = applyPrecision(f.结束, f.rangePrecision)
  } else {
    if (f.tripPrecision !== 'min' && f.tripPrecision !== 'sec') f.tripPrecision = 'min'
    if (f.billBasePrecision !== 'min' && f.billBasePrecision !== 'sec') f.billBasePrecision = 'min'
  }
  f.billBase = applyPrecision(f.billBase || '', f.billBasePrecision)
  f.trips = f.trips.map((t) => ({ ...t, 上车时间: applyPrecision(t.上车时间, f.tripPrecision) }))
  return f
}
function applyHistory(entry) {
  try {
    if (entry.mode === 'bill') {
      forms.bill = { ...defaultForm('bill'), ...cloneData(entry.data) }
    } else {
      const merged = { ...defaultForm(entry.platform), ...cloneData(entry.data) }
      forms[entry.platform] = normalizePrecision(merged, entry.platform)
    }
    mode.value = entry.mode
    platform.value = entry.platform
    result.value = null
    error.value = ''
    previewTab.value = entry.mode === 'bill' ? 'bill' : 'doc'
    historyOpen.value = false
    resetView()
    showToast('已带入历史记录')
  } catch (e) {
    showToast('历史记录已损坏，无法带入')
  }
}
function removeHistory(entry, ev) {
  if (ev) ev.stopPropagation()
  historyList.value = historyList.value.filter((x) => x.id !== entry.id)
  persistHistory()
}
function clearHistory() {
  historyList.value = []
  persistHistory()
}
function formatHistoryTime(ts) {
  const d = new Date(ts)
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
function onDocClick(e) {
  if (historyOpen.value && !e.target.closest('.history-wrap')) historyOpen.value = false
}
function onKeyDown(e) {
  if (e.key !== 'Escape') return
  if (helpOpen.value) helpOpen.value = false
  if (aboutOpen.value) aboutOpen.value = false
  if (historyOpen.value) historyOpen.value = false
}

const entries = [
  { label: '行程单', sub: '高德 / 滴滴 · 导出 PDF + 图片' },
  { label: '支付账单', sub: '高德打车 / 滴滴出行 · 账单截图' },
]

const pageTitle = computed(() => {
  if (mode.value === 'bill') return platform.value === 'gaode' ? '高德打车账单' : '滴滴出行账单'
  return platform.value === 'gaode' ? '高德行程单' : '滴滴行程单'
})

const accentVars = computed(() => {
  if (platform.value === 'gaode') {
    return {
      '--accent': '#5b9bff',
      '--accent-2': '#7b7dff',
      '--accent-soft': 'rgba(91,155,255,.14)',
      '--accent-line': 'rgba(91,155,255,.42)',
      '--btn-from': '#5b9bff',
      '--btn-to': '#6f7cff',
      '--btn-ink': '#f4f8ff',
      '--btn-glow': 'rgba(91,155,255,.55)',
      '--btn-spin': 'rgba(244,248,255,.35)',
    }
  }
  return {
    '--accent': '#ff9b52',
    '--accent-2': '#ff6f61',
    '--accent-soft': 'rgba(255,155,82,.14)',
    '--accent-line': 'rgba(255,155,82,.42)',
    '--btn-from': '#ffb765',
    '--btn-to': '#ff6f61',
    '--btn-ink': '#23150a',
    '--btn-glow': 'rgba(255,137,92,.65)',
    '--btn-spin': 'rgba(35,21,10,.28)',
  }
})

function tplPreview(k) {
  return k === 'itinerary' ? './templates/entry-itinerary.png' : './templates/entry-bill.png'
}
const blankPreview = computed(() => {
  if (mode.value === 'itinerary') {
    return platform.value === 'gaode' ? './templates/gaode.png' : './templates/didi.png'
  }
  return platform.value === 'gaode' ? './templates/bill_gaode.png' : './templates/bill_didi.png'
})

const trips = computed(() => form.value.trips || [])
const totalAmount = computed(() => {
  const sum = trips.value.reduce((s, t) => s + (parseFloat(t.金额) || 0), 0)
  return sum.toFixed(2)
})
const totalLabel = computed(() =>
  platform.value === 'gaode'
    ? `共 ${trips.value.length} 单行程，合计 ${totalAmount.value} 元`
    : `共 ${trips.value.length} 笔行程，合计 ${totalAmount.value} 元`
)

function toSpace(v) {
  return String(v || '').trim().replace('T', ' ')
}
function toSpacePrec(v, prec) {
  let s = toSpace(v)
  if (prec === 'min') {
    if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) s = s.slice(0, 16)
  } else {
    if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(s)) s += ':00'
    else s = s.slice(0, 19)
  }
  return s
}
function toSpaceSec(v) {
  let s = toSpace(v)
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(s)) s += ':00'
  return s
}

function parseLocalDT(v) {
  const s = String(v || '').trim()
  if (!s) return null
  const norm = s.includes('T') ? s : s.replace(' ', 'T')
  const d = new Date(norm.length === 10 ? norm + 'T00:00:00' : norm)
  return isNaN(d.getTime()) ? null : d
}

function rangeBounds(f, plat) {
  if (!f || !f.开始 || !f.结束) return null
  const s = plat === 'gaode'
    ? parseLocalDT(f.开始)
    : parseLocalDT(String(f.开始).slice(0, 10) + 'T00:00:00')
  const e = plat === 'gaode'
    ? parseLocalDT(f.结束)
    : parseLocalDT(String(f.结束).slice(0, 10) + 'T23:59:59')
  if (!s || !e) return null
  return { s, e }
}

const rangeError = computed(() => {
  if (mode.value !== 'itinerary') return ''
  const b = rangeBounds(form.value, platform.value)
  if (!b) return ''
  if (b.e.getTime() < b.s.getTime()) {
    return platform.value === 'gaode' ? '结束时间不能早于开始时间' : '结束日期不能早于开始日期'
  }
  return ''
})

const tripErrors = computed(() => {
  if (mode.value !== 'itinerary') return []
  const f = form.value
  const b = rangeBounds(f, platform.value)
  return f.trips.map((t) => {
    if (!t.上车时间) return ''
    const d = parseLocalDT(t.上车时间)
    if (!d) return ''
    if (b) {
      if ((f.tripPrecision || 'min') === 'sec') {
        if (d.getTime() < b.s.getTime()) return '上车时间不能早于行程开始时间'
        if (d.getTime() > b.e.getTime()) return '上车时间不能晚于行程结束时间'
      } else {
        // 到分精度：按分钟粒度比较，避免 09:00 与 09:00:05 被误判
        const sMin = new Date(b.s)
        sMin.setSeconds(0, 0)
        const eMin = new Date(b.e)
        eMin.setSeconds(0, 0)
        if (d.getTime() < sMin.getTime()) return '上车时间不能早于行程开始时间'
        if (d.getTime() > eMin.getTime()) return '上车时间不能晚于行程结束时间'
      }
    }
    return ''
  })
})

const tripMin = computed(() => {
  if (mode.value !== 'itinerary') return undefined
  const f = form.value
  const prec = f.tripPrecision || 'min'
  if (platform.value === 'gaode') {
    return f.开始 ? applyPrecision(f.开始, prec) : undefined
  }
  if (!f.开始) return undefined
  return String(f.开始).slice(0, 10) + (prec === 'sec' ? 'T00:00:00' : 'T00:00')
})
const tripMax = computed(() => {
  if (mode.value !== 'itinerary') return undefined
  const f = form.value
  const prec = f.tripPrecision || 'min'
  if (platform.value === 'gaode') {
    return f.结束 ? applyPrecision(f.结束, prec) : undefined
  }
  if (!f.结束) return undefined
  return String(f.结束).slice(0, 10) + (prec === 'sec' ? 'T23:59:59' : 'T23:59')
})

const billBasePreview = computed(() => {
  if (mode.value !== 'itinerary') return ''
  const f = form.value
  if (platform.value === 'gaode' && f.结束) return toSpacePrec(f.结束, f.rangePrecision)
  return toSpacePrec(f.billBase, f.billBasePrecision)
})
const billOutputName = computed(() => {
  const plat = platform.value === 'gaode' ? '高德打车' : '滴滴出行'
  const t = toSpaceSec(billForm.value.支付时间)
  const date = /^\d{4}-\d{2}-\d{2}/.test(t) ? t.slice(0, 10) : 'YYYY-MM-DD'
  return `${plat}_${date}_账单详情.png`
})

const previewImage = computed(() => {
  if (!result.value) return blankPreview.value
  if (previewTab.value === 'bill' && result.value.billPngDataUrl) return result.value.billPngDataUrl
  return result.value.pngDataUrl
})
const hasBoth = computed(() => !!(result.value && result.value.pdf && result.value.billPng))
const hasZip = computed(() => !!(result.value && result.value.zip))
const currentImage = computed(() => {
  if (!result.value) return ''
  return previewTab.value === 'bill' ? result.value.billPng : result.value.png
})

// ---- canvas zoom / pan ----
const zoom = ref(1)
const panX = ref(0)
const panY = ref(0)
const dragging = ref(false)
let dragStart = { x: 0, y: 0, px: 0, py: 0 }
const paperStyle = computed(() => ({
  transform: `translate(${panX.value}px, ${panY.value}px) scale(${zoom.value})`,
  transition: dragging.value ? 'none' : 'transform 0.12s ease',
}))
function resetView() {
  zoom.value = 1
  panX.value = 0
  panY.value = 0
  dragging.value = false
}
function zoomBy(d) {
  zoom.value = Math.min(4, Math.max(0.5, Math.round((zoom.value + d) * 100) / 100))
  if (zoom.value <= 1) {
    panX.value = 0
    panY.value = 0
  }
}
function onWheel(e) {
  zoomBy(e.deltaY < 0 ? 0.15 : -0.15)
}
function onDragStart(e) {
  if (zoom.value <= 1) return
  dragging.value = true
  dragStart = { x: e.clientX, y: e.clientY, px: panX.value, py: panY.value }
  e.preventDefault()
}
function onDragMove(e) {
  if (!dragging.value) return
  panX.value = dragStart.px + (e.clientX - dragStart.x)
  panY.value = dragStart.py + (e.clientY - dragStart.y)
}
function onDragEnd() {
  dragging.value = false
}
watch(previewImage, () => resetView())

function buildPayload() {
  if (mode.value === 'bill') {
    const b = billForm.value
    if (platform.value === 'gaode') {
      return {
        平台: '高德打车',
        金额: String(b.金额 || '').trim(),
        支付时间: toSpaceSec(b.支付时间),
        乘车时间: toSpaceSec(b.乘车时间),
      }
    }
    return {
      平台: '滴滴出行',
      金额: String(b.金额 || '').trim(),
      支付时间: toSpaceSec(b.支付时间),
    }
  }
  const f = form.value
  const n = f.trips.length
  if (platform.value === 'gaode') {
    return {
      申请日期: f.申请日期,
      服务商: f.服务商.trim(),
      行程人手机号: f.行程人手机号.trim(),
      行程起止日期: {
        开始: toSpacePrec(f.开始, f.rangePrecision),
        结束: toSpacePrec(f.结束, f.rangePrecision),
      },
      行程: f.trips.map((t) => ({
        车型: t.车型.trim(),
        上车时间: toSpacePrec(t.上车时间, f.tripPrecision),
        城市: t.城市.trim(),
        起点: t.起点.trim(),
        终点: t.终点.trim(),
        金额: String(t.金额).trim(),
      })),
      共计: n,
      合计: totalAmount.value,
    }
  }
  return {
    申请日期: f.申请日期,
    行程人手机号: f.行程人手机号.trim(),
    行程起止日期: { 开始: f.开始, 结束: f.结束 },
    行程: f.trips.map((t) => ({
      车型: t.车型.trim(),
      上车时间: toSpacePrec(t.上车时间, f.tripPrecision),
      城市: t.城市.trim(),
      起点: t.起点.trim(),
      终点: t.终点.trim(),
      里程: String(t.里程).trim(),
      金额: String(t.金额).trim(),
      备注: (t.备注 || '').trim(),
    })),
    共计: n,
    合计: totalAmount.value,
    服务商: '滴滴出行',
  }
}

function switchMode(m) {
  if (mode.value === m) return
  mode.value = m
  result.value = null
  error.value = ''
  previewTab.value = m === 'bill' ? 'bill' : 'doc'
}

function switchPlatform(p) {
  if (platform.value === p) return
  platform.value = p
  result.value = null
  error.value = ''
  previewTab.value = mode.value === 'bill' ? 'bill' : 'doc'
}

function addTrip() {
  const list = form.value.trips
  if (list.length >= 10) {
    showToast('最多 10 行行程')
    return
  }
  const prev = list[list.length - 1]
  const row = blankTrip(platform.value, form.value.开始, form.value.tripPrecision)
  if (prev) {
    row.车型 = prev.车型
    row.城市 = prev.城市
  }
  list.push(row)
}

function removeTrip(i) {
  if (form.value.trips.length <= 1) {
    showToast('至少保留 1 行行程')
    return
  }
  form.value.trips.splice(i, 1)
}

function setPrecision(plat, group, val) {
  const f = forms[plat]
  if (!f) return
  if (group === 'billBase') {
    if (f.billBasePrecision === val) return
    f.billBasePrecision = val
    f.billBase = applyPrecision(f.billBase, val)
    return
  }
  if (group === 'range') {
    if (plat !== 'gaode' || f.rangePrecision === val) return
    f.rangePrecision = val
    f.开始 = applyPrecision(f.开始, val)
    f.结束 = applyPrecision(f.结束, val)
    return
  }
  if (f.tripPrecision === val) return
  const oldAuto = autoTripStart(plat, f.开始, f.tripPrecision)
  f.tripPrecision = val
  const newAuto = autoTripStart(plat, f.开始, val)
  f.trips.forEach((t) => {
    if (newAuto && t.上车时间 === oldAuto) t.上车时间 = newAuto
    else t.上车时间 = applyPrecision(t.上车时间, val)
  })
}

function fillSample() {
  if (mode.value === 'itinerary' && platform.value === 'gaode') {
    forms.gaode = {
      申请日期: '2026-12-06',
      服务商: '示例出行',
      行程人手机号: '13800138000',
      开始: '2026-12-06T09:00:05',
      结束: '2026-12-06T21:36:48',
      rangePrecision: 'sec',
      tripPrecision: 'min',
      billBasePrecision: 'sec',
      withBill: false,
      billBase: '',
      trips: [
        { 车型: '特惠快车', 上车时间: '2026-12-06T09:00', 城市: '北京市', 起点: '示例大厦A座', 终点: '示例广场B座', 金额: '88.00' },
        { 车型: '特惠快车', 上车时间: '2026-12-06T18:20', 城市: '北京市', 起点: '示例广场B座', 终点: '示例机场T3', 金额: '46.30' },
        { 车型: '经济型', 上车时间: '2026-12-06T21:10', 城市: '北京市', 起点: '示例机场T3', 终点: '示例大厦A座', 金额: '32.50' },
      ],
    }
  } else if (mode.value === 'itinerary' && platform.value === 'didi') {
    forms.didi = {
      申请日期: '2026-12-07',
      行程人手机号: '13800138000',
      开始: '2026-12-06',
      结束: '2026-12-07',
      tripPrecision: 'min',
      billBasePrecision: 'min',
      withBill: false,
      billBase: '',
      trips: [
        { 车型: '特惠快车', 上车时间: '2026-12-06T08:15', 城市: '北京市', 起点: '示例大厦A座', 终点: '示例广场B座', 里程: '12.3', 金额: '32.10', 备注: '' },
        { 车型: '快车', 上车时间: '2026-12-06T18:40', 城市: '北京市', 起点: '示例广场B座', 终点: '示例机场T3', 里程: '28.5', 金额: '95.00', 备注: '出差' },
        { 车型: '特惠快车', 上车时间: '2026-12-07T07:05', 城市: '北京市', 起点: '示例机场T3', 终点: '示例大厦A座', 里程: '30.1', 金额: '88.80', 备注: '' },
      ],
    }
  } else if (platform.value === 'gaode') {
    forms.bill = { 金额: '23.45', 支付时间: '2026-12-06T10:20:30', 乘车时间: '2026-12-06T09:40:12' }
  } else {
    forms.bill = { 金额: '13.80', 支付时间: '2026-12-06T10:20:30', 乘车时间: '' }
  }
  result.value = null
  error.value = ''
  showToast('已填入示例数据')
}

function showToast(msg) {
  toast.value = msg
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toast.value = '' }, 2400)
}

async function resetDir() {
  if (!isTauri) return
  try {
    outDir.value = await invoke('default_output_dir')
  } catch (e) {
    showToast(String(e))
  }
}

async function chooseDir() {
  if (!isTauri) return
  try {
    const dir = await openDialog({
      directory: true,
      multiple: false,
      title: '选择输出目录',
      defaultPath: outDir.value || undefined,
    })
    if (typeof dir === 'string' && dir) outDir.value = dir
  } catch (e) {
    error.value = String(e)
  }
}

async function generate() {
  if (loading.value) return
  if (!isTauri) {
    error.value = '请通过打包后的桌面程序运行（当前为浏览器预览）'
    return
  }
  error.value = ''

  let reqKind = platform.value
  const payload = buildPayload()
  let withBill = false
  let billBaseTime = ''

  if (mode.value === 'bill') {
    const b = billForm.value
    if (!String(b.金额 || '').trim()) { error.value = '请填写金额'; return }
    if (!String(b.支付时间 || '').trim()) { error.value = '请填写支付时间'; return }
    if (platform.value === 'gaode' && !String(b.乘车时间 || '').trim()) {
      error.value = '高德打车账单需要填写乘车时间'
      return
    }
    reqKind = platform.value === 'gaode' ? 'bill_gaode' : 'bill_didi'
  } else {
    if (rangeError.value) { error.value = rangeError.value; return }
    const badIdx = tripErrors.value.findIndex(Boolean)
    if (badIdx >= 0) {
      error.value = '行程[' + (badIdx + 1) + ']：' + tripErrors.value[badIdx]
      return
    }
    const f = form.value
    withBill = !!f.withBill
    if (withBill) {
      billBaseTime = billBasePreview.value
      if (!billBaseTime) {
        error.value = platform.value === 'gaode'
          ? '请填写行程截止/下车时间后再生成支付截图'
          : '滴滴行程单没有截止时间，请填写下车时间后再生成支付截图'
        return
      }
    }
  }

  const histMode = mode.value
  const histPlatform = platform.value
  const histSnapshot = cloneData(form.value)
  loading.value = true
  try {
    const res = await invoke('generate', {
      kind: reqKind,
      data: payload,
      outDir: outDir.value.trim(),
      withBill,
      billBaseTime,
      withZip: mode.value === 'itinerary' && zipEnabled.value,
    })
    result.value = res
    previewTab.value = res.billPng && !res.pdf ? 'bill' : 'doc'
    recordHistory(histMode, histPlatform, histSnapshot)
    showToast(res.zip ? '已生成并打包 ZIP' : (res.billPng ? '生成成功，含支付账单' : '生成成功'))
  } catch (e) {
    error.value = typeof e === 'string' ? e : (e && e.message) || String(e)
  } finally {
    loading.value = false
  }
}

async function openRepo() {
  if (!isTauri) {
    window.open(repoUrl, '_blank')
    return
  }
  try {
    await invoke('open_url', { url: repoUrl })
  } catch (e) {
    error.value = String(e)
  }
}

async function openFile(p) {
  if (!p || !isTauri) return
  try { await invoke('open_path', { path: p }) } catch (e) { error.value = String(e) }
}
async function openFolder(p) {
  if (!p || !isTauri) return
  try { await invoke('open_folder', { path: p }) } catch (e) { error.value = String(e) }
}

const win = isTauri ? getCurrentWindow() : null
function minimizeWin() { win && win.minimize().catch(() => {}) }
function toggleMax() { win && win.toggleMaximize().catch(() => {}) }
function closeWin() { win && win.close().catch(() => {}) }

watch(outDir, (v) => {
  if (v && v.trim()) {
    try { localStorage.setItem('expense-out-dir', v) } catch (e) { /* ignore */ }
  }
})

onMounted(async () => {
  window.addEventListener('mousemove', onDragMove)
  window.addEventListener('mousemove', onSplitMove)
  window.addEventListener('mouseup', onDragEnd)
  window.addEventListener('mouseup', onSplitEnd)
  window.addEventListener('resize', onWinResize)
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onKeyDown)
  previewWidth.value = clampPreviewWidth(previewWidth.value)
  if (!isTauri) {
    outDir.value = 'C:\\Users\\Public\\Documents\\报销零花钱'
    return
  }
  try {
    const savedOut = localStorage.getItem('expense-out-dir')
    outDir.value = (savedOut && savedOut.trim()) ? savedOut : await invoke('default_output_dir')
  } catch (e) {
    outDir.value = ''
  }
})

onUnmounted(() => {
  window.removeEventListener('mousemove', onDragMove)
  window.removeEventListener('mousemove', onSplitMove)
  window.removeEventListener('mouseup', onDragEnd)
  window.removeEventListener('mouseup', onSplitEnd)
  window.removeEventListener('resize', onWinResize)
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onKeyDown)
})

function syncStartToTrips(f, plat, oldStart, newStart) {
  const prec = f.tripPrecision || 'min'
  const newAuto = autoTripStart(plat, newStart, prec)
  if (!newAuto) return
  const oldAuto = autoTripStart(plat, oldStart, prec)
  f.trips.forEach((t) => {
    if (!t.上车时间 || t.上车时间 === oldAuto) t.上车时间 = newAuto
  })
}
watch(() => forms.gaode.开始, (nv, ov) => {
  if (mode.value === 'itinerary' && platform.value === 'gaode') {
    syncStartToTrips(forms.gaode, 'gaode', ov, nv)
  }
})
watch(() => forms.didi.开始, (nv, ov) => {
  if (mode.value === 'itinerary' && platform.value === 'didi') {
    syncStartToTrips(forms.didi, 'didi', ov, nv)
  }
})

watch(mode, () => { error.value = '' })
</script>

<template>
  <div class="app" :class="{ light: theme === 'light', resizing: splitDragging }" :style="accentVars">
    <header class="titlebar" data-tauri-drag-region>
      <div class="brand" data-tauri-drag-region>
        <img :src="iconUrl" class="brand-icon" alt="" draggable="false" />
        <span class="brand-name">报销零花钱</span>
        <span class="brand-sub">Expense Studio</span>
      </div>
      <div class="win-controls">
        <button class="win-btn help-btn" title="使用说明" @click="helpOpen = true">
          <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="6.2"/><path d="M6.1 6.25a1.95 1.95 0 1 1 2.9 1.72c-.62.36-1 .84-1 1.5v.25"/><circle cx="8" cy="11.75" r="0.55" fill="currentColor" stroke="none"/></svg>
        </button>
        <button class="win-btn github-btn" title="开源仓库与版本" @click="aboutOpen = true">
          <svg width="15" height="15" viewBox="0 0 16 16" fill="currentColor"><path d="M8 1.2a6.8 6.8 0 0 0-2.15 13.25c.34.06.46-.15.46-.33v-1.16c-1.9.41-2.3-.9-2.3-.9-.31-.8-.76-1.01-.76-1.01-.62-.42.05-.41.05-.41.69.05 1.05.71 1.05.71.61 1.05 1.6.75 1.99.57.06-.44.24-.75.43-.92-1.52-.17-3.12-.76-3.12-3.38 0-.75.27-1.36.71-1.84-.07-.17-.31-.87.07-1.81 0 0 .58-.19 1.9.7a6.6 6.6 0 0 1 3.46 0c1.32-.89 1.9-.7 1.9-.7.38.94.14 1.64.07 1.81.44.48.71 1.09.71 1.84 0 2.63-1.61 3.21-3.14 3.38.25.21.47.63.47 1.28v1.89c0 .18.12.4.47.33A6.8 6.8 0 0 0 8 1.2z"/></svg>
        </button>
        <button class="win-btn theme-btn" :title="theme === 'dark' ? '切换为浅色主题' : '切换为深色主题'" @click="toggleTheme">
          <svg v-if="theme === 'dark'" width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round">
            <circle cx="8" cy="8" r="2.7"/>
            <path d="M8 1.6v1.5M8 12.9v1.5M1.6 8h1.5M12.9 8h1.5M3.5 3.5l1 1M11.5 11.5l1 1M12.5 3.5l-1 1M4.5 11.5l-1 1"/>
          </svg>
          <svg v-else width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round">
            <path d="M13.2 9.9A5.6 5.6 0 0 1 6.1 2.8 5.6 5.6 0 1 0 13.2 9.9z"/>
          </svg>
        </button>
        <button class="win-btn" title="最小化" @click="minimizeWin">
          <svg width="12" height="12" viewBox="0 0 12 12"><path d="M2 6h8" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>
        </button>
        <button class="win-btn" title="最大化" @click="toggleMax">
          <svg width="12" height="12" viewBox="0 0 12 12"><rect x="2.2" y="2.2" width="7.6" height="7.6" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>
        </button>
        <button class="win-btn close" title="关闭" @click="closeWin">
          <svg width="12" height="12" viewBox="0 0 12 12"><path d="M2.6 2.6l6.8 6.8M9.4 2.6L2.6 9.4" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>
        </button>
      </div>
    </header>

    <main class="shell" :style="shellStyle">
      <aside class="rail">
        <div class="rail-head">
          <p class="eyebrow">工作台</p>
          <h2>选择功能模块</h2>
          <p class="muted">平台在页面内切换，高德与滴滴界面风格自动跟随。</p>
        </div>

        <button
          v-for="(t, k) in entries"
          :key="t.label"
          class="tpl"
          :class="{ active: (k === 0 ? 'itinerary' : 'bill') === mode }"
          @click="switchMode(k === 0 ? 'itinerary' : 'bill')"
        >
          <div class="thumb">
            <img :src="tplPreview(k === 0 ? 'itinerary' : 'bill')" :alt="t.label" draggable="false" />
            <span class="thumb-fade"></span>
          </div>
          <div class="tpl-meta">
            <div class="tpl-title">
              <span class="swatch" :style="{ background: 'var(--accent)' }"></span>
              <span>{{ t.label }}</span>
            </div>
            <p>{{ t.sub }}</p>
          </div>
          <span class="check" v-if="(k === 0 ? 'itinerary' : 'bill') === mode">
            <svg width="12" height="12" viewBox="0 0 12 12"><path d="M2.5 6.4l2.3 2.3 4.7-5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </span>
        </button>

        <div class="rail-foot">
          <div class="tip-card">
            <div class="tip-title">
              <svg width="14" height="14" viewBox="0 0 14 14"><path d="M2.5 2.5h6l3 3v6h-9z" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/><path d="M8.5 2.5v3h3" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>
              命名规则
            </div>
            <p>行程单：<code>&lt;服务商&gt;_&lt;开始日期&gt;_行程单</code>；账单：<code>&lt;平台&gt;_&lt;支付日期&gt;_账单详情</code>；含账单时打包为 ZIP。</p>
          </div>
          <div class="tip-card">
            <div class="tip-title">
              <svg width="14" height="14" viewBox="0 0 14 14"><circle cx="7" cy="7" r="5" fill="none" stroke="currentColor" stroke-width="1.2"/><path d="M7 4.6v2.7l1.8 1.1" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/></svg>
              时间精度
            </div>
            <p v-if="mode === 'itinerary' && platform === 'gaode'">起止时间与上车时间可在卡片上选择「到分 / 到秒」。</p>
            <p v-else-if="mode === 'itinerary'">上车时间可在卡片上选择「到分 / 到秒」，星期自动计算。</p>
            <p v-else>账单时间精确到秒，按平台版式重排。</p>
          </div>
        </div>
      </aside>

      <section class="form-panel">
        <div class="panel-head">
          <div>
            <p class="eyebrow">数据录入</p>
            <h1>{{ pageTitle }}</h1>
          </div>
          <div class="head-actions">
            <div class="history-wrap">
              <button class="ghost small history-btn" :class="{ active: historyOpen }" @click.stop="historyOpen = !historyOpen">
                <svg width="13" height="13" viewBox="0 0 14 14"><path d="M2.2 7a4.8 4.8 0 1 0 1.4-3.4M2.2 2.7v2.5h2.5" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linecap="round" stroke-linejoin="round"/><path d="M7 4.4v2.9l1.9 1.1" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linecap="round" stroke-linejoin="round"/></svg>
                历史填入
                <span v-if="historyList.length" class="hist-badge">{{ historyList.length }}</span>
              </button>
              <div v-if="historyOpen" class="history-panel" @click.stop>
                <div class="history-head">
                  <span>历史填入</span>
                  <button v-if="historyList.length" class="hist-clear" @click="clearHistory">清空</button>
                </div>
                <div v-if="!historyList.length" class="history-empty">暂无历史记录<br>成功生成一次后会自动保存在这里</div>
                <div v-else class="history-list">
                  <div v-for="h in historyList" :key="h.id" class="history-item">
                    <button class="hist-main" @click="applyHistory(h)">
                      <span class="hist-sum">{{ h.summary }}</span>
                      <span class="hist-time">{{ formatHistoryTime(h.ts) }} · 点击带入</span>
                    </button>
                    <button class="hist-del" title="删除这条历史" @click="removeHistory(h, $event)">×</button>
                  </div>
                </div>
              </div>
            </div>
            <button class="ghost small" @click="fillSample">
              <svg width="13" height="13" viewBox="0 0 14 14"><path d="M7 2.2l1.3 3.1 3.3.3-2.5 2.2.8 3.2L7 9.3 4.1 11l.8-3.2L2.4 5.6l3.3-.3z" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linejoin="round"/></svg>
              填入示例
            </button>
          </div>
        </div>

        <div class="scroll">
          <!-- ============ 行程单 ============ -->
          <template v-if="mode !== 'bill'">
            <div class="card">
              <div class="card-title"><span class="step">01</span> 平台与基本信息</div>
              <div class="field platform-field">
                <span>平台</span>
                <div class="seg">
                  <button type="button" :class="{ active: platform === 'gaode' }" @click="switchPlatform('gaode')">高德</button>
                  <button type="button" :class="{ active: platform === 'didi' }" @click="switchPlatform('didi')">滴滴</button>
                </div>
              </div>
              <div class="grid-3">
                <label class="field">
                  <span>申请日期</span>
                  <input type="date" v-model="form.申请日期" />
                </label>
                <label class="field">
                  <span>行程人手机号</span>
                  <input type="tel" maxlength="11" v-model="form.行程人手机号" placeholder="11 位手机号" />
                </label>
                <label class="field" v-if="platform === 'gaode'">
                  <span>服务商</span>
                  <input v-model="form.服务商" list="services" placeholder="例如：示例出行" />
                  <datalist id="services">
                    <option value="示例出行"></option>
                    <option value="星云出行"></option>
                    <option value="极光出行"></option>
                  </datalist>
                </label>
                <label class="field" v-else>
                  <span>服务商</span>
                  <input value="滴滴出行" disabled />
                </label>
              </div>
            </div>

            <div class="card">
              <div class="card-title">
                <span class="step">02</span> 行程起止
                <div v-if="platform === 'gaode'" class="prec-pick" role="radiogroup" aria-label="行程起止时间精度">
                  <span class="prec-label">时间精度</span>
                  <label :class="{ active: form.rangePrecision === 'sec' }">
                    <input type="radio" name="gaode-range-prec" value="sec" :checked="form.rangePrecision === 'sec'" @change="setPrecision('gaode', 'range', 'sec')" />到秒
                  </label>
                  <label :class="{ active: form.rangePrecision === 'min' }">
                    <input type="radio" name="gaode-range-prec" value="min" :checked="form.rangePrecision === 'min'" @change="setPrecision('gaode', 'range', 'min')" />到分
                  </label>
                </div>
              </div>
              <div class="grid-2">
                <label class="field">
                  <span>开始{{ platform === 'gaode' ? (form.rangePrecision === 'sec' ? '时间（到秒）' : '时间（到分）') : '日期' }}</span>
                  <input v-if="platform === 'gaode'" :key="'range-start-' + form.rangePrecision" type="datetime-local" :step="form.rangePrecision === 'sec' ? 1 : 60" v-model="form.开始" />
                  <input v-else type="date" v-model="form.开始" />
                </label>
                <label class="field">
                  <span>结束{{ platform === 'gaode' ? (form.rangePrecision === 'sec' ? '时间（到秒）' : '时间（到分）') : '日期' }}</span>
                  <input v-if="platform === 'gaode'" :key="'range-end-' + form.rangePrecision" type="datetime-local" :step="form.rangePrecision === 'sec' ? 1 : 60" v-model="form.结束" :min="form.开始 || undefined" :class="{ invalid: !!rangeError }" />
                  <input v-else type="date" v-model="form.结束" :min="form.开始 || undefined" :class="{ invalid: !!rangeError }" />
                </label>
              </div>
              <p v-if="rangeError" class="field-error">{{ rangeError }}</p>
              <p class="hint">{{ platform === 'gaode' ? '高德行程单的起止时间按所选精度写入：到秒如 2026-12-06 09:00:05，到分如 2026-12-06 09:00。' : '滴滴行程单的起止只写到日期，星期由每行上车时间自动计算。' }}</p>
            </div>

            <div class="card">
              <div class="card-title">
                <span class="step">03</span> 行程明细
                <div class="prec-pick" role="radiogroup" aria-label="上车时间精度">
                  <span class="prec-label">上车时间</span>
                  <label :class="{ active: form.tripPrecision === 'min' }">
                    <input type="radio" :name="platform + '-trip-prec'" value="min" :checked="form.tripPrecision === 'min'" @change="setPrecision(platform, 'trip', 'min')" />到分
                  </label>
                  <label :class="{ active: form.tripPrecision === 'sec' }">
                    <input type="radio" :name="platform + '-trip-prec'" value="sec" :checked="form.tripPrecision === 'sec'" @change="setPrecision(platform, 'trip', 'sec')" />到秒
                  </label>
                </div>
                <span class="count">{{ form.trips.length }} / 10 行</span>
              </div>

              <div v-for="(t, i) in form.trips" :key="i" class="trip">
                <div class="trip-head">
                  <span class="idx">{{ i + 1 }}</span>
                  <span class="route">{{ t.起点 || '起点' }}<span class="arrow">→</span>{{ t.终点 || '终点' }}</span>
                  <button class="del" title="删除此行" @click="removeTrip(i)">
                    <svg width="13" height="13" viewBox="0 0 14 14"><path d="M2.6 4h8.8M5.4 4V2.8h3.2V4M3.7 4l.5 7h5.6l.5-7" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linecap="round" stroke-linejoin="round"/></svg>
                  </button>
                </div>
                <div class="trip-grid">
                  <label class="field span-3">
                    <span>车型</span>
                    <input v-model="t.车型" placeholder="例如：特惠快车" />
                  </label>
                  <label class="field span-4">
                    <span>上车时间（到{{ form.tripPrecision === 'sec' ? '秒' : '分' }}）</span>
                    <input type="datetime-local" :step="form.tripPrecision === 'sec' ? 1 : 60" :key="'trip-time-' + platform + '-' + form.tripPrecision" v-model="t.上车时间" :min="tripMin" :max="tripMax" :class="{ invalid: !!tripErrors[i] }" />
                  </label>
                  <label class="field span-2">
                    <span>城市</span>
                    <input v-model="t.城市" placeholder="例如：北京市" />
                  </label>
                  <label class="field span-3">
                    <span>金额（元）</span>
                    <input v-model="t.金额" inputmode="decimal" placeholder="0.00" />
                  </label>
                  <label class="field span-6">
                    <span>起点</span>
                    <input v-model="t.起点" placeholder="上车地点" />
                  </label>
                  <label class="field" :class="platform === 'didi' ? 'span-4' : 'span-6'">
                    <span>终点</span>
                    <input v-model="t.终点" placeholder="下车地点" />
                  </label>
                  <template v-if="platform === 'didi'">
                    <label class="field span-2">
                      <span>里程（公里）</span>
                      <input v-model="t.里程" inputmode="decimal" placeholder="0.0" />
                    </label>
                    <label class="field span-12">
                      <span>备注（可选）</span>
                      <input v-model="t.备注" placeholder="留空则不显示" />
                    </label>
                  </template>
                </div>
                <p v-if="tripErrors[i]" class="field-error">{{ tripErrors[i] }}</p>
              </div>

              <button class="add" :disabled="form.trips.length >= 10" @click="addTrip">
                <svg width="13" height="13" viewBox="0 0 14 14"><path d="M7 2.5v9M2.5 7h9" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>
                添加一行行程
              </button>

              <div class="summary">
                <span class="summary-label">合计预览</span>
                <span class="summary-text">{{ totalLabel }}</span>
              </div>
            </div>

            <div class="card">
              <div class="card-title"><span class="step">04</span> 支付账单（可选）</div>
              <label class="toggle-row">
                <input type="checkbox" class="toggle-input" v-model="form.withBill" />
                <div class="toggle-text">
                  <b>同时生成{{ platform === 'gaode' ? '高德打车' : '滴滴出行' }}支付宝账单详情</b>
                  <p>金额取行程单合计，支付时间 = {{ platform === 'gaode' ? '行程截止时间' : '下车时间' }} + 随机 0–5 分钟。</p>
                </div>
              </label>

              <div v-if="form.withBill" class="bill-box">
                <div class="bill-facts">
                  <div><span>渠道</span><b>{{ platform === 'gaode' ? '高德打车' : '滴滴出行' }}</b></div>
                  <div><span>金额</span><b>-{{ totalAmount }} 元</b></div>
                  <div><span>基准时间</span><b>{{ billBasePreview || '待填写' }}</b></div>
                </div>
                <template v-if="platform === 'gaode' && toSpace(form.结束)">
                  <p class="hint">基准时间取自行程起止的结束时间，支付时间会在其上加 0–5 分钟随机值。</p>
                </template>
                <template v-else>
                  <div class="field" style="margin-top: 10px">
                    <div class="field-head">
                      <span>{{ platform === 'gaode' ? '行程截止 / 下车时间（必填）' : '下车时间（必填）' }}</span>
                      <div class="prec-pick" role="radiogroup" aria-label="下车时间精度">
                        <span class="prec-label">时间精度</span>
                        <label :class="{ active: form.billBasePrecision === 'sec' }">
                          <input type="radio" :name="platform + '-billbase-prec'" value="sec" :checked="form.billBasePrecision === 'sec'" @change="setPrecision(platform, 'billBase', 'sec')" />到秒
                        </label>
                        <label :class="{ active: form.billBasePrecision === 'min' }">
                          <input type="radio" :name="platform + '-billbase-prec'" value="min" :checked="form.billBasePrecision === 'min'" @change="setPrecision(platform, 'billBase', 'min')" />到分
                        </label>
                      </div>
                    </div>
                    <input :key="'billbase-' + platform + '-' + form.billBasePrecision" type="datetime-local" :step="form.billBasePrecision === 'min' ? 60 : 1" v-model="form.billBase" />
                  </div>
                  <p class="hint">{{ platform === 'gaode' ? '行程截止时间未填写完整，请手动输入下车/截止时间。' : '滴滴行程单没有截止时间，请填写下车时间；支付时间会在其上加 0–5 分钟随机值。' }}</p>
                </template>
                <p class="hint">是否打包由右侧「压缩 ZIP」勾选控制：勾选后 PDF、图片与账单截图会合并为一个压缩包。</p>
              </div>
            </div>
          </template>

          <!-- ============ 独立支付账单 ============ -->
          <template v-else>
            <div class="card">
              <div class="card-title"><span class="step">01</span> 平台与金额</div>
              <div class="field">
                <span>平台</span>
                <div class="seg">
                  <button type="button" :class="{ active: platform === 'gaode' }" @click="switchPlatform('gaode')">高德</button>
                  <button type="button" :class="{ active: platform === 'didi' }" @click="switchPlatform('didi')">滴滴</button>
                </div>
              </div>
              <label class="field" style="margin-top: 12px">
                <span>金额（元，自动按支出显示负号）</span>
                <input v-model="billForm.金额" inputmode="decimal" placeholder="23.45" />
              </label>
              <p class="hint">直接填 23.45 或 -23.45 均可，账单会自动显示为 -23.45；高德打车可同时修改乘车时间，滴滴出行账单只有金额与支付时间。</p>
            </div>

            <div class="card">
              <div class="card-title"><span class="step">02</span> 时间信息</div>
              <div class="grid-2">
                <label class="field">
                  <span>支付时间（到秒）</span>
                  <input type="datetime-local" step="1" v-model="billForm.支付时间" />
                </label>
                <label class="field" v-if="platform === 'gaode'">
                  <span>乘车时间（到秒）</span>
                  <input type="datetime-local" step="1" v-model="billForm.乘车时间" />
                </label>
              </div>
              <p class="hint">{{ platform === 'gaode' ? '高德打车账单可改三项：金额、支付时间、乘车时间。' : '滴滴出行账单可改两项：金额、支付时间。' }}</p>
              <div class="summary" style="margin-top: 14px">
                <span class="summary-label">输出文件</span>
                <span class="summary-text">{{ billOutputName }}</span>
              </div>
            </div>
          </template>
        </div>
      </section>

      <aside class="preview">
        <div class="preview-head">
          <div>
            <p class="eyebrow">输出预览</p>
            <h2>{{ result ? '生成结果' : (mode === 'bill' ? '账单模板' : '空白模板') }}</h2>
          </div>
          <span class="badge"><i></i>{{ mode === 'bill' ? 'PNG' : '150 DPI' }}</span>
        </div>

        <div class="preview-tabs" v-if="hasBoth">
          <button :class="{ active: previewTab === 'doc' }" @click="previewTab = 'doc'">行程单</button>
          <button :class="{ active: previewTab === 'bill' }" @click="previewTab = 'bill'">支付账单</button>
        </div>

        <div class="canvas" :class="{ grabbing: dragging, zoomed: zoom > 1.01 }" @wheel.prevent="onWheel" @mousedown="onDragStart" @dblclick="resetView">
          <img :src="previewImage" class="paper" :class="{ dim: !result }" :style="paperStyle" alt="输出预览" draggable="false" />
          <div v-if="!result" class="paper-tag">{{ mode === 'bill' ? '账单模板 · 生成后显示成品' : '生成后显示成品预览' }}</div>
          <div class="zoom-hud" @mousedown.stop>
            <button type="button" title="缩小" @click="zoomBy(-0.25)">−</button>
            <button type="button" class="zoom-val" title="重置为 100%" @click="resetView">{{ Math.round(zoom * 100) }}%</button>
            <button type="button" title="放大" @click="zoomBy(0.25)">+</button>
          </div>
          <div class="canvas-hint">滚轮缩放 · 双击重置</div>
        </div>

        <div class="out-block">
          <label class="out-label">输出目录</label>
          <div class="out-row">
            <input v-model="outDir" placeholder="输出文件夹路径" />
            <button class="ghost" title="从文件夹树选择输出目录" @click="chooseDir">选择</button>
            <button class="ghost" @click="resetDir">默认</button>
          </div>
        </div>

        <div class="gen-row">
          <button class="primary" :disabled="loading" @click="generate">
            <span v-if="loading" class="spinner"></span>
            <svg v-else width="16" height="16" viewBox="0 0 16 16"><path d="M8 2v8m0 0l-3-3m3 3l3-3M2.8 12.2h10.4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
            {{ loading ? '正在生成…' : (mode === 'bill' ? '生成账单截图' : (form.withBill ? '生成行程单 + 账单' : '生成 PDF + 图片')) }}
          </button>
          <label v-if="mode === 'itinerary'" class="zip-check" :class="{ active: zipEnabled }" title="将生成的 PDF、图片（及支付账单截图）打包为一个 ZIP">
            <input type="checkbox" v-model="zipEnabled" />
            <span>压缩 ZIP</span>
          </label>
        </div>

        <div v-if="error" class="error-box">
          <svg width="15" height="15" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M8 5v3.5M8 10.8v.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>
          <span>{{ error }}</span>
        </div>

        <div v-if="result" class="result-box">
          <div class="result-name">
            <svg width="14" height="14" viewBox="0 0 14 14"><path d="M2.5 2.5h6l3 3v6h-9z" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/><path d="M8.5 2.5v3h3" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>
            <span>{{ result.zip ? result.name : (previewTab === 'bill' && result.billPng ? result.billPlatform + '支付账单截图' : result.name) }}</span>
          </div>
          <div v-if="result.billPng" class="result-meta">
            {{ result.billPlatform }} · {{ result.billAmount }} 元 · 支付时间 {{ result.billPayTime }}<span v-if="result.zip"> · 已打包 ZIP</span>
          </div>
          <div v-else-if="result.zip" class="result-meta">已压缩 ZIP · 含行程单 PDF 与图片</div>
          <div class="actions">
            <template v-if="hasZip">
              <button class="ghost" @click="openFile(result.zip)">打开压缩包</button>
              <button class="ghost" @click="openFolder(result.zip)">打开文件夹</button>
            </template>
            <template v-else>
              <button v-if="previewTab === 'doc' && result.pdf" class="ghost" @click="openFile(result.pdf)">打开 PDF</button>
              <button class="ghost" @click="openFile(currentImage)">{{ previewTab === 'bill' ? '打开支付截图' : '打开图片' }}</button>
              <button class="ghost" @click="openFolder(currentImage)">打开文件夹</button>
            </template>
          </div>
          <p class="saved-path" :title="result.zip ? result.zip : currentImage">{{ result.zip ? result.zip : currentImage }}</p>
        </div>
      </aside>
      <div class="splitter" :class="{ dragging: splitDragging }" :style="splitterStyle" title="左右拖动调节数据录入与预览宽度" @mousedown="onSplitStart"></div>
    </main>

    <transition name="fade">
      <div v-if="helpOpen" class="modal-mask" @click.self="helpOpen = false">
        <div class="about-modal help-modal">
          <button class="modal-close" title="关闭" @click="helpOpen = false">×</button>
          <div class="help-head">
            <div class="help-title">使用说明</div>
            <div class="help-ver">报销零花钱 v{{ appVersion }}</div>
          </div>
          <div class="help-body">
            <pre class="help-text">{{ usageText }}</pre>
          </div>
        </div>
      </div>
    </transition>

    <transition name="fade">
      <div v-if="aboutOpen" class="modal-mask" @click.self="aboutOpen = false">
        <div class="about-modal">
          <button class="modal-close" title="关闭" @click="aboutOpen = false">×</button>
          <div class="about-logo">
            <svg width="26" height="26" viewBox="0 0 16 16" fill="currentColor"><path d="M8 1.2a6.8 6.8 0 0 0-2.15 13.25c.34.06.46-.15.46-.33v-1.16c-1.9.41-2.3-.9-2.3-.9-.31-.8-.76-1.01-.76-1.01-.62-.42.05-.41.05-.41.69.05 1.05.71 1.05.71.61 1.05 1.6.75 1.99.57.06-.44.24-.75.43-.92-1.52-.17-3.12-.76-3.12-3.38 0-.75.27-1.36.71-1.84-.07-.17-.31-.87.07-1.81 0 0 .58-.19 1.9.7a6.6 6.6 0 0 1 3.46 0c1.32-.89 1.9-.7 1.9-.7.38.94.14 1.64.07 1.81.44.48.71 1.09.71 1.84 0 2.63-1.61 3.21-3.14 3.38.25.21.47.63.47 1.28v1.89c0 .18.12.4.47.33A6.8 6.8 0 0 0 8 1.2z"/></svg>
          </div>
          <h3>报销零花钱</h3>
          <p class="about-sub">Expense Studio · 开源仓库</p>
          <div class="about-rows">
            <div class="about-row">
              <span>当前版本</span>
              <b>v{{ appVersion }}</b>
            </div>
            <div class="about-row">
              <span>开源地址</span>
              <button type="button" class="repo-link" :title="'在浏览器中打开 ' + repoUrl" @click="openRepo">{{ repoUrl }}</button>
            </div>
          </div>
          <p class="about-note">点击仓库地址可在浏览器中打开</p>
        </div>
      </div>
    </transition>

    <transition name="toast">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </transition>
  </div>
</template>
