<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>任务进度</span>
        <el-tag :type="statusType">{{ statusText }}</el-tag>
      </div>
    </template>

    <el-progress
      :percentage="Math.round(progress.percent || 0)"
      :status="progressStatus"
      :stroke-width="18"
    />

    <el-row :gutter="20" class="stat-row">
      <el-col :span="8">
        <el-statistic title="总数" :value="progress.total || 0" />
      </el-col>
      <el-col :span="8">
        <el-statistic title="已完成" :value="progress.completed || 0" />
      </el-col>
      <el-col :span="8">
        <el-statistic title="完成百分比" :value="`${Math.round(progress.percent || 0)}%`" />
      </el-col>
    </el-row>

    <div v-if="error" class="error-box">
      <el-alert :title="error" type="error" :closable="false" show-icon />
    </div>
  </el-card>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  status: String,
  progress: {
    type: Object,
    default: () => ({}),
  },
  error: String,
})

const statusMap = {
  pending: { text: '等待中', type: 'info' },
  running: { text: '运行中', type: 'primary' },
  stopping: { text: '停止中', type: 'warning' },
  completed: { text: '已完成', type: 'success' },
  failed: { text: '失败', type: 'danger' },
  stopped: { text: '已停止', type: 'warning' },
}

const statusText = computed(() => statusMap[props.status]?.text || props.status)
const statusType = computed(() => statusMap[props.status]?.type || 'info')
const progressStatus = computed(() => {
  if (props.status === 'failed') return 'exception'
  if (props.status === 'completed') return 'success'
  return undefined
})
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.stat-row {
  margin-top: 20px;
}
.error-box {
  margin-top: 16px;
}
</style>
