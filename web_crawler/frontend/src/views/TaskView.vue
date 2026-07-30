<template>
  <div class="task-view">
    <div class="page-header">
      <el-page-header title="返回首页" @back="router.push('/')" />
      <div class="live-indicator" v-if="isAutoRefreshing">
        <span class="pulse-dot"></span>
        <span>自动刷新中</span>
      </div>
    </div>

    <h2 class="page-title">任务：{{ taskId }}</h2>

    <TaskProgress
      :status="taskStore.currentTask?.status"
      :progress="taskStore.currentTask?.progress"
      :error="taskStore.currentTask?.error"
    />

    <!-- 执行时间轴 -->
    <el-card class="timeline-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span>执行流程</span>
        </div>
      </template>
      <el-timeline>
        <el-timeline-item
          v-for="(step, idx) in timelineSteps"
          :key="step.key"
          :type="step.type"
          :icon="step.icon"
          :color="step.color"
          :hollow="step.hollow"
          :timestamp="step.label"
        >
          <div class="timeline-content">{{ step.description }}</div>
        </el-timeline-item>
      </el-timeline>
    </el-card>

    <el-row :gutter="20" class="action-row">
      <el-col>
        <el-button
          type="danger"
          :disabled="!taskStore.isRunning"
          :loading="stopping"
          @click="handleStop"
        >
          停止任务
        </el-button>
      </el-col>
    </el-row>

    <LogViewer :logs="logs" @refresh="fetchLogs" />
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  Download,
  Download as FetchIcon,
  CollectionTag,
  DocumentCopy,
  Brush,
  Document,
  FolderChecked,
  CircleCheck,
} from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useTaskStore } from '@/stores/taskStore'
import { getTaskStatus, stopTask, getTaskLogs } from '@/api/crawl'
import {
  POLL_INTERVAL_TASK_STATUS,
  POLL_INTERVAL_TASK_LOGS,
} from '@/config/constants'
import { usePolling } from '@/composables/usePolling'
import TaskProgress from '@/components/TaskProgress.vue'
import LogViewer from '@/components/LogViewer.vue'

const props = defineProps({
  taskId: String,
})

const router = useRouter()
const taskStore = useTaskStore()

const logs = ref([])
const stopping = ref(false)

const isAutoRefreshing = computed(() =>
  ['pending', 'running', 'stopping'].includes(taskStore.currentTask?.status)
)

const pipelineSteps = [
  { key: 'fetch', label: '抓取页面', description: '下载目标页面原始 HTML', icon: FetchIcon },
  { key: 'classify', label: '页面分类', description: '判断页面类型并选择处理分支', icon: CollectionTag },
  { key: 'extract', label: '内容提取', description: '提取标题、正文、图片等结构化内容', icon: DocumentCopy },
  { key: 'clean', label: '内容清洗', description: '去除噪音、非法内容与重复元素', icon: Brush },
  { key: 'generate', label: '生成 HTML', description: '渲染标准化归档页面', icon: Document },
  { key: 'save', label: '持久化', description: '写入数据库与文件系统', icon: FolderChecked },
  { key: 'validate', label: '结果验证', description: '结构校验与内容一致性检查', icon: CircleCheck },
]

const timelineSteps = computed(() => {
  const status = taskStore.currentTask?.status
  const percent = taskStore.currentTask?.progress?.percent || 0
  const failed = status === 'failed'
  const completed = status === 'completed'

  // 按进度百分比映射当前阶段索引
  const thresholds = [0, 10, 25, 40, 60, 80, 95]
  let currentIdx = thresholds.findIndex((t) => percent <= t)
  if (currentIdx < 0) currentIdx = pipelineSteps.length - 1
  if (completed) currentIdx = pipelineSteps.length

  return pipelineSteps.map((step, idx) => {
    const isDone = completed || idx < currentIdx
    const isCurrent = !completed && !failed && idx === currentIdx
    const isFailed = failed && idx === currentIdx

    if (isFailed) {
      return { ...step, type: 'danger', icon: '', color: '#f56c6c', hollow: false }
    }
    if (isCurrent) {
      return { ...step, type: 'primary', icon: '', color: '#1a3a6c', hollow: true }
    }
    if (isDone) {
      return { ...step, type: 'success', icon: CircleCheck, color: '#67c23a', hollow: false }
    }
    return { ...step, type: 'info', icon: '', color: '#c0c4cc', hollow: true }
  })
})

async function fetchStatus() {
  try {
    const status = await getTaskStatus(props.taskId)
    taskStore.setCurrentTask(status)
  } catch (e) {
    // 请求失败时保留旧状态
  }
}

async function fetchLogs() {
  try {
    const res = await getTaskLogs(props.taskId)
    logs.value = res.logs || []
  } catch (e) {
    logs.value = []
  }
}

async function handleStop() {
  stopping.value = true
  try {
    await stopTask(props.taskId)
    ElMessage.success('已发送停止请求')
    await fetchStatus()
  } finally {
    stopping.value = false
  }
}

watch(
  () => props.taskId,
  () => {
    taskStore.setCurrentTask(null)
    logs.value = []
    fetchStatus()
    fetchLogs()
  },
  { immediate: true }
)

usePolling(fetchStatus, POLL_INTERVAL_TASK_STATUS)
usePolling(fetchLogs, POLL_INTERVAL_TASK_LOGS)
</script>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.page-title {
  font-size: 20px;
  font-weight: 700;
  color: var(--color-text);
  margin: 16px 0 0;
  word-break: break-all;
}
.live-indicator {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--color-success);
  background: rgba(103, 194, 58, 0.1);
  padding: 4px 12px;
  border-radius: 20px;
}
.pulse-dot {
  width: 8px;
  height: 8px;
  background: var(--color-success);
  border-radius: 50%;
  animation: pulse 1.5s infinite;
}
@keyframes pulse {
  0% {
    transform: scale(0.95);
    box-shadow: 0 0 0 0 rgba(103, 194, 58, 0.7);
  }
  70% {
    transform: scale(1);
    box-shadow: 0 0 0 8px rgba(103, 194, 58, 0);
  }
  100% {
    transform: scale(0.95);
    box-shadow: 0 0 0 0 rgba(103, 194, 58, 0);
  }
}

.timeline-card {
  margin-top: var(--space-lg);
}
.timeline-card :deep(.el-card__header) {
  font-weight: 600;
}
.timeline-content {
  font-size: 13px;
  color: var(--color-text-secondary);
}
.action-row {
  margin-top: var(--space-lg);
}
</style>
