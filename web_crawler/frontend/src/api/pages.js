import request from './request'

export function listPages(params = {}) {
  return request.get('/pages', { params })
}

export function getPageDetail(pageId) {
  return request.get(`/pages/${pageId}`)
}

export function ignorePage(pageId) {
  return request.post(`/pages/${pageId}/ignore`)
}

export function refetchPage(pageId) {
  return request.post(`/pages/${pageId}/refetch`)
}
