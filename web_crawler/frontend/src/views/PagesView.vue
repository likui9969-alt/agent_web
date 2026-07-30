<template>
  <div class="pages-view">
    <el-card shadow="never">
      <el-form inline :model="query" @submit.prevent="handleSearch">
        <el-form-item label="任务 ID">
          <el-input v-model="query.task_id" placeholder="任务 ID" clearable />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="query.status" placeholder="全部" clearable style="width: 120px">
            <el-option label="已完成" value="done" />
            <el-option label="失败" value="failed" />
            <el-option label="跳过" value="skipped" />
            <el-option label="待处理" value="pending" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词">
          <el-input v-model="query.q" placeholder="URL / 标题" clearable />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleSearch">查询</el-button>
        </el-form-item>
      </el-form>

      <PageTable :pages="pages" :loading="loading" @detail="openDetail" />

      <el-pagination
        v-model:current-page="query.page"
        v-model:page-size="query.page_size"
        :total="total"
        layout="total, prev, pager, next"
        class="pagination"
        @change="handleSearch"
      />
    </el-card>

    <el-drawer v-model="detailVisible" title="页面详情" size="50%">
      <div v-if="detail" class="detail-box">
        <p><strong>ID:</strong> {{ detail.id }}</p>
        <p><strong>URL:</strong> {{ detail.url }}</p>
        <p><strong>标题:</strong> {{ detail.title }}</p>
        <p><strong>公司:</strong> {{ detail.gsmc }}</p>
        <p><strong>栏目:</strong> {{ detail.ywlx1 }} / {{ detail.ywlx2 }} / {{ detail.ywlx3 }} / {{ detail.ywlx4 }}</p>
        <p><strong>类型:</strong> {{ detail.page_type }}</p>
        <p><strong>状态:</strong> {{ detail.status }}</p>
        <p><strong>文件路径:</strong> {{ detail.file_path }}</p>
        <p><strong>来源说明:</strong> {{ detail.source_note }}</p>
        <p><strong>错误信息:</strong> {{ detail.error_msg || '无' }}</p>
        <el-divider />
        <div v-html="cleanHtml" class="html-preview" />
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import DOMPurify from 'dompurify'
import { listPages, getPageDetail } from '@/api/pages'
import { ALLOWED_TAGS, ALLOWED_ATTR } from '@/config/constants'
import PageTable from '@/components/PageTable.vue'

const query = ref({
  task_id: '',
  status: '',
  q: '',
  page: 1,
  page_size: 20,
})

const pages = ref([])
const total = ref(0)
const loading = ref(false)
const detailVisible = ref(false)
const detail = ref(null)

const cleanHtml = computed(() => {
  if (!detail.value?.html) return ''
  return DOMPurify.sanitize(detail.value.html, {
    ALLOWED_TAGS,
    ALLOWED_ATTR,
  })
})

async function handleSearch() {
  loading.value = true
  try {
    const res = await listPages(query.value)
    pages.value = res.items || []
    total.value = res.total || 0
  } finally {
    loading.value = false
  }
}

async function openDetail(row) {
  try {
    detail.value = await getPageDetail(row.id)
    detailVisible.value = true
  } catch (e) {
    detail.value = null
  }
}

onMounted(() => {
  handleSearch()
})
</script>

<style scoped>
.pages-view {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.pagination {
  margin-top: 16px;
  justify-content: flex-end;
}
.detail-box p {
  margin: 8px 0;
}
.html-preview {
  border: 1px solid #e4e7ed;
  padding: 12px;
  border-radius: 4px;
  background: #fff;
  max-height: 500px;
  overflow: auto;
}
</style>
