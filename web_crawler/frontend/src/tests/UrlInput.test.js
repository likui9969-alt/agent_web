import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import UrlInput from '@/components/UrlInput.vue'

function mountUrlInput(props = {}) {
  return mount(UrlInput, {
    props,
    global: {
      stubs: {
        'el-card': { template: '<div><slot /></div>' },
        'el-form': { template: '<form @submit.prevent><slot /></form>' },
        'el-form-item': { template: '<div><slot /></div>' },
        'el-input': {
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template: '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
        },
        'el-button': { template: '<button type="button" :disabled="$attrs.loading"><slot /></button>' },
      },
    },
  })
}

describe('UrlInput', () => {
  it('输入为空时不触发 start 事件', async () => {
    const wrapper = mountUrlInput()
    await wrapper.find('input').setValue('   ')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('start')).toBeUndefined()
  })

  it('输入非空时触发 start 事件并传递 trim 后的 URL', async () => {
    const wrapper = mountUrlInput()
    await wrapper.find('input').setValue('  https://www.example.com  ')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('start')).toHaveLength(1)
    expect(wrapper.emitted('start')[0]).toEqual(['https://www.example.com'])
  })

  it('回车键提交触发 start 事件', async () => {
    const wrapper = mountUrlInput()
    await wrapper.find('input').setValue('https://www.example.com')
    await wrapper.find('input').trigger('keyup.enter')
    expect(wrapper.emitted('start')).toHaveLength(1)
  })

  it('loading=true 时按钮禁用', () => {
    const wrapper = mountUrlInput({ loading: true })
    expect(wrapper.find('button').attributes('disabled')).toBe('')
  })
})
