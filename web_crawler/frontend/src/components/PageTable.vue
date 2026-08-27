<template>
  <el-table :data="pages" v-loading="loading" stripe border>
    <el-table-column prop="id" label="ID" width="70" />
    <el-table-column prop="url" label="URL" min-width="240" show-overflow-tooltip />
    <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip />
    <el-table-column prop="gsmc" label="公司" width="140" show-overflow-tooltip />
    <el-table-column prop="page_type" label="类型" width="120" />
    <el-table-column prop="status" label="状态" width="100">
      <template #default="{ row }">
        <el-tag :type="statusType(row.status)">{{ row.status }}</el-tag>
      </template>
    </el-table-column>
    <el-table-column prop="file_path" label="文件路径" min-width="240" show-overflow-tooltip />
    <el-table-column label="操作" :width="reviewMode ? 140 : 100" fixed="right">
      <template #default="{ row }">
        <template v-if="reviewMode">
          <el-button link type="warning" @click="$emit('ignore', row)">忽略</el-button>
          <el-button link type="primary" @click="$emit('refetch', row)">重抓</el-button>
        </template>
        <el-button link type="primary" @click="$emit('detail', row)">详情</el-button>
      </template>
    </el-table-column>
  </el-table>
</template>

<script setup>
defineProps({
  pages: {
    type: Array,
    default: () => [],
  },
  loading: Boolean,
  // T3 方案 A：待审核模式——操作列显示【忽略】【重抓】
  reviewMode: Boolean,
})

defineEmits(['detail', 'ignore', 'refetch'])

function statusType(status) {
  const map = {
    done: 'success',
    failed: 'danger',
    skipped: 'info',
    pending: 'warning',
    pending_review: 'warning',
  }
  return map[status] || 'info'
}
</script>
