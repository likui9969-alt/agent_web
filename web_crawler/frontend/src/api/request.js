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

request.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const msg = error.response?.data?.detail || error.message || '请求失败'
    ElMessage.error(msg)
    return Promise.reject(error)
  }
)

export default request
