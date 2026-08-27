import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { setActivePinia, createPinia } from 'pinia'
import { defineComponent, ref } from 'vue'
import { useTaskStore } from '@/stores/taskStore'

const pushMock = vi.fn()
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
}))
vi.mock('@/api/crawl', () => ({
  startTask: vi.fn(),
  startBatchTasks: vi.fn(),
  getTaskStatus: vi.fn().mockResolvedValue({}),
}))
vi.mock('@/composables/usePolling', () => ({
  usePolling: vi.fn(),
}))
vi.mock('@/config/constants', () => ({
  POLL_INTERVAL_HOME: 3000,
}))

import * as crawlApi from '@/api/crawl'
import HomeView from '@/views/HomeView.vue'
import { ElMessage } from 'element-plus'

// 带真实 clear 行为的 BatchUrlInput stub：组件 ref 调用的目标
const BatchUrlInputStub = defineComponent({
  name: 'BatchUrlInput',
  emits: ['batch-start'],
  setup() {
    const text = ref('')
    function clear() {
      text.value = ''
    }
    return { text, clear }
  },
  template: '<div class="stub-batch-input"><input :value="text" /></div>',
})

let pinia

function mountHomeView() {
  return mount(HomeView, {
    global: {
      plugins: [pinia],
      stubs: {
        UrlInput: { name: 'UrlInput', template: '<div class="stub-url-input" />' },
        BatchUrlInput: BatchUrlInputStub,
        'el-collapse': { template: '<div><slot /></div>' },
        'el-collapse-item': { template: '<div><slot /></div>' },
        'el-row': { template: '<div class="el-row"><slot /></div>' },
        'el-col': { template: '<div><slot /></div>' },
        'el-icon': { template: '<span><slot /></span>' },
        'el-tag': { template: '<span><slot /></span>' },
        'el-progress': { template: '<div class="el-progress" />' },
        'el-button': { template: '<button type="button" @click="$emit(\'click\')"><slot /></button>' },
        'el-empty': { template: '<div class="el-empty"><slot name="description" /></div>' },
        DocumentChecked: { template: '<span />' },
        Loading: { template: '<span />' },
        CircleCheck: { template: '<span />' },
        CircleClose: { template: '<span />' },
      },
    },
  })
}

describe('HomeView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    pushMock.mockClear()
    localStorage.clear()
    pinia = createPinia()
    setActivePinia(pinia)
    localStorage.setItem('crawler_tasks', '[]')
  })

  it('无任务时显示空状态', () => {
    const wrapper = mountHomeView()
    expect(wrapper.find('.empty-state').exists()).toBe(true)
    expect(wrapper.find('.task-list-section').exists()).toBe(false)
  })

  it('有任务时渲染任务卡片列表与统计卡', async () => {
    const store = useTaskStore()
    store.addTask({ task_id: 't1', status: 'running', user_input: 'https://a.com' })
    store.addTask({ task_id: 't2', status: 'completed', user_input: 'https://b.com' })
    const wrapper = mountHomeView()
    expect(wrapper.find('.task-list-section').exists()).toBe(true)
    expect(wrapper.findAll('.task-card')).toHaveLength(2)
    expect(wrapper.find('.stat-cards').exists()).toBe(true)
  })

  it('统计卡正确计数 active / completed / failed', async () => {
    const store = useTaskStore()
    store.addTask({ task_id: 't1', status: 'running' })
    store.addTask({ task_id: 't2', status: 'pending' })
    store.addTask({ task_id: 't3', status: 'completed' })
    store.addTask({ task_id: 't4', status: 'failed' })
    const wrapper = mountHomeView()
    const values = wrapper.findAll('.stat-value').map((n) => n.text())
    // 总任务 / 进行中 / 已完成 / 失败
    expect(values).toEqual(['4', '2', '1', '1'])
  })

  it('点击任务卡片跳转到详情页', async () => {
    const store = useTaskStore()
    store.addTask({ task_id: 't1', status: 'completed', user_input: 'https://a.com' })
    const wrapper = mountHomeView()
    await wrapper.find('.task-card').trigger('click')
    expect(pushMock).toHaveBeenCalledWith('/task/t1')
  })

  it('handleStart 调用 startTask 并入 store 再跳转', async () => {
    crawlApi.startTask.mockResolvedValue({ task_id: 'new1', status: 'running' })
    const wrapper = mountHomeView()
    await wrapper.findComponent({ name: 'UrlInput' }).vm.$emit('start', 'https://www.new.com', false)
    await flushPromises()
    expect(crawlApi.startTask).toHaveBeenCalledWith('https://www.new.com', null, false)
    const store = useTaskStore()
    expect(store.tasks[0].task_id).toBe('new1')
    expect(store.tasks[0].user_input).toBe('https://www.new.com')
    expect(pushMock).toHaveBeenCalledWith('/task/new1')
  })

  it('handleStart 勾选强制重抓时透传 forceRefresh=true', async () => {
    crawlApi.startTask.mockResolvedValue({ task_id: 'new2', status: 'running' })
    const wrapper = mountHomeView()
    await wrapper.findComponent({ name: 'UrlInput' }).vm.$emit('start', 'https://www.force.com', true)
    await flushPromises()
    expect(crawlApi.startTask).toHaveBeenCalledWith('https://www.force.com', null, true)
  })

  it('handleBatchStart 处理 tasks + rejected 并清空输入', async () => {
    crawlApi.startBatchTasks.mockResolvedValue({
      data: {
        tasks: [{ task_id: 'b1' }, { task_id: 'b2' }],
        rejected: [{ reason: '超过上限' }],
      },
    })
    const store = useTaskStore()
    const wrapper = mountHomeView()
    // 在 stub 输入框填值，验证批量提交后输入被清空
    const input = wrapper.find('.stub-batch-input input')
    await input.setValue('https://a.com')
    expect(input.element.value).toBe('https://a.com')
    const successSpy = vi.spyOn(ElMessage, 'success').mockImplementation(() => {})
    const warnSpy = vi.spyOn(ElMessage, 'warning').mockImplementation(() => {})
    await wrapper.findComponent({ name: 'BatchUrlInput' }).vm.$emit('batch-start', ['https://a.com'])
    await flushPromises()
    expect(crawlApi.startBatchTasks).toHaveBeenCalledWith(['https://a.com'])
    expect(store.tasks).toHaveLength(2)
    // upsertTask 是 unshift 插入，最后一个任务在最前
    expect(store.tasks.map((t) => t.task_id)).toEqual(['b2', 'b1'])
    expect(successSpy).toHaveBeenCalled()
    expect(warnSpy).toHaveBeenCalled()
    // batchInputRef.value.clear() 被调用 → 输入框被清空
    expect(input.element.value).toBe('')
  })
})
