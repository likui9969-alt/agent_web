import { createRouter, createWebHistory } from 'vue-router'
import HomeView from '@/views/HomeView.vue'
import TaskView from '@/views/TaskView.vue'
import PagesView from '@/views/PagesView.vue'
import FilesView from '@/views/FilesView.vue'

const routes = [
  {
    path: '/',
    name: 'Home',
    component: HomeView,
  },
  {
    path: '/task/:taskId',
    name: 'Task',
    component: TaskView,
    props: true,
  },
  {
    path: '/pages',
    name: 'Pages',
    component: PagesView,
  },
  {
    path: '/files',
    name: 'Files',
    component: FilesView,
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
