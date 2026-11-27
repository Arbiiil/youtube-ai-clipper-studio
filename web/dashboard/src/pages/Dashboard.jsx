import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import { fetchJobs, fetchHealth, fetchSettings } from '../api'

const STATUS_LABELS = {
  queued: 'Queued',
  downloading: 'Downloading',
  transcribing: 'Transcribing',
  analyzing: 'Analyzing',
  rendering: 'Rendering',
  completed: 'Completed',
  failed: 'Failed',
  cancelled: 'Cancelled',
}

function formatDate(dateStr) {
  if (!dateStr) return '—'
  const d = new Date(dateStr)
  return d.toLocaleString('id-ID', {
    day: '2-digit', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit',
  })
}

function safeHost(url) {
  try {
    return new URL(url).hostname.replace('www.', '')
  } catch {
    return url
  }
}

function Dashboard() {
  const [jobs, setJobs] = useState([])
  const [health, setHealth] = useState(null)
  const [settings, setSettings] = useState(null)
  const [loading, setLoading] = useState(true)

  const loadData = async () => {
    try {
      const [jobsData, healthData, settingsData] = await Promise.all([
        fetchJobs(),
        fetchHealth(),
        fetchSettings(),
      ])
      setJobs(jobsData.jobs || [])
      setHealth(healthData)
      setSettings(settingsData)
    } catch (err) {
      console.error('Failed to load dashboard:', err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 5000)
    return () => clearInterval(interval)
  }, [])

  const totalCompleted = jobs.filter(j => j.status === 'completed').length
  const totalClips = jobs.reduce((acc, j) => acc + (j.clips?.length || 0), 0)

  const chainLabel = settings
    ? (settings.default_gemini_auto_fallback
      ? [settings.default_gemini_model, ...(settings.default_gemini_fallback_models || [])].join(' → ')
      : settings.default_gemini_model)
    : 'gemini-4-hydrogen → gemini-3.8-flash → gemini-3.6-flash'

  return (
    <div className="fade-in">
      <div className="page-header">
        <div>
          <h2>Dashboard</h2>
          <p>OpenSource Clipping Studio — YouTube AI Clipper Gratis dengan Gemini Auto-Fallback</p>
        </div>
        <Link to="/new" className="btn btn-primary">
          ➕ New Job
        </Link>
      </div>

      {/* Stats Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))', gap: '12px', marginBottom: '20px' }}>
        <div className="card">
          <div style={{ fontSize: '11px', color: 'var(--text-tertiary)', textTransform: 'uppercase', fontWeight: 600, letterSpacing: '0.05em' }}>Total Jobs</div>
          <div style={{ fontSize: '28px', fontWeight: 800, marginTop: '4px', background: 'linear-gradient(135deg, var(--accent), #c4b5fd)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>{jobs.length}</div>
        </div>
        <div className="card">
          <div style={{ fontSize: '11px', color: 'var(--text-tertiary)', textTransform: 'uppercase', fontWeight: 600, letterSpacing: '0.05em' }}>Completed</div>
          <div style={{ fontSize: '28px', fontWeight: 800, marginTop: '4px', color: 'var(--success)' }}>{totalCompleted}</div>
        </div>
        <div className="card">
          <div style={{ fontSize: '11px', color: 'var(--text-tertiary)', textTransform: 'uppercase', fontWeight: 600, letterSpacing: '0.05em' }}>Total Clips</div>
          <div style={{ fontSize: '28px', fontWeight: 800, marginTop: '4px', color: 'var(--accent-hover)' }}>{totalClips}</div>
        </div>
        <div className="card">
          <div style={{ fontSize: '11px', color: 'var(--text-tertiary)', textTransform: 'uppercase', fontWeight: 600, letterSpacing: '0.05em' }}>System</div>
          <div style={{ fontSize: '12px', marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <span style={{ color: health?.ffmpeg_available ? 'var(--success)' : 'var(--error)' }}>
              {health?.ffmpeg_available ? '✅ FFmpeg Ready' : '❌ FFmpeg Missing'}
            </span>
            <span style={{ color: health?.gpu_available ? 'var(--success)' : 'var(--text-secondary)' }}>
              {health?.gpu_available ? '✅ CUDA GPU' : '⚪ CPU Mode (int8)'}
            </span>
            <span style={{ color: settings?.google_api_key_set ? 'var(--success)' : 'var(--warning)' }}>
              {settings?.google_api_key_set ? '✅ Gemini Key Set' : '⚠️ Gemini Key Belum Diatur'}
            </span>
          </div>
        </div>
      </div>

      {/* Gemini Fallback Status Strip */}
      <div className="card" style={{ marginBottom: '20px', display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '10px' }}>
        <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
          <strong style={{ color: 'var(--text-primary)' }}>⚡ Gemini Fallback Chain:</strong>{' '}
          <code style={{ color: 'var(--accent-hover)' }}>{chainLabel}</code>
        </div>
        <Link to="/settings" className="btn btn-secondary btn-sm">⚙️ Atur API Key & Cek Model</Link>
      </div>

      {/* Job List */}
      {loading ? (
        <div className="empty-state">
          <div className="spinner"></div>
          <p style={{ marginTop: '12px' }}>Loading...</p>
        </div>
      ) : jobs.length === 0 ? (
        <div className="empty-state">
          <div className="icon">🎬</div>
          <h3>Belum ada job</h3>
          <p>Tempel link YouTube atau upload video untuk membuat klip Shorts otomatis dengan Gemini & FFmpeg.</p>
          <div style={{ display: 'flex', gap: '10px', justifyContent: 'center', flexWrap: 'wrap' }}>
            {!settings?.google_api_key_set && (
              <Link to="/settings" className="btn btn-secondary">🔑 Masukkan API Key</Link>
            )}
            <Link to="/new" className="btn btn-primary">➕ Buat Job Pertama</Link>
          </div>
        </div>
      ) : (
        <div className="job-grid">
          {jobs.map(job => (
            <Link to={`/job/${job.id}`} key={job.id} className="job-card">
              <div className="job-info">
                <h3>
                  {job.url ? safeHost(job.url) : job.upload_filename || 'Upload'}
                  <span style={{ color: 'var(--text-muted)', fontWeight: 400, marginLeft: '8px', fontSize: '12px' }}>#{job.id}</span>
                </h3>
                <div className="job-meta">
                  <span>{formatDate(job.created_at)}</span>
                  {job.clips?.length > 0 && <span>🎞️ {job.clips.length} clips</span>}
                  {job.ai_meta?.model && (
                    <span style={{ color: 'var(--accent-hover)' }}>
                      🤖 {job.ai_meta.model}{job.ai_meta.fallback_used ? ' (fallback)' : ''}
                    </span>
                  )}
                  {job.progress?.message && !['completed', 'failed', 'cancelled'].includes(job.status) && (
                    <span style={{ color: 'var(--accent-hover)' }}>{job.progress.message}</span>
                  )}
                  {job.error && <span style={{ color: 'var(--error)' }}>⚠ Error</span>}
                </div>
              </div>
              <div>
                <span className={`badge badge-${job.status}`}>
                  {STATUS_LABELS[job.status] || job.status}
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}

export default Dashboard
