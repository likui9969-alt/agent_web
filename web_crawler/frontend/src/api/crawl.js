import request from './request'
import { LOG_TAIL_COUNT } from '@/config/constants'

export function startTask(userInput, taskId = null, forceRefresh = false) {
  return request.post('/crawl/tasks', {
    user_input: userInput,
    task_id: taskId,
    force_refresh: forceRefresh,
  })
}

export function startBatchTasks(userInputs, forceRefresh = false) {
  return request.post('/crawl/tasks/batch', {
    user_inputs: userInputs,
    force_refresh: forceRefresh,
  })
}

export function getTaskStatus(taskId) {
  return request.get(`/crawl/tasks/${taskId}`)
}

export function stopTask(taskId) {
  return request.post(`/crawl/tasks/${taskId}/stop`)
}

export function getTaskLogs(taskId, tail = LOG_TAIL_COUNT) {
  return request.get(`/crawl/tasks/${taskId}/logs`, { params: { tail } })
}

export function listTasks() {
  return request.get('/crawl/tasks')
}
