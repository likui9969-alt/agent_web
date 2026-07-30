<template>
  <el-container class="app-container">
    <el-header class="app-header">
      <div class="brand">
        <el-icon size="26" color="var(--color-accent)"><Collection /></el-icon>
        <span>企业官网网页抓取器</span>
      </div>
      <el-menu
        :default-active="$route.path"
        mode="horizontal"
        router
        class="nav-menu"
        :ellipsis="false"
      >
        <el-menu-item index="/">
          <el-icon><HomeFilled /></el-icon>
          <span>首页</span>
        </el-menu-item>
        <el-menu-item index="/pages">
          <el-icon><Document /></el-icon>
          <span>页面记录</span>
        </el-menu-item>
        <el-menu-item index="/files">
          <el-icon><Folder /></el-icon>
          <span>文件浏览</span>
        </el-menu-item>
      </el-menu>
    </el-header>
    <el-main class="app-main">
      <router-view v-slot="{ Component }">
        <transition name="fade" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </el-main>
  </el-container>
</template>

<script setup>
import { Collection, HomeFilled, Document, Folder } from '@element-plus/icons-vue'
</script>

<style scoped>
.app-container {
  min-height: 100vh;
}
.app-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--color-bg-white);
  border-bottom: 1px solid var(--color-border);
  box-shadow: var(--shadow-card);
  padding: 0 var(--space-xl);
  position: sticky;
  top: 0;
  z-index: 100;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 18px;
  font-weight: 700;
  color: var(--color-primary);
  letter-spacing: 0.5px;
}
.nav-menu {
  border-bottom: none;
  --el-menu-item-font-size: 15px;
}
.nav-menu :deep(.el-menu-item) {
  display: flex;
  align-items: center;
  gap: 6px;
}
.app-main {
  background: var(--color-bg);
  padding: var(--space-xl);
}
</style>
