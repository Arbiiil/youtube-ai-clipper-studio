const API_BASE = './api'

export function resolveMediaUrl(url) {
  if (!url) return ''
  if (url.startsWith('/api/')) return `.${url}`
  return url
}

export async function fetchJobs() {
  const res = await fetch(`${API_BASE}/jobs`)
  if (!res.ok) throw new Error('Failed to fetch jobs')
  return res.json()
}

export async function fetchJob(jobId) {
  const res = await fetch(`${API_BASE}/jobs/${jobId}`)
  if (!res.ok) throw new Error('Job not found')
  return res.json()
}

export async function createJob(payload) {
  const res = await fetch(`${API_BASE}/jobs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to create job')
  }
  return res.json()
}

export async function deleteJob(jobId) {
  const res = await fetch(`${API_BASE}/jobs/${jobId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error('Failed to delete job')
  return res.json()
}

export async function uploadVideo(file, onProgress) {
  const formData = new FormData()
  formData.append('file', file)

  const res = await fetch(`${API_BASE}/upload`, {
    method: 'POST',
    body: formData,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Upload failed')
  }
  return res.json()
}

export async function fetchSettings() {
  const res = await fetch(`${API_BASE}/settings`)
  if (!res.ok) throw new Error('Failed to fetch settings')
  return res.json()
}

export async function updateSettings(payload) {
  const res = await fetch(`${API_BASE}/settings`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error('Failed to update settings')
  return res.json()
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/health`)
  if (!res.ok) throw new Error('Health check failed')
  return res.json()
}

export async function fetchReady() {
  const res = await fetch(`${API_BASE}/ready`)
  return res.json()
}

export async function testGeminiModels(payload = {}) {
  const res = await fetch(`${API_BASE}/settings/test-gemini`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Gagal mengetes model Gemini')
  }
  return res.json()
}

function filterYoutubeNetscapeCookies(rawText) {
  const text = String(rawText || '').replace(/^\uFEFF/, '').replace(/\r\n/g, '\n')
  const lines = text.split('\n')
  const ytHostRe = /^(?:[a-z0-9-]+\.)*(?:youtube\.com|youtu\.be)$/i
  const kept = ['# Netscape HTTP Cookie File']
  const nowSec = Math.floor(Date.now() / 1000)

  for (const rawLine of lines) {
    const line = rawLine.trimEnd()
    if (!line.trim()) continue
    if (line.startsWith('#') && !line.startsWith('#HttpOnly_')) continue
    const clean = line.startsWith('#HttpOnly_') ? line.slice('#HttpOnly_'.length) : line
    const fields = clean.split('\t')
    if (fields.length !== 7) continue
    const [domain, subdomains, path, secure, expires] = fields
    const host = domain.replace(/^\./, '').toLowerCase()
    if (!ytHostRe.test(host)) continue
    if (subdomains !== 'TRUE' && subdomains !== 'FALSE') continue
    if ((subdomains === 'TRUE') !== domain.startsWith('.')) continue
    if (secure !== 'TRUE' && secure !== 'FALSE') continue
    if (!path.startsWith('/')) continue
    const expNum = Number(expires || 0)
    if (!Number.isNaN(expNum) && expNum > 0 && expNum <= nowSec) continue
    kept.push(line)
  }

  if (kept.length <= 1) {
    throw new Error('Tidak ditemukan cookie youtube.com yang aktif. Pastikan Anda ekspor cookies saat membuka youtube.com.')
  }
  return { content: kept.join('\n') + '\n', count: kept.length - 1 }
}

export async function changeYoutubeCookies(fileOrText) {
  let res
  let filteredCount = 0
  if (fileOrText) {
    const raw = typeof fileOrText === 'string' ? fileOrText : await fileOrText.text()
    const filtered = filterYoutubeNetscapeCookies(raw)
    filteredCount = filtered.count
    res = await fetch(`${API_BASE}/settings/youtube-cookies`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: filtered.content }),
    })
  } else {
    res = await fetch(`${API_BASE}/settings/youtube-cookies`, { method: 'DELETE' })
  }
  if (!res.ok) {
    const errBody = await res.json().catch(() => ({}))
    const error = new Error(errBody.detail || `YouTube cookies request failed (HTTP ${res.status})`)
    error.status = res.status
    throw error
  }
  const data = await res.json()
  return { ...data, filteredCount }
}

export function createSSEConnection(jobId, onMessage) {
  const eventSource = new EventSource(`${API_BASE}/jobs/${jobId}/status`)

  eventSource.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data)
      onMessage(data)
    } catch (e) {
      console.error('SSE parse error:', e)
    }
  }

  eventSource.onerror = () => {
    eventSource.close()
  }

  return eventSource
}

// ---- Pre-Render Review & Quick Hook Editor ----
export async function fetchJobCandidates(jobId) {
  const res = await fetch(`${API_BASE}/jobs/${jobId}/candidates`)
  if (!res.ok) throw new Error('Failed to fetch candidates')
  return res.json()
}

export async function submitJobReview(jobId, clips) {
  const res = await fetch(`${API_BASE}/jobs/${jobId}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ clips }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to submit review')
  }
  return res.json()
}

export async function updateClipHook(jobId, rank, hookPayload) {
  const res = await fetch(`${API_BASE}/jobs/${jobId}/clips/${rank}/hook`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(hookPayload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to update hook')
  }
  return res.json()
}

// ---- 5-Platform Posting Scheduler ----
export async function fetchSchedules(params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v))
  const res = await fetch(`${API_BASE}/schedule${qs.toString() ? `?${qs}` : ''}`)
  if (!res.ok) throw new Error('Failed to fetch schedule')
  return res.json()
}

export async function createSchedule(payload) {
  const res = await fetch(`${API_BASE}/schedule`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to schedule post')
  }
  return res.json()
}

export async function createBulkSchedule(payload) {
  const res = await fetch(`${API_BASE}/schedule/bulk`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to bulk schedule')
  }
  return res.json()
}

export async function updateSchedule(postId, payload) {
  const res = await fetch(`${API_BASE}/schedule/${postId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error('Failed to update schedule')
  return res.json()
}

export async function deleteSchedule(postId) {
  const res = await fetch(`${API_BASE}/schedule/${postId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error('Failed to delete schedule')
  return res.json()
}

export async function publishSchedule(postId, dryRun = false) {
  const res = await fetch(`${API_BASE}/schedule/${postId}/publish`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ dry_run: dryRun }),
  })
  if (!res.ok) throw new Error('Failed to publish schedule')
  return res.json()
}

// ---- Gambar AI Studio ----
export async function fetchImageTemplates() {
  const res = await fetch(`${API_BASE}/images/templates`)
  if (!res.ok) throw new Error('Failed to load image templates')
  return res.json()
}

export async function fetchImages() {
  const res = await fetch(`${API_BASE}/images`)
  if (!res.ok) throw new Error('Failed to load image history')
  return res.json()
}

export async function uploadReferenceImage(file) {
  const formData = new FormData()
  formData.append('file', file)
  const res = await fetch(`${API_BASE}/images/upload-ref`, { method: 'POST', body: formData })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to upload reference image')
  }
  return res.json()
}

export async function generateImages(payload) {
  const res = await fetch(`${API_BASE}/images/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Image generation failed')
  }
  return res.json()
}

export async function deleteImage(imageId) {
  const res = await fetch(`${API_BASE}/images/${imageId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error('Failed to delete image')
  return res.json()
}
