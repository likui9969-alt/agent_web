import request from './request'

export function getFileTree(path = '') {
  return request.get('/files/tree', { params: { path } })
}

export function previewFile(path) {
  return request.get('/files/preview', {
    params: { path },
    responseType: 'text',
  })
}

export function downloadFileUrl(path) {
  return `/api/files/download?path=${encodeURIComponent(path)}`
}

export function downloadArchiveUrl(path = '') {
  return `/api/files/download_archive?path=${encodeURIComponent(path)}`
}
