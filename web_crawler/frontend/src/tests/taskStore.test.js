import { describe, it, expect, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useTaskStore } from '@/stores/taskStore'

describe('taskStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('初始化时任务列表为空且当前任务为 null', () => {
    const store = useTaskStore()
    expect(store.tasks).toEqual([])
    expect(store.currentTask).toBeNull()
    expect(store.isRunning).toBe(false)
  })

  it('addTask 将任务插入列表头部', () => {
    const store = useTaskStore()
    store.addTask({ task_id: 't1', status: 'running' })
    store.addTask({ task_id: 't2', status: 'pending' })
    expect(store.tasks).toHaveLength(2)
    expect(store.tasks[0].task_id).toBe('t2')
  })

  it('upsertTask 更新已有任务而不重复添加', () => {
    const store = useTaskStore()
    store.addTask({ task_id: 't1', status: 'running', progress: 10 })
    store.upsertTask({ task_id: 't1', status: 'completed', progress: 100 })
    expect(store.tasks).toHaveLength(1)
    expect(store.tasks[0].status).toBe('completed')
    expect(store.tasks[0].progress).toBe(100)
  })

  it('upsertTask 为不存在 task_id 新增任务', () => {
    const store = useTaskStore()
    store.upsertTask({ task_id: 't1', status: 'completed' })
    expect(store.tasks).toHaveLength(1)
    expect(store.tasks[0].task_id).toBe('t1')
  })

  it('isRunning 仅在 pending/running/stopping 状态为 true', () => {
    const store = useTaskStore()
    store.setCurrentTask({ task_id: 't1', status: 'pending' })
    expect(store.isRunning).toBe(true)

    store.updateCurrentTask({ status: 'running' })
    expect(store.isRunning).toBe(true)

    store.updateCurrentTask({ status: 'stopping' })
    expect(store.isRunning).toBe(true)

    store.updateCurrentTask({ status: 'completed' })
    expect(store.isRunning).toBe(false)

    store.updateCurrentTask({ status: 'failed' })
    expect(store.isRunning).toBe(false)
  })

  it('updateCurrentTask 在 currentTask 为 null 时不报错', () => {
    const store = useTaskStore()
    store.updateCurrentTask({ status: 'running' })
    expect(store.currentTask).toBeNull()
  })
})
