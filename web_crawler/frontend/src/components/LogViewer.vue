<template>
  <el-card shadow="never" class="log-card">
    <template #header>
      <div class="card-header">
        <span>任务日志</span>
        <div class="log-toolbar">
          <el-input
            v-model="searchKeyword"
            placeholder="搜索日志"
            clearable
            size="small"
            class="search-input"
          >
            <template #prefix>
              <el-icon><Search /></el-icon>
            </template>
          </el-input>
          <el-select v-model="filterLevel" size="small" class="level-select">
            <el-option label="全部" value="ALL" />
            <el-option label="INFO" value="INFO" />
            <el-option label="WARNING" value="WARNING" />
            <el-option label="ERROR" value="ERROR" />
          </el-select>
          <el-button :icon="Refresh" size="small" @click="$emit('refresh')">
            刷新
          </el-button>
        </div>
      </div>
    </template>

    <div ref="logBox" class="log-box">
      <div v-if="!filteredLogs.length" class="empty-tip">
        {{ logs.length ? '没有匹配的日志' : '暂无日志' }}
      </div>
      <div
        v-for="(item, idx) in filteredLogs"
        :key="item.index"
        class="log-line"
        :class="{ error: item.isError, warning: item.isWarning }"
      >
        <span class="line-no">{{ item.index + 1 }}</span>
        <span class="log-badge" :class="item.levelClass">{{ item.level }}</span>
        <span class="log-text" v-html="highlightText(item.text)"></span>
      </div>
    </div>
  </el-card>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'

const props = defineProps({
  logs: {
    type: Array,
    default: () => [],
  },
})

defineEmits(['refresh'])

const logBox = ref(null)
const filterLevel = ref('ALL')
const searchKeyword = ref('')

const LEVEL_RE = /\|\s*(INFO|WARNING|ERROR|SUCCESS|DEBUG)\s*\|/i

function parseLevel(line) {
  const match = line.match(LEVEL_RE)
  if (!match) return 'INFO'
  return match[1].toUpperCase()
}

const parsedLogs = computed(() => {
  return props.logs.map((text, index) => {
    const level = parseLevel(text)
    return {
      index,
      text,
      level,
      levelClass: level.toLowerCase(),
      isError: level === 'ERROR',
      isWarning: level === 'WARNING',
    }
  })
})

const filteredLogs = computed(() => {
  const keyword = searchKeyword.value.trim().toLowerCase()
  return parsedLogs.value.filter((item) => {
    const levelMatch = filterLevel.value === 'ALL' || item.level === filterLevel.value
    const keywordMatch = !keyword || item.text.toLowerCase().includes(keyword)
    return levelMatch && keywordMatch
  })
})

function highlightText(text) {
  const keyword = searchKeyword.value.trim()
  if (!keyword) return escapeHtml(text)
  const regex = new RegExp(`(${escapeRegExp(keyword)})`, 'gi')
  return escapeHtml(text).replace(
    regex,
    '<mark>$1</mark>'
  )
}

function escapeHtml(text) {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

function escapeRegExp(string) {
  return string.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

watch(
  () => props.logs.length,
  async () => {
    await nextTick()
    if (logBox.value) {
      logBox.value.scrollTop = logBox.value.scrollHeight
    }
  }
)

watch(filteredLogs, async () => {
  await nextTick()
  if (logBox.value) {
    logBox.value.scrollTop = logBox.value.scrollHeight
  }
})
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-sm);
}
.log-toolbar {
  display: flex;
  align-items: center;
  gap: var(--space-sm);
}
.search-input {
  width: 180px;
}
.level-select {
  width: 110px;
}
.log-card :deep(.el-card__header) {
  font-weight: 600;
}
.log-box {
  height: 360px;
  overflow-y: auto;
  background: #1e1e1e;
  color: #d4d4d4;
  padding: 12px 16px;
  font-family: var(--font-mono);
  font-size: 12px;
  border-radius: var(--radius-base);
  line-height: 1.7;
}
.log-line {
  display: flex;
  gap: 10px;
  padding: 2px 0;
  border-radius: var(--radius-sm);
}
.log-line:hover {
  background: rgba(255, 255, 255, 0.05);
}
.log-line.error {
  background: rgba(245, 108, 108, 0.12);
}
.log-line.warning {
  background: rgba(230, 162, 60, 0.1);
}
.line-no {
  color: #6e7681;
  min-width: 36px;
  text-align: right;
  user-select: none;
}
.log-badge {
  min-width: 52px;
  text-align: center;
  padding: 0 6px;
  border-radius: var(--radius-sm);
  font-weight: 600;
  font-size: 11px;
  align-self: flex-start;
}
.log-badge.info {
  color: #9cdcfe;
}
.log-badge.warning {
  color: #dcdcaa;
  background: rgba(220, 220, 170, 0.1);
}
.log-badge.error {
  color: #f48771;
  background: rgba(244, 135, 113, 0.12);
}
.log-badge.success {
  color: #4ec9b0;
}
.log-badge.debug {
  color: #808080;
}
.log-text {
  flex: 1;
  white-space: pre-wrap;
  word-break: break-all;
}
.log-text :deep(mark) {
  background: #c9a96e;
  color: #000;
  border-radius: 2px;
  padding: 0 2px;
}
.empty-tip {
  color: #888;
  text-align: center;
  margin-top: 120px;
}

@media (max-width: 768px) {
  .card-header {
    flex-direction: column;
    align-items: flex-start;
  }
  .log-toolbar {
    width: 100%;
  }
  .search-input {
    flex: 1;
  }
}
</style>
