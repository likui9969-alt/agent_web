<template>
  <div class="batch-url-input">
    <el-input
      v-model="urlText"
      type="textarea"
      :rows="6"
      :placeholder="placeholder"
      resize="vertical"
    />
    <div class="actions">
      <span class="hint" :class="{ over: urlList.length > maxCount }">
        已识别 {{ urlList.length }} / {{ maxCount }} 个 URL
      </span>
      <el-button
        type="primary"
        :loading="loading"
        :disabled="!urlList.length || urlList.length > maxCount"
        @click="handleBatchStart"
      >
        批量开始抓取
      </el-button>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  loading: { type: Boolean, default: false },
  maxCount: { type: Number, default: 20 },
})

const emit = defineEmits(['batch-start'])

const urlText = ref('')

const placeholder =
  '每行一个公司官网 URL，支持批量提交\n例如：\nhttps://www.company1.com\nhttps://www.company2.com'

const urlList = computed(() =>
  urlText.value
    .split('\n')
    .map((s) => s.trim())
    .filter((s) => s.length > 0)
)

async function handleBatchStart() {
  if (!urlList.value.length) return
  if (urlList.value.length > props.maxCount) return
  emit('batch-start', [...urlList.value])
}

function clear() {
  urlText.value = ''
}

defineExpose({ clear })
</script>

<style scoped>
.batch-url-input {
  width: 100%;
}
.actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12px;
}
.hint {
  font-size: 13px;
  color: var(--color-text-secondary, #909399);
}
.hint.over {
  color: var(--color-danger, #f56c6c);
}
</style>
