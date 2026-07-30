<template>
  <el-tree
    :data="items"
    :props="{ label: 'name', children: 'children' }"
    highlight-current
    @node-click="handleNodeClick"
  >
    <template #default="{ node, data }">
      <span class="tree-node">
        <el-icon v-if="data.type === 'directory'" size="16"><Folder /></el-icon>
        <el-icon v-else size="16"><Document /></el-icon>
        <span>{{ node.label }}</span>
      </span>
    </template>
  </el-tree>
</template>

<script setup>
import { Folder, Document } from '@element-plus/icons-vue'

const props = defineProps({
  items: {
    type: Array,
    default: () => [],
  },
})

const emit = defineEmits(['select'])

function handleNodeClick(data) {
  if (data.type === 'file') {
    emit('select', data)
  }
}
</script>

<style scoped>
.tree-node {
  display: flex;
  align-items: center;
  gap: 6px;
}
</style>
