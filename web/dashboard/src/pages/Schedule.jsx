import { useState, useEffect } from 'react'
import {
  fetchJobs,
  fetchSchedules,
  createBulkSchedule,
  deleteSchedule,
  publishSchedule,
} from '../api'

const ALL_PLATFORMS = [
  { id: 'youtube', label: 'YouTube Shorts', icon: '▶️' },
  { id: 'tiktok', label: 'TikTok', icon: '🎵' },
  { id: 'instagram', label: 'Instagram Reels', icon: '📸' },
  { id: 'facebook', label: 'Facebook Reels', icon: '📘' },
  { id: 'threads', label: 'Threads', icon: '🧵' },
]

function Schedule() {
  const [posts, setPosts] = useState([])
  const [jobs, setJobs] = useState([])
  const [loading, setLoading] = useState(true)
  const [selectedJobId, setSelectedJobId] = useState('')
  const [platforms, setPlatforms] = useState(['youtube', 'tiktok', 'instagram', 'facebook', 'threads'])
  const [startAt, setStartAt] = useState(() => {
    const d = new Date(Date.now() + 3600 * 1000)
    return d.toISOString().slice(0, 16)
  })
  const [intervalHours, setIntervalHours] = useState(24)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const loadAll = async () => {
    try {
      const [schedData, jobsData] = await Promise.all([fetchSchedules(), fetchJobs()])
      setPosts(schedData.posts || [])
      const completed = (jobsData.jobs || []).filter(j => (j.clips || []).length > 0)
      setJobs(completed)
      if (!selectedJobId && completed.length > 0) {
        setSelectedJobId(completed[0].id)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
  }, [])

  const togglePlatform = (id) => {
    setPlatforms(prev => prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id])
  }

  const handleBulkSchedule = async (e) => {
    e.preventDefault()
    if (!selectedJobId || platforms.length === 0) {
      setError('Pilih Job dengan klip dan minimal 1 platform.')
      return
    }
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const isoStart = new Date(startAt).toISOString()
      const res = await createBulkSchedule({
        job_id: selectedJobId,
        platforms,
        start_at: isoStart,
        interval_hours: Number(intervalHours) || 24,
      })
      setMessage(`Berhasil menjadwalkan ${res.total} klip ke ${platforms.length} platform!`)
      await loadAll()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handlePublishNow = async (postId) => {
    setBusy(true)
    setError('')
    try {
      await publishSchedule(postId, false)
      setMessage('Publish / export paket posting selesai!')
      await loadAll()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (postId) => {
    setBusy(true)
    try {
      await deleteSchedule(postId)
      await loadAll()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fade-in">
      <div className="page-header">
        <div>
          <h2>📅 Jadwal Posting 5 Platform</h2>
          <p>Jadwalin sekali, posting ke YouTube, TikTok, Instagram, Facebook & Threads dengan caption otomatis per platform.</p>
        </div>
      </div>

      {/* Bulk Daily Scheduler */}
      <form onSubmit={handleBulkSchedule} className="card" style={{ marginBottom: '20px' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, marginBottom: '12px' }}>⚡ Jadwal Harian Otomatis (Bulk)</h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', marginBottom: '12px' }}>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label">Pilih Job Selesai</label>
            <select className="form-select" value={selectedJobId} onChange={(e) => setSelectedJobId(e.target.value)}>
              <option value="">-- Pilih Job --</option>
              {jobs.map(j => (
                <option key={j.id} value={j.id}>
                  #{j.id} ({j.clips.length} klip) — {(j.url || j.upload_filename || '').slice(0, 42)}
                </option>
              ))}
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label">Mulai Tanggal & Jam</label>
            <input className="form-input" type="datetime-local" value={startAt} onChange={(e) => setStartAt(e.target.value)} />
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label">Interval Antar Klip (jam)</label>
            <input className="form-input" type="number" min="1" max="168" value={intervalHours} onChange={(e) => setIntervalHours(e.target.value)} />
          </div>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '14px' }}>
          {ALL_PLATFORMS.map(pl => {
            const active = platforms.includes(pl.id)
            return (
              <button
                key={pl.id}
                type="button"
                className={`btn btn-sm ${active ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => togglePlatform(pl.id)}
              >
                {pl.icon} {pl.label}
              </button>
            )
          })}
        </div>

        <button type="submit" className="btn btn-primary" disabled={busy || !selectedJobId}>
          {busy ? 'Menjadwalkan...' : '📅 Jadwalkan Semua Klip'}
        </button>
      </form>

      {message && <div className="card" style={{ marginBottom: '16px', color: 'var(--success)' }}>✅ {message}</div>}
      {error && <div className="card" style={{ marginBottom: '16px', color: 'var(--error)' }}>⚠️ {error}</div>}

      {/* Scheduled Queue */}
      <h3 style={{ fontSize: '15px', fontWeight: 700, marginBottom: '12px' }}>Antrean Jadwal ({posts.length})</h3>
      {loading ? (
        <div className="empty-state"><div className="spinner"></div></div>
      ) : posts.length === 0 ? (
        <div className="card" style={{ textAlign: 'center', color: 'var(--text-secondary)', padding: '32px' }}>
          Belum ada jadwal posting. Pilih Job di atas atau jadwalkan langsung dari halaman Detail Job.
        </div>
      ) : (
        <div style={{ display: 'grid', gap: '12px' }}>
          {posts.map(post => (
            <div key={post.id} className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <div>
                  <div style={{ fontWeight: 700, fontSize: '14px' }}>
                    {post.title || `Clip #${post.clip_rank}`} <span style={{ color: 'var(--text-tertiary)', fontWeight: 400 }}>· Job #{post.job_id}</span>
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '4px' }}>
                    🕒 {new Date(post.scheduled_at).toLocaleString()} · File: <code>{post.clip_filename}</code>
                  </div>
                </div>
                <div style={{ display: 'flex', gap: '6px', alignItems: 'center', flexWrap: 'wrap' }}>
                  <span className={`badge badge-${post.status === 'published' || post.status === 'exported' ? 'completed' : 'queued'}`}>
                    {post.status}
                  </span>
                  <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => handlePublishNow(post.id)}>
                    🚀 Publish / Export Pack
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" style={{ color: 'var(--error)' }} disabled={busy} onClick={() => handleDelete(post.id)}>
                    🗑️
                  </button>
                </div>
              </div>
              <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginTop: '10px' }}>
                {(post.platforms || []).map(pl => (
                  <span key={pl} style={{ fontSize: '11px', padding: '2px 8px', borderRadius: '999px', background: 'var(--accent-dim)', color: 'var(--accent-hover)' }}>
                    {pl.toUpperCase()}
                  </span>
                ))}
              </div>
              {post.captions && Object.keys(post.captions).length > 0 && (
                <details style={{ marginTop: '10px', fontSize: '12px', color: 'var(--text-secondary)' }}>
                  <summary style={{ cursor: 'pointer' }}>Lihat Caption per Platform ({Object.keys(post.captions).length})</summary>
                  <div style={{ display: 'grid', gap: '8px', marginTop: '8px' }}>
                    {Object.entries(post.captions).map(([pl, cap]) => (
                      <div key={pl} style={{ padding: '8px', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
                        <strong>{pl.toUpperCase()}:</strong>
                        <div style={{ whiteSpace: 'pre-wrap', marginTop: '4px' }}>{cap}</div>
                      </div>
                    ))}
                  </div>
                </details>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default Schedule
