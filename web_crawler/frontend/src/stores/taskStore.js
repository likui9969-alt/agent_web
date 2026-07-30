import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export const useTaskStore = defineStore('task', () => {
  // 当前正在查看/轮询的任务
  const currentTask = ref(null)
  const tasks = ref([])

  const isRunning = computed(() => {
    return ['pending', 'running', 'stopping'].includes(currentTask.value?.status)
  })

  function setCurrentTask(task) {
    currentTask.value = task
  }

  function updateCurrentTask(patch) {
    if (currentTask.value) {
      currentTask.value = { ...currentTask.value, ...patch }
    }
  }

  function addTask(task) {
    tasks.value.unshift(task)
  }

  function upsertTask(task) {
    const idx = tasks.value.findIndex((t) => t.task_id === task.task_id)
    if (idx >= 0) {
      tasks.value[idx] = { ...tasks.value[idx], ...task }
    } else {
      tasks.value.unshift(task)
    }
  }

  return {
    currentTask,
    tasks,
    isRunning,
    setCurrentTask,
    updateCurrentTask,
    addTask,
    upsertTask,
  }
})
