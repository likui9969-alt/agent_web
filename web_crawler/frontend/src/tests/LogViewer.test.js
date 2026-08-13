import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import LogViewer from '@/components/LogViewer.vue'

function mountLogViewer(logs = []) {
  return mount(LogViewer, {
    props: { logs },
    global: {
      stubs: {
        'el-card': { template: '<div><slot name="header" /><slot /></div>' },
        'el-input': {
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template: '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
        },
        'el-select': {
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template: '<select :value="modelValue" @change="$emit(\'update:modelValue\', $event.target.value)"><slot /></select>',
        },
        'el-option': { template: '<option :value="$attrs.value"><slot /></option>' },
        'el-button': { template: '<button type="button"><slot /></button>' },
        'el-icon': { template: '<span><slot /></span>' },
        Search: { template: '<span>search</span>' },
        Refresh: { template: '<span>refresh</span>' },
      },
    },
  })
}

describe('LogViewer', () => {
  it('无日志时显示空态提示', () => {
    const wrapper = mountLogViewer()
    expect(wrapper.find('.empty-tip').text()).toBe('暂无日志')
  })

  it('渲染日志行与级别徽章', () => {
    const logs = ['2026-01-01 12:00:00 | INFO | 启动任务', '2026-01-01 12:00:01 | ERROR | 抓取失败']
    const wrapper = mountLogViewer(logs)
    const lines = wrapper.findAll('.log-line')
    expect(lines).toHaveLength(2)
    expect(lines[0].find('.log-badge').text()).toBe('INFO')
    expect(lines[1].find('.log-badge').text()).toBe('ERROR')
    expect(lines[1].classes()).toContain('error')
  })

  it('级别正则解析：无级别标记时默认 INFO', () => {
    const wrapper = mountLogViewer(['普通日志行没有级别标记'])
    const badge = wrapper.find('.log-badge')
    expect(badge.text()).toBe('INFO')
  })

  it('按级别下拉过滤日志', async () => {
    const logs = ['| INFO | 普通日志', '| WARNING | 警告', '| ERROR | 错误']
    const wrapper = mountLogViewer(logs)
    await wrapper.find('select').setValue('ERROR')
    const lines = wrapper.findAll('.log-line')
    expect(lines).toHaveLength(1)
    expect(lines[0].find('.log-badge').text()).toBe('ERROR')
  })

  it('搜索关键词过滤并高亮 mark 标签', async () => {
    const logs = ['| INFO | 抓取完成', '| INFO | 解析页面']
    const wrapper = mountLogViewer(logs)
    await wrapper.find('input').setValue('抓取')
    const lines = wrapper.findAll('.log-line')
    expect(lines).toHaveLength(1)
    expect(lines[0].find('mark').text()).toBe('抓取')
  })

  it('搜索无结果时显示"没有匹配的日志"', async () => {
    const wrapper = mountLogViewer(['| INFO | 抓取完成'])
    await wrapper.find('input').setValue('不存在关键词xyz')
    expect(wrapper.find('.empty-tip').text()).toBe('没有匹配的日志')
  })

  it('点击刷新按钮触发 refresh 事件', async () => {
    const wrapper = mountLogViewer(['| INFO | 日志'])
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)
  })

  it('日志变化时自动滚动到底部', async () => {
    const wrapper = mountLogViewer(['| INFO | 第一条'])
    const logBox = wrapper.find('.log-box')
    const setterSpy = vi.spyOn(logBox.element, 'scrollTop', 'set')
    await wrapper.setProps({ logs: ['| INFO | 第一条', '| INFO | 第二条'] })
    await new Promise((r) => setTimeout(r))
    expect(setterSpy).toHaveBeenCalled()
    expect(logBox.element.scrollTop).toBe(logBox.element.scrollHeight)
  })
})
