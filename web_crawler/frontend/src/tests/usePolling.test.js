import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { usePolling } from '@/composables/usePolling'

describe('usePolling', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  function makeWrapper(fn, interval, immediate = true) {
    return mount(
      defineComponent({
        setup() {
          usePolling(fn, interval, immediate)
          return () => h('div')
        },
      })
    )
  }

  it('挂载后立即执行一次并周期性执行', async () => {
    const fn = vi.fn().mockResolvedValue(undefined)
    makeWrapper(fn, 1000)

    expect(fn).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1000)
    expect(fn).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(2000)
    expect(fn).toHaveBeenCalledTimes(4)
  })

  it('immediate=false 时不立即执行，但按间隔执行', async () => {
    const fn = vi.fn().mockResolvedValue(undefined)
    makeWrapper(fn, 1000, false)

    expect(fn).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1000)
    expect(fn).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1000)
    expect(fn).toHaveBeenCalledTimes(2)
  })

  it('组件卸载后停止轮询', async () => {
    const fn = vi.fn().mockResolvedValue(undefined)
    const wrapper = makeWrapper(fn, 1000)

    expect(fn).toHaveBeenCalledTimes(1)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(3000)
    expect(fn).toHaveBeenCalledTimes(1)
  })

  it('单个 tick 异常不影响后续 tick', async () => {
    const fn = vi
      .fn()
      .mockRejectedValueOnce(new Error('boom'))
      .mockResolvedValue(undefined)
    makeWrapper(fn, 1000)

    expect(fn).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1000)
    expect(fn).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(1000)
    expect(fn).toHaveBeenCalledTimes(3)
  })
})
