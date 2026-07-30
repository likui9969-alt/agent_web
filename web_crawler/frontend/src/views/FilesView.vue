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
              <span>{{ selectedFile?.path || '请选择文件' }}</span>
              <div v-if="selectedFile" class="actions">
                <el-button type="primary" size="small" @click="openDownload">
                  下载
                </el-button>
              </div>
            </div>
          </template>
          <div v-if="previewHtml" class="preview-body" v-html="previewHtml" />
          <el-empty v-else description="在左侧选择 HTML 文件进行预览" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import DOMPurify from 'dompurify'
import { Refresh, Download } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { getFileTree, previewFile, downloadFileUrl, downloadArchiveUrl } from '@/api/files'
import { ALLOWED_TAGS, ALLOWED_ATTR } from '@/config/constants'
import FileTree from '@/components/FileTree.vue'

const treeItems = ref([])
const selectedFile = ref(null)
const previewHtml = ref('')

async function loadTree() {
  try {
    const res = await getFileTree()
    treeItems.value = res.items || []
  } catch (e) {
    treeItems.value = []
  }
}

async function handleSelect(file) {
  selectedFile.value = file
  if (file.name.endsWith('.html')) {
    try {
      const html = await previewFile(file.path)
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
}

function openDownload() {
  if (!selectedFile.value) return
  window.open(downloadFileUrl(selectedFile.value.path), '_blank')
}

function downloadAll() {
  if (!treeItems.value.length) {
    ElMessage.warning('当前没有可下载的文件')
    return
  }
  // path 留空，后端打包整个输出根目录
  window.open(downloadArchiveUrl(''), '_blank')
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
