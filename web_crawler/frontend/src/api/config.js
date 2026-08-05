import request from './request'

export function getConfig() {
  return request.get('/config')
}

export function updateConfig(config) {
  return request.post('/config', { config })
}
