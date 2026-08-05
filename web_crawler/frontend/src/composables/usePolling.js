import { onMounted, onUnmounted } from 'vue'

/**
 * 通用轮询 hook。
 *
 * @param {Function} fn 每次轮询执行的异步函数
 * @param {number} interval 轮询间隔（毫秒）
 * @param {boolean} immediate 是否在挂载时立即执行一次，默认 true
 */
export function usePolling(fn, interval, immediate = true) {
  let timer = null

  async function tick() {
    try {
      await fn()
    } catch (e) {
      // 由调用方或 axios 拦截器处理错误
    }
  }

  onMounted(() => {
    if (immediate) tick()
    timer = setInterval(tick, interval)
  })

  onUnmounted(() => {
    if (timer) {
      clearInterval(timer)
      timer = null
    }
  })
}
