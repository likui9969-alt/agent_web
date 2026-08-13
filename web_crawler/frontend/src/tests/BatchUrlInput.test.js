import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import BatchUrlInput from '@/components/BatchUrlInput.vue'

function mountBatchUrlInput(props = {}) {
  return mount(BatchUrlInput, {
    props,
    global: {
      stubs: {
        'el-input': {
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template: '<textarea :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
        },
        'el-button': {
          props: ['disabled', 'loading'],
          template: '<button type="button" :disabled="disabled || loading"><slot /></button>',
        },
      },
    },
  })
}

describe('BatchUrlInput', () => {
  it('按行切分并过滤空行', async () => {
    const wrapper = mountBatchUrlInput()
    const textarea = wrapper.find('textarea')
    await textarea.setValue('https://www.a.com\n\n  https://www.b.com  \n')
    expect(wrapper.find('.hint').text()).toContain('已识别 2 / 20 个 URL')
  })

  it('点击批量开始触发 batch-start 事件并传递 trim 后的数组', async () => {
    const wrapper = mountBatchUrlInput()
    await wrapper.find('textarea').setValue('  https://www.a.com  \nhttps://www.b.com')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('batch-start')).toHaveLength(1)
    expect(wrapper.emitted('batch-start')[0]).toEqual([
      ['https://www.a.com', 'https://www.b.com'],
    ])
  })

  it('输入为空时按钮禁用且不触发事件', async () => {
    const wrapper = mountBatchUrlInput()
    await wrapper.find('textarea').setValue('   \n  ')
    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('batch-start')).toBeUndefined()
  })

  it('超过 maxCount 时按钮禁用并提示超限', async () => {
    const wrapper = mountBatchUrlInput({ maxCount: 2 })
    await wrapper.find('textarea').setValue('https://a.com\nhttps://b.com\nhttps://c.com')
    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
    expect(wrapper.find('.hint').classes()).toContain('over')
  })

  it('clear() 方法重置文本域', async () => {
    const wrapper = mountBatchUrlInput()
    await wrapper.find('textarea').setValue('https://www.a.com')
    wrapper.vm.clear()
    await wrapper.vm.$nextTick()
    expect(wrapper.find('textarea').element.value).toBe('')
  })

  it('loading=true 时按钮禁用', async () => {
    const wrapper = mountBatchUrlInput({ loading: true })
    await wrapper.find('textarea').setValue('https://www.a.com')
    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
  })
})
