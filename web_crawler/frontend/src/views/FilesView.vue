<template>
  <div class="files-view">
    <el-row :gutter="20">
      <el-col :span="6">
        <el-card shadow="never" class="tree-card">
          <template #header>
            <div class="tree-header">
              <span>文件树</span>
              <div class="tree-actions">
                <el-button type="success" size="small" :icon="Download" @click="downloadAll">
                  下载全部
                </el-button>
                <el-button type="danger" size="small" :icon="Delete" @click="confirmClearAll">
                  全部删除
                </el-button>
                <el-button :icon="Refresh" link size="small" @click="loadTree" />
              </div>
            </div>
          </template>
          <FileTree :items="treeItems" @select="handleSelect" />
        </el-card>
      </el-col>
      <el-col :span="18">
        <el-card shadow="never" class="preview-card">
          <template #header>
            <div class="preview-header">
              <span>{{ selectedLabel }}</span>
              <div class="actions">
                <!-- 选中文件：下载 -->
                <el-button
                  v-if="selectedItem && selectedItem.type === 'file'"
                  type="primary"
                  size="small"
                  :icon="Download"
                  @click="openDownload"
                >
                  下载文件
                </el-button>
                <!-- 选中目录：下载此目录(zip) + 删除此目录 -->
                <el-button
                  v-if="selectedItem && selectedItem.type === 'directory'"
                  type="success"
                  size="small"
                  :icon="Download"
                  @click="downloadDir"
                >
                  下载此目录(zip)
                </el-button>
                <el-button
                  v-if="selectedItem && selectedItem.type === 'directory'"
                  type="danger"
                  size="small"
                  :icon="Delete"
                  @click="confirmDeleteDir"
                >
                  删除此目录
                </el-button>
              </div>
            </div>
          </template>
          <div v-if="previewHtml" class="preview-body" v-html="previewHtml" />
          <el-empty v-else description="在左侧选择 HTML 文件进行预览，或选择目录进行下载/删除" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import DOMPurify from 'dompurify'
import { Refresh, Delete } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getFileTree,
  previewFile,
  downloadFileUrl,
  downloadArchiveUrl,
  deleteDirectory,
  clearAll,
} from '@/api/files'
import { ALLOWED_TAGS, ALLOWED_ATTR } from '@/config/constants'
import FileTree from '@/components/FileTree.vue'

const treeItems = ref([])
const selectedItem = ref(null)
const previewHtml = ref('')

const selectedLabel = computed(() => {
  if (!selectedItem.value) return '请选择文件或目录'
  const t = selectedItem.value.type === 'directory' ? '目录' : '文件'
  return `${t}：${selectedItem.value.path}`
})

async function loadTree() {
  try {
    const res = await getFileTree()
    treeItems.value = res.items || []
  } catch (e) {
    treeItems.value = []
  }
}

async function handleSelect(item) {
  selectedItem.value = item
  if (item.type === 'file') {
    if (item.name.endsWith('.html')) {
      try {
        const html = await previewFile(item.path)
        previewHtml.value = DOMPurify.sanitize(html, {
          ALLOWED_TAGS,
          ALLOWED_ATTR,
        })
      } catch (e) {
        previewHtml.value = '<p>预览失败</p>'
      }
    } else {
      previewHtml.value = '<p>仅支持 HTML 文件在线预览，请下载后查看。</p>'
    }
  } else {
    // 目录：清空预览区
    previewHtml.value = ''
  }
}

function openDownload() {
  if (!selectedItem.value) return
  window.open(downloadFileUrl(selectedItem.value.path), '_blank')
}

function downloadAll() {
  if (!treeItems.value.length) {
    ElMessage.warning('当前没有可下载的文件')
    return
  }
  window.open(downloadArchiveUrl(''), '_blank')
}

function downloadDir() {
  if (!selectedItem.value) return
  window.open(downloadArchiveUrl(selectedItem.value.path), '_blank')
}

async function confirmDeleteDir() {
  if (!selectedItem.value) return
  const dirPath = selectedItem.value.path
  const dirName = selectedItem.value.name
  try {
    await ElMessageBox.confirm(
      `确定要删除目录「${dirName}」及其所有内容吗？数据库中该公司的页面记录也会被清除。此操作不可恢复。`,
      '删除确认',
      {
        confirmButtonText: '确定删除',
        cancelButtonText: '取消',
        type: 'warning',
      },
    )
  } catch (e) {
    return // 用户取消
  }

  try {
    const res = await deleteDirectory(dirPath)
    ElMessage.success(`已删除目录，清理 ${res.deleted_db_rows} 条数据库记录`)
    selectedItem.value = null
    previewHtml.value = ''
    await loadTree()
  } catch (e) {
    const detail = e?.response?.data?.detail || e.message
    ElMessage.error(`删除失败：${detail}`)
  }
}

async function confirmClearAll() {
  if (!treeItems.value.length) {
    ElMessage.warning('当前没有可删除的内容')
    return
  }
  try {
    await ElMessageBox.confirm(
      '确定要清空全部输出吗？所有公司的 HTML、JSON 文件和数据库记录都会被永久删除，此操作不可恢复。',
      '清空全部确认',
      {
        confirmButtonText: '确定清空全部',
        cancelButtonText: '取消',
        type: 'error',
      },
    )
  } catch (e) {
    return
  }

  try {
    const res = await clearAll()
    ElMessage.success(`已清空：删除 ${res.deleted_dirs} 个目录/文件，清理 ${res.deleted_db_rows} 条数据库记录`)
    selectedItem.value = null
    previewHtml.value = ''
    await loadTree()
  } catch (e) {
    const detail = e?.response?.data?.detail || e.message
    ElMessage.error(`清空失败：${detail}`)
  }
}

onMounted(() => {
  loadTree()
})
</script>

<style scoped>
.files-view {
  height: calc(100vh - 140px);
}
.tree-card,
.preview-card {
  height: 100%;
}
.tree-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.tree-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.preview-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.preview-body {
  height: calc(100% - 40px);
  overflow: auto;
  background: #fff;
  padding: 16px;
}
</style>
