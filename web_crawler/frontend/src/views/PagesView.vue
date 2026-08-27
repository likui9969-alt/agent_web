<template>
  <div class="pages-view">
    <el-card shadow="never">
      <el-tabs v-model="activeTab">
        <!-- 全部页面：现有查询表单 -->
        <el-tab-pane label="全部页面" name="all">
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
        </el-tab-pane>

        <!-- 待审核（T3 方案 A）：unknown 页面人工决定忽略或重抓 -->
        <el-tab-pane label="待审核" name="review">
          <el-alert
            type="warning"
            :closable="false"
            show-icon
            :title="`共 ${total} 个页面待人工审核`"
            description="页面类型 unknown，无法自动处理。可【忽略】标记跳过，或【重抓】强制重跑该页。"
            class="review-alert"
          />
          <PageTable
            review-mode
            :pages="pages"
            :loading="loading"
            class="review-table"
            @detail="openDetail"
            @ignore="handleIgnore"
            @refetch="handleRefetch"
          />
        </el-tab-pane>
      </el-tabs>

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
import { ref, computed, watch, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import DOMPurify from 'dompurify'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listPages, getPageDetail, ignorePage, refetchPage } from '@/api/pages'
import { ALLOWED_TAGS, ALLOWED_ATTR } from '@/config/constants'
import PageTable from '@/components/PageTable.vue'

const router = useRouter()
const activeTab = ref('all')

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
    const params = { ...query.value }
    // 待审核 Tab：固定 status 筛选，忽略表单状态
    if (activeTab.value === 'review') {
      params.status = 'pending_review'
      params.task_id = ''
      params.q = ''
    }
    const res = await listPages(params)
    pages.value = res.items || []
    total.value = res.total || 0
  } finally {
    loading.value = false
  }
}

function handleTabChange() {
  query.value.page = 1
  handleSearch()
}

async function handleIgnore(row) {
  try {
    await ElMessageBox.confirm(
      `确定忽略该页面吗？将标记为跳过，不再处理。\n${row.url}`,
      '忽略确认',
      { type: 'warning', confirmButtonText: '忽略', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await ignorePage(row.id)
    ElMessage.success('已忽略该页面')
    handleSearch()
  } catch (e) {
    ElMessage.error('忽略失败：' + (e.message || e))
  }
}

async function handleRefetch(row) {
  try {
    await ElMessageBox.confirm(
      `将以强制重抓模式重新抓取该页，产出归档到新目录。\n${row.url}`,
      '重抓确认',
      { type: 'info', confirmButtonText: '重抓', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    const res = await refetchPage(row.id)
    const taskId = res.task_id
    ElMessage.success('已发起重抓任务，跳转到任务详情')
    router.push(`/task/${taskId}`)
  } catch (e) {
    ElMessage.error('重抓失败：' + (e.message || e))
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

watch(
  () => activeTab.value,
  () => handleTabChange()
)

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
.review-alert {
  margin-bottom: 16px;
}
.review-table {
  margin-top: 16px;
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
