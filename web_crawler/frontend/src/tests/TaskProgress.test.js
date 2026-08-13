import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import TaskProgress from '@/components/TaskProgress.vue'

function mountTaskProgress(props = {}) {
  return mount(TaskProgress, {
    props,
    global: {
      stubs: {
        'el-card': { template: '<div><slot name="header" /><slot /></div>' },
        'el-tag': { template: '<span :type="$attrs.type"><slot /></span>' },
        'el-progress': { template: '<div class="el-progress" :percentage="$attrs.percentage" :status="$attrs.status"></div>' },
        'el-row': { template: '<div><slot /></div>' },
        'el-col': { template: '<div><slot /></div>' },
        'el-statistic': { template: '<span :title="$attrs.title">{{ $attrs.value }}</span>' },
        'el-alert': { template: '<div class="el-alert">{{ $attrs.title }}</div>' },
      },
    },
  })
}

describe('TaskProgress', () => {
  it.each([
    ['pending', '等待中', 'info'],
    ['running', '运行中', 'primary'],
    ['stopping', '停止中', 'warning'],
    ['completed', '已完成', 'success'],
    ['failed', '失败', 'danger'],
    ['stopped', '已停止', 'warning'],
  ])('状态 %s 映射为文本 %s / 类型 %s', (status, text, type) => {
    const wrapper = mountTaskProgress({ status, progress: {} })
    expect(wrapper.find('span[type]').text()).toBe(text)
    expect(wrapper.find('span[type]').attributes('type')).toBe(type)
  })

  it('unknown 状态直接回显原文', () => {
    const wrapper = mountTaskProgress({ status: 'weird_status', progress: {} })
    expect(wrapper.find('span[type]').text()).toBe('weird_status')
  })

  it('failed 状态进度条为 exception', () => {
    const wrapper = mountTaskProgress({ status: 'failed', progress: { percent: 50 } })
    expect(wrapper.find('.el-progress').attributes('status')).toBe('exception')
  })

  it('completed 状态进度条为 success', () => {
    const wrapper = mountTaskProgress({ status: 'completed', progress: { percent: 100 } })
    expect(wrapper.find('.el-progress').attributes('status')).toBe('success')
  })

  it('running 状态进度条无特殊 status', () => {
    const wrapper = mountTaskProgress({ status: 'running', progress: { percent: 30 } })
    expect(wrapper.find('.el-progress').attributes('status')).toBeUndefined()
  })

  it('百分比取整', () => {
    const wrapper = mountTaskProgress({ status: 'running', progress: { percent: 33.7 } })
    expect(wrapper.find('.el-progress').attributes('percentage')).toBe('34')
  })

  it('存在 error 时渲染错误告警', () => {
    const wrapper = mountTaskProgress({ status: 'failed', progress: {}, error: '抓取异常' })
    expect(wrapper.find('.el-alert').text()).toBe('抓取异常')
  })

  it('无 error 时不渲染告警', () => {
    const wrapper = mountTaskProgress({ status: 'completed', progress: { percent: 100 } })
    expect(wrapper.find('.el-alert').exists()).toBe(false)
  })
})
