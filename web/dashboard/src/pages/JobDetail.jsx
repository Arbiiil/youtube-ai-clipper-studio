import { useState, useEffect } from 'react'
import { useParams, Link, useNavigate } from 'react-router-dom'
import {
  fetchJob,
  deleteJob,
  createSSEConnection,
  resolveMediaUrl,
  submitJobReview,
  updateClipHook,
  createSchedule,
} from '../api'

const STEPS = [
  { key: 'download', label: 'Download' },
  { key: 'transcribe', label: 'Transcribe' },
  { key: 'analyze', label: 'AI Analysis' },
  { key: 'metadata', label: 'Metadata' },
  { key: 'review', label: 'Review' },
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
  const [reviewDraft, setReviewDraft] = useState([])
  const [hookEditorRank, setHookEditorRank] = useState(null)
  const [hookForm, setHookForm] = useState({ template: 'quote', text: '', subtitle: '', audio_sfx: 'auto', team_a: 'HOME', team_b: 'AWAY', score_a: '0', score_b: '0', clock: 'LIVE' })
  const [platformTab, setPlatformTab] = useState({})
  const [actionNotice, setActionNotice] = useState('')

  useEffect(() => {
    let sse = null

    const load = async () => {
      try {
        const data = await fetchJob(jobId)
        setJob(data)

        const terminal = ['completed', 'failed', 'cancelled']
        if (!terminal.includes(data.status) && data.status !== 'awaiting_review') {
          sse = createSSEConnection(jobId, (event) => {
            if (['completed', 'failed', 'cancelled', 'awaiting_review'].includes(event.type)) {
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
    if (job?.status === 'awaiting_review' && Array.isArray(job.candidate_clips)) {
      setReviewDraft(prev => {
        if (prev.length === job.candidate_clips.length && prev.length > 0) return prev
        return job.candidate_clips.map(c => ({
          rank: c.rank,
          approved: c.approved !== false,
          viral_score: c.viral_score,
          alasan: c.alasan || '',
          title_indonesia: c.title_indonesia || '',
          title_inggris: c.title_inggris || '',
          start_time: c.start_time,
          end_time: c.end_time,
          hook_template: c.hook_template_config?.template || job.config?.hook_template || 'none',
          hook_template_text: c.hook_template_config?.text || c.title_indonesia || '',
          hook_audio_sfx: c.hook_template_config?.audio_sfx || 'auto',
        }))
      })
    }
  }, [job?.status, job?.candidate_clips])

  useEffect(() => {
    if (!job) return
    const terminal = ['completed', 'failed', 'cancelled', 'awaiting_review']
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

  const copyCaption = (clip, platform = null) => {
    const meta = clip.metadata || {}
    const pc = meta.platform_captions || {}
    let text = ''
    if (platform && pc[platform]) {
      text = pc[platform].caption || pc[platform].title || ''
    } else {
      const parts = [
        clip.title || clip.title_en || '',
        meta.tiktok_caption_final || meta.tiktok_caption || meta.youtube_description_final || '',
        Array.isArray(meta.youtube_tags_final) ? meta.youtube_tags_final.map(t => `#${String(t).replace(/^#/, '')}`).join(' ') : '',
      ].filter(Boolean)
      text = parts.join('\n\n')
    }
    navigator.clipboard?.writeText(text)
    setCopiedRank(`${clip.rank}-${platform || 'all'}`)
    setTimeout(() => setCopiedRank(null), 2000)
  }

  const handleSubmitReview = async () => {
    const selected = reviewDraft.filter(c => c.approved)
    if (selected.length === 0) {
      setActionNotice('⚠️ Pilih minimal 1 kandidat klip untuk dirender.')
      return
    }
    setBusyAction(true)
    setActionNotice('')
    try {
      const updated = await submitJobReview(job.id, reviewDraft.map(c => ({
        rank: c.rank,
        approved: c.approved,
        title_indonesia: c.title_indonesia,
        title_inggris: c.title_inggris,
        start_time: Number(c.start_time),
        end_time: Number(c.end_time),
        hook_template: c.hook_template,
        hook_template_text: c.hook_template_text,
        hook_audio_sfx: c.hook_audio_sfx,
      })))
      setJob(updated)
      setActionNotice(`✅ Mulai merender ${selected.length} klip terpilih!`)
    } catch (err) {
      setActionNotice(`⚠️ ${err.message}`)
    } finally {
      setBusyAction(false)
    }
  }

  const handleApplyHookEdit = async (rank) => {
    setBusyAction(true)
    setActionNotice('')
    try {
      const updated = await updateClipHook(job.id, rank, hookForm)
      setJob(updated)
      setHookEditorRank(null)
      setActionNotice(`✅ Hook Template (${hookForm.template}) sedang diterapkan ke Klip #${rank}...`)
    } catch (err) {
      setActionNotice(`⚠️ ${err.message}`)
    } finally {
      setBusyAction(false)
    }
  }

  const handleQuickSchedule = async (clip) => {
    setBusyAction(true)
    setActionNotice('')
    try {
      const nextHour = new Date(Date.now() + 3600 * 1000).toISOString()
      await createSchedule({
        job_id: job.id,
        clip_rank: clip.rank,
        clip_filename: clip.filename,
        platforms: ['youtube', 'tiktok', 'instagram', 'facebook', 'threads'],
        scheduled_at: nextHour,
        title: clip.title || clip.title_en || `Clip #${clip.rank}`,
      })
      setActionNotice(`📅 Klip #${clip.rank} dijadwalkan ke 5 platform! Lihat di menu Scheduler.`)
    } catch (err) {
      setActionNotice(`⚠️ ${err.message}`)
    } finally {
      setBusyAction(false)
    }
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

      {actionNotice && (
        <div className="card" style={{ marginBottom: '16px', fontSize: '13px' }}>{actionNotice}</div>
      )}

      {/* Pre-Render Review Panel ("Cek dulu sebelum dirender") */}
      {job.status === 'awaiting_review' && reviewDraft.length > 0 && (
        <div className="card" style={{ marginBottom: '20px', borderColor: 'rgba(99,102,241,0.45)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap', marginBottom: '14px' }}>
            <div>
              <h3 style={{ fontSize: '16px', fontWeight: 700 }}>👀 Review Kandidat Klip Sebelum Dirender</h3>
              <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '4px' }}>
                Simpan yang kamu mau, buang sisanya. Hanya klip yang dicentang yang akan dirender.
              </p>
            </div>
            <button type="button" className="btn btn-primary" disabled={busyAction} onClick={handleSubmitReview}>
              🎬 Render {reviewDraft.filter(c => c.approved).length} Klip Terpilih
            </button>
          </div>
          <div style={{ display: 'grid', gap: '12px' }}>
            {reviewDraft.map((cand, idx) => (
              <div key={cand.rank} style={{ padding: '12px', borderRadius: '10px', border: '1px solid var(--border-color)', opacity: cand.approved ? 1 : 0.55 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', marginBottom: '8px', flexWrap: 'wrap' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={cand.approved}
                      onChange={(e) => setReviewDraft(prev => prev.map((it, i) => i === idx ? { ...it, approved: e.target.checked } : it))}
                    />
                    Rank #{cand.rank}
                    <span className="viral-score">🔥 Skor Viral: {cand.viral_score ?? '-'}</span>
                  </label>
                  <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                    ⏱️ {Number(cand.start_time || 0).toFixed(1)}s → {Number(cand.end_time || 0).toFixed(1)}s
                  </span>
                </div>
                {cand.alasan && <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginBottom: '8px' }}>💡 {cand.alasan}</p>}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '8px' }}>
                  <input
                    className="form-input"
                    value={cand.title_indonesia}
                    placeholder="Judul klip"
                    onChange={(e) => setReviewDraft(prev => prev.map((it, i) => i === idx ? { ...it, title_indonesia: e.target.value } : it))}
                  />
                  <select
                    className="form-select"
                    value={cand.hook_template}
                    onChange={(e) => setReviewDraft(prev => prev.map((it, i) => i === idx ? { ...it, hook_template: e.target.value } : it))}
                  >
                    <option value="none">Hook: Standar</option>
                    <option value="quote">Hook: Quote Card</option>
                    <option value="typewriter">Hook: Typewriter</option>
                    <option value="breaking_news">Hook: Breaking News</option>
                    <option value="scoreboard">Hook: Papan Skor</option>
                  </select>
                  <input
                    className="form-input"
                    value={cand.hook_template_text}
                    placeholder="Teks hook di layar"
                    onChange={(e) => setReviewDraft(prev => prev.map((it, i) => i === idx ? { ...it, hook_template_text: e.target.value } : it))}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Clips */}
      {job.clips && job.clips.length > 0 && (
        <>
          <h3 style={{ fontSize: '16px', fontWeight: 700, marginBottom: '16px' }}>
            🎞️ Generated Clips ({job.clips.length})
          </h3>
          <div className="clip-grid">
            {job.clips.map((clip, i) => {
              const activePl = platformTab[clip.rank] || 'youtube'
              const pc = clip.metadata?.platform_captions || {}
              return (
                <div key={i} className="clip-card">
                  <video className="clip-video" controls preload="metadata" poster={resolveMediaUrl(clip.thumbnail_url) || undefined} src={resolveMediaUrl(clip.download_url)} />
                  <div className="clip-body">
                    <div className="clip-title">{clip.title || clip.title_en || `Clip ${clip.rank}`}</div>
                    <div className="clip-stats">
                      {clip.viral_score != null && <span className="viral-score">🔥 Viral {clip.viral_score}</span>}
                      {clip.duration && <span>{Math.round(clip.duration)}s</span>}
                      <span>Rank #{clip.rank}</span>
                    </div>
                    {clip.metadata?.alasan && (
                      <div style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '8px' }}>
                        💡 {clip.metadata.alasan}
                      </div>
                    )}
                    {/* 5-Platform Captions Preview */}
                    {Object.keys(pc).length > 0 && (
                      <div style={{ marginBottom: '10px', padding: '8px', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
                        <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap', marginBottom: '6px' }}>
                          {['youtube', 'tiktok', 'instagram', 'facebook', 'threads'].map(pl => (
                            <button
                              key={pl}
                              type="button"
                              className={`btn btn-sm ${activePl === pl ? 'btn-primary' : 'btn-ghost'}`}
                              style={{ padding: '2px 7px', fontSize: '10px' }}
                              onClick={() => setPlatformTab(prev => ({ ...prev, [clip.rank]: pl }))}
                            >
                              {pl.toUpperCase()}
                            </button>
                          ))}
                        </div>
                        <div style={{ fontSize: '11px', color: 'var(--text-secondary)', whiteSpace: 'pre-wrap', maxHeight: '72px', overflowY: 'auto' }}>
                          {pc[activePl]?.caption || pc[activePl]?.title || '-'}
                        </div>
                      </div>
                    )}

                    <div className="clip-actions" style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                      <a href={resolveMediaUrl(clip.download_url)} download className="btn btn-primary btn-sm">⬇️ MP4</a>
                      {clip.thumbnail_url && (
                        <a href={resolveMediaUrl(clip.thumbnail_url)} download className="btn btn-secondary btn-sm">🖼️ Thumb</a>
                      )}
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => copyCaption(clip, Object.keys(pc).length ? activePl : null)}>
                        {copiedRank === `${clip.rank}-${Object.keys(pc).length ? activePl : 'all'}` ? '✅ Copied' : `📋 Copy ${Object.keys(pc).length ? activePl.toUpperCase() : 'Caption'}`}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => {
                          setHookEditorRank(hookEditorRank === clip.rank ? null : clip.rank)
                          const cur = clip.metadata?.hook_template_config || {}
                          setHookForm({
                            template: cur.template && cur.template !== 'none' ? cur.template : 'quote',
                            text: cur.text || clip.title || '',
                            subtitle: cur.subtitle || '',
                            audio_sfx: cur.audio_sfx || 'auto',
                            team_a: cur.team_a || 'HOME',
                            team_b: cur.team_b || 'AWAY',
                            score_a: cur.score_a || '0',
                            score_b: cur.score_b || '0',
                            clock: cur.clock || 'LIVE',
                          })
                        }}
                      >
                        🎣 Edit Hook
                      </button>
                      <button type="button" className="btn btn-secondary btn-sm" disabled={busyAction} onClick={() => handleQuickSchedule(clip)}>
                        📅 Jadwalkan
                      </button>
                    </div>

                    {/* Inline Quick Hook Editor (no complex timeline!) */}
                    {hookEditorRank === clip.rank && (
                      <div style={{ marginTop: '10px', padding: '10px', borderRadius: '8px', border: '1px solid rgba(99,102,241,0.35)' }}>
                        <div style={{ fontSize: '12px', fontWeight: 700, marginBottom: '6px' }}>🎣 Quick Hook Editor</div>
                        <div style={{ display: 'grid', gap: '6px' }}>
                          <select className="form-select" value={hookForm.template} onChange={(e) => setHookForm(f => ({ ...f, template: e.target.value }))}>
                            <option value="quote">Quote Card</option>
                            <option value="typewriter">Typewriter</option>
                            <option value="breaking_news">Breaking News</option>
                            <option value="scoreboard">Papan Skor</option>
                            <option value="none">Tanpa Template</option>
                          </select>
                          <input className="form-input" placeholder="Teks hook" value={hookForm.text} onChange={(e) => setHookForm(f => ({ ...f, text: e.target.value }))} />
                          <input className="form-input" placeholder="Subteks / Penulis / Ticker" value={hookForm.subtitle} onChange={(e) => setHookForm(f => ({ ...f, subtitle: e.target.value }))} />
                          <select className="form-select" value={hookForm.audio_sfx} onChange={(e) => setHookForm(f => ({ ...f, audio_sfx: e.target.value }))}>
                            <option value="auto">Audio Hook: Otomatis</option>
                            <option value="whoosh">Whoosh</option>
                            <option value="typewriter">Typewriter</option>
                            <option value="news_chime">News Chime</option>
                            <option value="whistle">Whistle</option>
                            <option value="none">Tanpa Audio SFX</option>
                          </select>
                          <button type="button" className="btn btn-primary btn-sm" disabled={busyAction} onClick={() => handleApplyHookEdit(clip.rank)}>
                            💾 Simpan & Re-render Hook
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )
            })}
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
