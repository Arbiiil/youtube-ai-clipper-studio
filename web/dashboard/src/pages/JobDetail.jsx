import { useState, useEffect } from 'react'
import { useParams, Link, useNavigate } from 'react-router-dom'
import { fetchJob, deleteJob, createSSEConnection, resolveMediaUrl } from '../api'

const STEPS = [
  { key: 'download', label: 'Download' },
  { key: 'transcribe', label: 'Transcribe' },
  { key: 'analyze', label: 'AI Analysis' },
  { key: 'metadata', label: 'Metadata' },
  { key: 'render', label: 'Render' },
  { key: 'done', label: 'Done' },
]

function JobDetail() {
  const { jobId } = useParams()
  const navigate = useNavigate()
  const [job, setJob] = useState(null)
  const [loading, setLoading] = useState(true)
  const [copiedRank, setCopiedRank] = useState(null)
  const [busyAction, setBusyAction] = useState(false)

  useEffect(() => {
    let sse = null

    const load = async () => {
      try {
        const data = await fetchJob(jobId)
        setJob(data)

        const terminal = ['completed', 'failed', 'cancelled']
        if (!terminal.includes(data.status)) {
          sse = createSSEConnection(jobId, (event) => {
            if (['completed', 'failed', 'cancelled'].includes(event.type)) {
              fetchJob(jobId).then(setJob)
            } else if (event.type === 'progress') {
              setJob(prev => prev ? { ...prev, status: event.status, progress: event.progress, error: event.error } : prev)
            }
          })
        }
      } catch (err) {
        console.error(err)
      } finally {
        setLoading(false)
      }
    }

    load()
    return () => { if (sse) sse.close() }
  }, [jobId])

  useEffect(() => {
    if (!job) return
    const terminal = ['completed', 'failed', 'cancelled']
    if (terminal.includes(job.status)) return

    const interval = setInterval(async () => {
      try {
        const data = await fetchJob(jobId)
        setJob(data)
      } catch {}
    }, 3000)
    return () => clearInterval(interval)
  }, [jobId, job?.status])

  const handleCancelOrDelete = async () => {
    if (!job || busyAction) return
    const isTerminal = ['completed', 'failed', 'cancelled'].includes(job.status)
    setBusyAction(true)
    try {
      await deleteJob(job.id)
      if (isTerminal) {
        navigate('/')
      } else {
        const updated = await fetchJob(job.id)
        setJob(updated)
      }
    } catch (err) {
      console.error(err)
    } finally {
      setBusyAction(false)
    }
  }

  const copyCaption = (clip) => {
    const meta = clip.metadata || {}
    const parts = [
      clip.title || clip.title_en || '',
      meta.tiktok_caption || meta.youtube_description || '',
      Array.isArray(meta.youtube_tags) ? meta.youtube_tags.map(t => `#${String(t).replace(/^#/, '')}`).join(' ') : '',
    ].filter(Boolean)
    navigator.clipboard?.writeText(parts.join('\n\n'))
    setCopiedRank(clip.rank)
    setTimeout(() => setCopiedRank(null), 2000)
  }

  if (loading) return <div className="empty-state"><div className="spinner"></div></div>
  if (!job) return <div className="empty-state"><h3>Job not found</h3></div>

  const currentStep = job.progress?.step || ''
  const percent = job.progress?.percent || 0
  const isTerminal = ['completed', 'failed', 'cancelled'].includes(job.status)

  return (
    <div className="fade-in">
      <div className="page-header">
        <div>
          <h2>Job #{job.id}</h2>
          <p>{job.url || job.upload_filename || 'Unknown source'}</p>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
          <span className={`badge badge-${job.status}`}>{job.status}</span>
          <Link to="/new" state={{ reuseJob: job }} className="btn btn-secondary btn-sm">🔁 Clone & Rerun</Link>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={handleCancelOrDelete}
            disabled={busyAction}
            style={{ color: 'var(--error)' }}
          >
            {isTerminal ? '🗑️ Hapus' : job.cancel_requested ? '⏳ Membatalkan...' : '⏹️ Batalkan'}
          </button>
          <Link to="/" className="btn btn-ghost btn-sm">← Back</Link>
        </div>
      </div>

      {/* AI Model Provenance Banner */}
      {job.ai_meta && (
        <div className="card" style={{ marginBottom: '16px', display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '10px' }}>
          <div style={{ fontSize: '13px' }}>
            <strong>🤖 Model AI Digunakan: </strong>
            <code style={{ color: 'var(--accent-hover)', background: 'var(--accent-dim)', padding: '2px 8px', borderRadius: '6px' }}>
              {job.ai_meta.model || '—'}
            </code>
            {job.ai_meta.fallback_used && (
              <span style={{ marginLeft: '8px', fontSize: '12px', color: 'var(--warning)' }}>
                ↪ Fallback otomatis aktif (dari {job.ai_meta.requested_model})
              </span>
            )}
          </div>
          {Array.isArray(job.ai_meta.attempted_models) && job.ai_meta.attempted_models.length > 0 && (
            <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', fontSize: '11px' }}>
              {job.ai_meta.attempted_models.map((a, idx) => (
                <span
                  key={`${a.model}-${idx}`}
                  style={{
                    padding: '2px 8px',
                    borderRadius: '999px',
                    background: a.status === 'ok' ? 'var(--success-dim)' : 'var(--warning-dim)',
                    color: a.status === 'ok' ? 'var(--success)' : 'var(--warning)',
                    fontFamily: 'var(--font-mono)',
                  }}
                >
                  {a.status === 'ok' ? '✓' : `✗ ${a.code || ''}`} {a.model}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Progress */}
      {!isTerminal && (
        <div className="card" style={{ marginBottom: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px' }}>
            <span style={{ fontSize: '13px', fontWeight: 600 }}>Progress</span>
            <span style={{ fontSize: '13px', color: 'var(--accent-hover)' }}>{Math.round(percent)}%</span>
          </div>
          <div className="progress-bar-bg">
            <div className="progress-bar-fill" style={{ width: `${percent}%` }}></div>
          </div>
          {job.progress?.message && (
            <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '10px' }}>
              {job.progress.message}
            </p>
          )}
          <div className="progress-steps" style={{ marginTop: '14px' }}>
            {STEPS.map(s => {
              const stepIdx = STEPS.findIndex(x => x.key === s.key)
              const currentIdx = STEPS.findIndex(x => x.key === currentStep)
              let cls = ''
              if (stepIdx < currentIdx) cls = 'done'
              else if (stepIdx === currentIdx) cls = 'active'
              return (
                <div key={s.key} className={`progress-step ${cls}`}>
                  <span className="step-dot"></span>
                  {s.label}
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* Error */}
      {job.error && (
        <div className="card" style={{ marginBottom: '16px', borderColor: 'rgba(239,68,68,0.2)' }}>
          <h3 style={{ color: 'var(--error)', fontSize: '14px', marginBottom: '8px' }}>❌ Error</h3>
          <p style={{ fontSize: '13px', color: 'var(--text-secondary)', whiteSpace: 'pre-wrap' }}>{job.error}</p>
        </div>
      )}

      {/* Clips */}
      {job.clips && job.clips.length > 0 && (
        <>
          <h3 style={{ fontSize: '16px', fontWeight: 700, marginBottom: '16px' }}>
            🎞️ Generated Clips ({job.clips.length})
          </h3>
          <div className="clip-grid">
            {job.clips.map((clip, i) => (
              <div key={i} className="clip-card">
                <video className="clip-video" controls preload="metadata" poster={resolveMediaUrl(clip.thumbnail_url) || undefined} src={resolveMediaUrl(clip.download_url)} />
                <div className="clip-body">
                  <div className="clip-title">{clip.title || clip.title_en || `Clip ${clip.rank}`}</div>
                  <div className="clip-stats">
                    {clip.viral_score && <span className="viral-score">🔥 {clip.viral_score}</span>}
                    {clip.duration && <span>{Math.round(clip.duration)}s</span>}
                    <span>Rank #{clip.rank}</span>
                  </div>
                  <div className="clip-actions" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                    <a href={resolveMediaUrl(clip.download_url)} download className="btn btn-primary btn-sm">⬇️ Download MP4</a>
                    {clip.thumbnail_url && (
                      <a href={resolveMediaUrl(clip.thumbnail_url)} download className="btn btn-secondary btn-sm">🖼️ Thumb</a>
                    )}
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => copyCaption(clip)}>
                      {copiedRank === clip.rank ? '✅ Copied' : '📋 Copy Caption'}
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </>
      )}

      {/* Log */}
      {job.log && job.log.length > 0 && (
        <div style={{ marginTop: '24px' }}>
          <h3 style={{ fontSize: '14px', fontWeight: 700, marginBottom: '10px' }}>📋 Activity Log</h3>
          <div className="log-viewer">
            {job.log.map((line, i) => <div key={i}>{line}</div>)}
          </div>
        </div>
      )}
    </div>
  )
}

export default JobDetail
