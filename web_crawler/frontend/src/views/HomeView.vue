<template>
  <div class="home-view">
    <!-- Hero 区 -->
    <div class="hero-section">
      <div class="hero-content">
        <h1 class="hero-title">企业官网内容标准化归档</h1>
        <p class="hero-subtitle">
          输入官网地址，自动发现栏目、提取正文、生成标准化 HTML 归档文件
        </p>
        <UrlInput :loading="starting" @start="handleStart" />

        <!-- 批量提交入口 -->
        <div class="batch-entry">
          <el-collapse v-model="batchCollapsed">
            <el-collapse-item title="批量提交多个公司 URL" name="batch">
              <BatchUrlInput
                ref="batchInputRef"
                :loading="batchStarting"
                @batch-start="handleBatchStart"
              />
            </el-collapse-item>
          </el-collapse>
        </div>
      </div>
    </div>

    <!-- 统计卡 -->
    <el-row :gutter="16" class="stat-cards" v-if="taskStore.tasks.length">
      <el-col :xs="12" :sm="12" :md="6">
        <div class="stat-card">
          <el-icon size="28" color="var(--color-primary)"><DocumentChecked /></el-icon>
          <div class="stat-value">{{ taskStore.tasks.length }}</div>
          <div class="stat-label">总任务</div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="12" :md="6">
        <div class="stat-card">
          <el-icon size="28" color="var(--color-accent)"><Loading /></el-icon>
          <div class="stat-value">{{ activeCount }}</div>
          <div class="stat-label">进行中</div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="12" :md="6">
        <div class="stat-card">
          <el-icon size="28" color="var(--color-success)"><CircleCheck /></el-icon>
          <div class="stat-value">{{ completedCount }}</div>
          <div class="stat-label">已完成</div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="12" :md="6">
        <div class="stat-card">
          <el-icon size="28" color="var(--color-danger)"><CircleClose /></el-icon>
          <div class="stat-value">{{ failedCount }}</div>
          <div class="stat-label">失败</div>
        </div>
      </el-col>
    </el-row>

    <!-- 任务卡片列表 -->
    <div class="task-list-section" v-if="taskStore.tasks.length">
      <div class="section-header">
        <h3>最近任务</h3>
        <el-tag type="info">{{ taskStore.tasks.length }} 个任务</el-tag>
      </div>

      <div class="task-cards">
        <div
          v-for="task in taskStore.tasks"
          :key="task.task_id"
          class="task-card"
          @click="goToTask(task.task_id)"
        >
          <div class="status-strip" :class="task.status"></div>
          <div class="task-card-body">
            <div class="task-main">
              <div class="task-title-row">
                <el-tag :type="statusType(task.status)" effect="dark" round size="small">
                  {{ statusText(task.status) }}
                </el-tag>
                <span class="task-id" :title="task.task_id">{{ task.task_id }}</span>
              </div>
              <div class="task-url" :title="task.user_input">{{ task.user_input }}</div>
              <!-- 失败/丢失原因摘要（error 字段后端已返回） -->
              <div
                v-if="task.status === 'failed' || task.status === 'lost'"
                class="task-error"
                :title="task.error || ''"
              >
                {{ task.error || (task.status === 'lost' ? '后端重启，任务记录丢失' : '任务失败，详情见任务页') }}
              </div>
              <!-- 断点续爬跳过提示（T2a：点卡片进详情页可强制重抓） -->
              <div
                v-if="dbSkippedOf(task) > 0"
                class="task-db-skipped"
                @click.stop="goToTask(task.task_id)"
                title="点击进入详情页强制重抓"
              >
                因历史记录跳过 {{ dbSkippedOf(task) }} 页，点击详情页可强制重抓
              </div>
            </div>

            <div class="task-progress">
              <el-progress
                :percentage="Math.round(task.progress?.percent || 0)"
                :status="progressStatus(task.status)"
                :stroke-width="10"
                :show-text="false"
              />
              <div class="progress-text">
                {{ task.progress?.completed || 0 }} / {{ task.progress?.total || 0 }} 页面
              </div>
            </div>

            <div class="task-meta">
              <span v-if="task.company_name">{{ task.company_name }}</span>
              <span v-else class="text-muted">未知企业</span>
              <el-button link type="primary" @click.stop="goToTask(task.task_id)">
                查看详情
              </el-button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 空状态 -->
    <div class="empty-state" v-else>
      <el-empty description="暂无抓取任务">
        <template #image>
          <svg
            viewBox="0 0 200 160"
            xmlns="http://www.w3.org/2000/svg"
            class="empty-illustration"
          >
            <rect x="20" y="40" width="160" height="110" rx="8" fill="#f0f2f5" />
            <rect x="35" y="60" width="90" height="8" rx="4" fill="#d4d7de" />
            <rect x="35" y="78" width="70" height="8" rx="4" fill="#d4d7de" />
            <rect x="35" y="96" width="110" height="8" rx="4" fill="#d4d7de" />
            <circle cx="155" cy="110" r="22" fill="#1a3a6c" opacity="0.12" />
            <path
              d="M147 110 L153 116 L165 104"
              stroke="#1a3a6c"
              stroke-width="4"
              fill="none"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
        </template>
        <template #description>
          <div class="empty-title">开始你的第一次抓取</div>
          <div class="empty-desc">在上方输入官网 URL，一键生成标准化归档</div>
        </template>
      </el-empty>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  DocumentChecked,
  Loading,
  CircleCheck,
  CircleClose,
} from '@element-plus/icons-vue'
import { useTaskStore } from '@/stores/taskStore'
import { startTask, startBatchTasks, getTaskStatus, listTasks } from '@/api/crawl'
import { POLL_INTERVAL_HOME } from '@/config/constants'
import { usePolling } from '@/composables/usePolling'
import UrlInput from '@/components/UrlInput.vue'
import BatchUrlInput from '@/components/BatchUrlInput.vue'

const router = useRouter()
const taskStore = useTaskStore()

const starting = ref(false)
const batchStarting = ref(false)
const batchCollapsed = ref([])
const batchInputRef = ref(null)
const ACTIVE_STATUSES = ['pending', 'running', 'stopping']

const activeCount = computed(() =>
  taskStore.tasks.filter((t) => ACTIVE_STATUSES.includes(t.status)).length
)
const completedCount = computed(() =>
  taskStore.tasks.filter((t) => t.status === 'completed').length
)
const failedCount = computed(() =>
  taskStore.tasks.filter((t) => t.status === 'failed').length
)

async function handleStart(url, forceRefresh = false) {
  starting.value = true
  try {
    const res = await startTask(url, null, forceRefresh)
    taskStore.addTask({
      task_id: res.task_id,
      status: res.status,
      user_input: url,
      progress: { total: 0, completed: 0, percent: 0 },
    })
    saveTasks()
    router.push(`/task/${res.task_id}`)
  } finally {
    starting.value = false
  }
}

async function handleBatchStart(urls) {
  batchStarting.value = true
  try {
    const res = await startBatchTasks(urls)
    const data = res.data || res
    const tasks = data.tasks || []
    const rejected = data.rejected || []

    // 批量加入任务列表，留在首页展示多任务进度（不跳转详情页）
    tasks.forEach((t, idx) => {
      taskStore.upsertTask({
        task_id: t.task_id,
        status: t.status,
        user_input: urls[idx] || '',
        progress: { total: 0, completed: 0, percent: 0 },
      })
    })
    saveTasks()

    if (tasks.length) {
      ElMessage.success(`已启动 ${tasks.length} 个抓取任务，可在下方查看进度`)
    }
    if (rejected.length) {
      ElMessage.warning(
        `${rejected.length} 个任务被拒绝：${rejected.map((r) => r.reason).join('；')}`
      )
    }
    // 清空输入并收起面板
    batchInputRef.value?.clear?.()
    batchCollapsed.value = []
  } catch (e) {
    ElMessage.error('批量提交失败：' + (e.message || e))
  } finally {
    batchStarting.value = false
  }
}

function goToTask(taskId) {
  router.push(`/task/${taskId}`)
}

// 断点续爬跳过数（T2a：任务卡黄色提示条）
function dbSkippedOf(task) {
  return Number(task.result?.db_skipped_count) || 0
}

const statusMap = {
  pending: { text: '等待中', type: 'info' },
  running: { text: '进行中', type: 'primary' },
  stopping: { text: '停止中', type: 'warning' },
  completed: { text: '已完成', type: 'success' },
  failed: { text: '失败', type: 'danger' },
  stopped: { text: '已停止', type: 'warning' },
  lost: { text: '已丢失（后端重启）', type: 'warning' },
  interrupted: { text: '已中断（服务重启）', type: 'warning' },
}

function statusType(status) {
  return statusMap[status]?.type || 'info'
}

function statusText(status) {
  return statusMap[status]?.text || status
}

function progressStatus(status) {
  if (status === 'failed') return 'exception'
  if (status === 'completed') return 'success'
  return undefined
}

async function refreshTasks() {
  const activeTasks = taskStore.tasks.filter((t) => ACTIVE_STATUSES.includes(t.status))
  for (const task of activeTasks) {
    try {
      const status = await getTaskStatus(task.task_id)
      taskStore.upsertTask({ ...status, user_input: task.user_input })
    } catch (e) {
      // 后端重启后内存任务丢失（404）：标记"已丢失"，停止后续轮询
      if (e.response?.status === 404) {
        taskStore.upsertTask({ task_id: task.task_id, status: 'lost', user_input: task.user_input })
      }
      // 其他错误（如网络抖动）不影响其他任务，下次轮询重试
    }
  }
  if (activeTasks.length) {
    saveTasks()
  }
}

function saveTasks() {
  localStorage.setItem('crawler_tasks', JSON.stringify(taskStore.tasks))
}

// T2c：以服务端任务表为准（GET /api/crawl/tasks），localStorage 仅作离线兜底
async function refreshTaskList() {
  try {
    const remote = await listTasks()
    if (!Array.isArray(remote) || !remote.length) return
    const merged = remote.map((rt) => {
      // 叠加本地缓存的详细字段（progress/result/error/created_at），remote 为准
      const local = taskStore.tasks.find((t) => t.task_id === rt.task_id)
      return local
        ? { ...rt, progress: local.progress, result: local.result, error: local.error, created_at: local.created_at }
        : { ...rt, progress: { total: 0, completed: 0, percent: 0 } }
    })
    taskStore.tasks = merged
    saveTasks()
  } catch (e) {
    // 后端不可达：保留 localStorage 缓存展示
  }
}

onMounted(() => {
  // 先用本地缓存快速首屏，再以后端任务表修正（重启后历史任务仍可见）
  const saved = localStorage.getItem('crawler_tasks')
  if (saved) {
    try {
      taskStore.tasks = JSON.parse(saved)
    } catch (e) {
      // ignore
    }
  }
  refreshTaskList()
})

usePolling(refreshTasks, POLL_INTERVAL_HOME)
</script>

<style scoped>
.hero-section {
  background: linear-gradient(135deg, var(--color-primary) 0%, #0f2444 100%);
  border-radius: var(--radius-base);
  padding: 56px var(--space-xl);
  color: #fff;
  text-align: center;
  box-shadow: var(--shadow-hover);
}
.hero-content {
  max-width: 800px;
  margin: 0 auto;
}
.hero-title {
  font-size: 36px;
  font-weight: 800;
  margin: 0 0 12px;
  letter-spacing: 1px;
}
.hero-subtitle {
  font-size: 16px;
  color: rgba(255, 255, 255, 0.85);
  margin-bottom: 32px;
  line-height: 1.6;
}
.batch-entry {
  margin-top: 20px;
  text-align: left;
}
.batch-entry :deep(.el-collapse) {
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.15);
  border-radius: 8px;
}
.batch-entry :deep(.el-collapse-item__header),
.batch-entry :deep(.el-collapse-item__wrap),
.batch-entry :deep(.el-collapse-item__content) {
  background: transparent;
  color: #fff;
  border-bottom: none;
}
.batch-entry :deep(.el-collapse-item__header) {
  padding: 0 16px;
  font-size: 14px;
}
.batch-entry :deep(.el-collapse-item__content) {
  padding: 16px;
}
.batch-entry :deep(.el-textarea__inner) {
  background: rgba(255, 255, 255, 0.95);
  color: #333;
}

.stat-cards {
  margin-top: var(--space-lg);
}
.stat-card {
  background: var(--color-bg-white);
  border-radius: var(--radius-base);
  box-shadow: var(--shadow-card);
  padding: var(--space-lg);
  text-align: center;
  transition: transform 0.2s, box-shadow 0.2s;
}
.stat-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-hover);
}
.stat-value {
  font-size: 28px;
  font-weight: 700;
  color: var(--color-text);
  margin: 8px 0 2px;
}
.stat-label {
  font-size: 13px;
  color: var(--color-text-secondary);
}

.task-list-section {
  margin-top: var(--space-xl);
}
.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: var(--space-md);
}
.section-header h3 {
  margin: 0;
  font-size: 18px;
  color: var(--color-text);
}

.task-cards {
  display: flex;
  flex-direction: column;
  gap: var(--space-md);
}
.task-card {
  display: flex;
  background: var(--color-bg-white);
  border-radius: var(--radius-base);
  box-shadow: var(--shadow-card);
  overflow: hidden;
  cursor: pointer;
  transition: transform 0.2s, box-shadow 0.2s;
}
.task-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-hover);
}
.status-strip {
  width: 6px;
  flex-shrink: 0;
}
.status-strip.pending,
.status-strip.running {
  background: var(--color-primary);
}
.status-strip.completed {
  background: var(--color-success);
}
.status-strip.failed {
  background: var(--color-danger);
}
.status-strip.stopped,
.status-strip.stopping {
  background: var(--color-warning);
}
.task-card-body {
  flex: 1;
  padding: var(--space-lg);
  display: grid;
  grid-template-columns: 1fr 220px auto;
  gap: var(--space-lg);
  align-items: center;
}
.task-title-row {
  display: flex;
  align-items: center;
  gap: var(--space-sm);
  margin-bottom: var(--space-sm);
}
.task-id {
  font-size: 13px;
  color: var(--color-text-secondary);
  font-family: var(--font-mono);
}
.task-url {
  font-size: 14px;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.task-error {
  font-size: 12px;
  color: var(--color-danger);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}
.task-db-skipped {
  margin-top: 4px;
  font-size: 12px;
  color: var(--color-warning, #e6a23c);
  background: rgba(230, 162, 60, 0.1);
  border-radius: 4px;
  padding: 2px 8px;
  display: inline-block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
  cursor: pointer;
}
.task-progress {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.progress-text {
  font-size: 12px;
  color: var(--color-text-secondary);
  text-align: right;
}
.task-meta {
  display: flex;
  align-items: center;
  gap: var(--space-md);
  font-size: 13px;
  color: var(--color-text-secondary);
  justify-content: flex-end;
}
.text-muted {
  color: var(--color-text-placeholder);
}

.empty-state {
  margin-top: var(--space-xl);
  background: var(--color-bg-white);
  border-radius: var(--radius-base);
  box-shadow: var(--shadow-card);
  padding: 48px;
}
.empty-illustration {
  width: 160px;
  height: 128px;
  margin: 0 auto;
}
.empty-title {
  font-size: 18px;
  font-weight: 600;
  color: var(--color-text);
  margin-bottom: 6px;
}
.empty-desc {
  font-size: 14px;
  color: var(--color-text-secondary);
}

@media (max-width: 768px) {
  .hero-title {
    font-size: 26px;
  }
  .task-card-body {
    grid-template-columns: 1fr;
    gap: var(--space-md);
  }
  .task-meta {
    justify-content: flex-start;
  }
}
</style>
