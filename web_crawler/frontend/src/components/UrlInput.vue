<template>
  <div class="hero-input-wrapper">
    <el-input
      v-model="url"
      size="large"
      placeholder="请输入官网 URL，例如 https://www.example.com"
      clearable
      class="hero-input"
      @keyup.enter="handleSubmit"
    >
      <template #prefix>
        <el-icon><Link /></el-icon>
      </template>
    </el-input>
    <el-button
      size="large"
      type="primary"
      :loading="loading"
      class="hero-button"
      @click="handleSubmit"
    >
      <el-icon class="btn-icon"><Search /></el-icon>
      开始抓取
    </el-button>
  </div>
  <div class="force-row">
    <el-checkbox v-model="forceRefresh" size="small">
      强制重抓（忽略历史记录，重新抓取全部页面）
    </el-checkbox>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { Link, Search } from '@element-plus/icons-vue'

defineProps({
  loading: Boolean,
})

const emit = defineEmits(['start'])

const url = ref('')
const forceRefresh = ref(false)

function handleSubmit() {
  const trimmed = url.value.trim()
  if (!trimmed) return
  emit('start', trimmed, forceRefresh.value)
}
</script>

<style scoped>
.hero-input-wrapper {
  display: flex;
  gap: var(--space-md);
  max-width: 720px;
  margin: 0 auto;
}
.force-row {
  max-width: 720px;
  margin: 10px auto 0;
  text-align: left;
  color: rgba(255, 255, 255, 0.85);
}
.force-row :deep(.el-checkbox__label) {
  color: rgba(255, 255, 255, 0.85);
  font-size: 13px;
}
.hero-input {
  flex: 1;
}
.hero-input :deep(.el-input__wrapper) {
  border-radius: var(--radius-base);
  box-shadow: 0 4px 12px rgba(26, 58, 108, 0.1);
  padding-left: 12px;
}
.hero-input :deep(.el-input__inner) {
  font-size: 16px;
  height: 48px;
}
.hero-button {
  border-radius: var(--radius-base);
  padding: 0 28px;
  font-size: 16px;
  font-weight: 600;
}
.btn-icon {
  margin-right: 6px;
}
</style>
