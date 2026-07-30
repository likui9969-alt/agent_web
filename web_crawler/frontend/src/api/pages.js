import request from './request'

export function listPages(params = {}) {
  return request.get('/pages', { params })
}

export function getPageDetail(pageId) {
  return request.get(`/pages/${pageId}`)
}
