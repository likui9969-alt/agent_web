/**
 * 前端全局常量配置。
 */

// 轮询间隔（毫秒）
export const POLL_INTERVAL_HOME = 3000
export const POLL_INTERVAL_TASK_STATUS = 2000
export const POLL_INTERVAL_TASK_LOGS = 3000

// axios 超时（毫秒）
export const API_TIMEOUT = 30000

// 日志 tail 条数
export const LOG_TAIL_COUNT = 200

// DOMPurify 预览 HTML 白名单（页面详情 + 文件预览共用）
export const ALLOWED_TAGS = [
  'div', 'p', 'span', 'img', 'video', 'a',
  'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
  'ul', 'ol', 'li', 'table', 'thead', 'tbody', 'tr', 'td', 'th',
  'br', 'hr', 'b', 'i', 'em', 'strong', 'caption', 'colgroup', 'col',
]

export const ALLOWED_ATTR = ['class', 'src', 'href', 'alt', 'title', 'style']
