import axios from 'axios'
import { ElMessage } from 'element-plus'
import { API_TIMEOUT } from '@/config/constants'

const request = axios.create({
  baseURL: '/api',
  timeout: API_TIMEOUT,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 请求拦截器：自动携带鉴权头
// 通过 Vite 环境变量 VITE_API_KEY 注入（见 .env），不再硬编码 fallback
request.interceptors.request.use((config) => {
  const key = localStorage.getItem('admin_api_key') || import.meta.env.VITE_API_KEY || ''
  if (key) {
    config.headers['X-API-Key'] = key
  }
  return config
})

request.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const msg = error.response?.data?.detail || error.message || '请求失败'
    ElMessage.error(msg)
    return Promise.reject(error)
  }
)

export default request
