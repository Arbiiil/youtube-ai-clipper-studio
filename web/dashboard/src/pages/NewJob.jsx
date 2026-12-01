import { useState, useRef, useEffect } from 'react'
import { useNavigate, useLocation, Link } from 'react-router-dom'
import { createJob, uploadVideo, fetchSettings } from '../api'

const GEMINI_PRESETS = {
  auto_hydrogen: {
    label: 'Auto Fallback: Hydrogen → 3.8 Flash → 3.6 Flash (Direkomendasikan)',
    primary: 'gemini-4-hydrogen',
    autoFallback: true,
    fallbacks: ['gemini-3.8-flash', 'gemini-3.6-flash'],
  },
  auto_38: {
    label: 'Auto Fallback: 3.8 Flash → Hydrogen → 3.6 Flash',
    primary: 'gemini-3.8-flash',
    autoFallback: true,
    fallbacks: ['gemini-4-hydrogen', 'gemini-3.6-flash'],
  },
  manual_36: {
    label: 'Manual: gemini-3.6-flash saja (Stabil Free Tier)',
    primary: 'gemini-3.6-flash',
    autoFallback: false,
    fallbacks: [],
  },
  manual_hydrogen: {
    label: 'Manual: gemini-4-hydrogen saja',
    primary: 'gemini-4-hydrogen',
    autoFallback: false,
    fallbacks: [],
  },
  manual_38: {
    label: 'Manual: gemini-3.8-flash saja',
    primary: 'gemini-3.8-flash',
    autoFallback: false,
    fallbacks: [],
  },
  manual_lite: {
    label: 'Manual: gemini-3.5-flash-lite (Paling Cepat/Ringan)',
    primary: 'gemini-3.5-flash-lite',
    autoFallback: false,
    fallbacks: [],
  },
}

function resolvePresetFromConfig(primary, autoFallback, fallbacks) {
  if (autoFallback !== false) {
    if (primary === 'gemini-3.8-flash') return 'auto_38'
    return 'auto_hydrogen'
  }
  if (primary === 'gemini-3.6-flash') return 'manual_36'
  if (primary === 'gemini-4-hydrogen') return 'manual_hydrogen'
  if (primary === 'gemini-3.8-flash') return 'manual_38'
  if (primary === 'gemini-3.5-flash-lite') return 'manual_lite'
  return 'auto_hydrogen'
}

function NewJob() {
  const navigate = useNavigate()
  const location = useLocation()
  const fileRef = useRef(null)
  const providerTouched = useRef(false)
  const deviceTouched = useRef(false)

  const [mode, setMode] = useState('url') // 'url' | 'upload' | 'reuse'
  const [url, setUrl] = useState('')
  const [uploadFilename, setUploadFilename] = useState('')
  const [uploading, setUploading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [reuseJobId, setReuseJobId] = useState('')
  const [sysSettings, setSysSettings] = useState(null)

  // Basic Config
  const [clips, setClips] = useState(5)
  const [ratio, setRatio] = useState('9:16')
  const [source, setSource] = useState('youtube')
  const [fontStyle, setFontStyle] = useState('HORMOZI')
  const [renderHeight, setRenderHeight] = useState('720')
  const [hookDuration, setHookDuration] = useState(3)
  const [wordsPerSub, setWordsPerSub] = useState(5)

  // Framing & Podcast
  const [framingMode, setFramingMode] = useState('track') // 'track' | 'split' | 'camera_switch' | 'static'
  const [faceDetector, setFaceDetector] = useState('mediapipe')

  // AI & Whisper
  const [whisperModel, setWhisperModel] = useState('small')
  const [whisperDevice, setWhisperDevice] = useState('auto')
  const [aiProvider, setAiProvider] = useState('gemini')
  const [geminiPreset, setGeminiPreset] = useState('auto_hydrogen')
  const [vllmModel, setVllmModel] = useState('')
  const [localMaxTokens, setLocalMaxTokens] = useState('')
  const [vllmDefaults, setVllmDefaults] = useState({ model: '', tokens: 4096 })

  // Feature Toggles
  const [useBroll, setUseBroll] = useState(false)
  const [useHookGlitch, setUseHookGlitch] = useState(true)
  const [useBgm, setUseBgm] = useState(true)
  const [useKaraoke, setUseKaraoke] = useState(true)
  const [advancedText, setAdvancedText] = useState(false)
  const [noSubs, setNoSubs] = useState(false)
  const [hookV2, setHookV2] = useState(false)
  const [silenceTrim, setSilenceTrim] = useState(false)
  const [noSegmentTrim, setNoSegmentTrim] = useState(false)
  const [useDlpSubs, setUseDlpSubs] = useState(true)
  const [loadGeminiJson, setLoadGeminiJson] = useState(false)

  // Voice-Over Commentary (free edge-tts)
  const [voiceover, setVoiceover] = useState(false)
  const [voiceoverLang, setVoiceoverLang] = useState('id')
  const [voiceoverStyle, setVoiceoverStyle] = useState('analysis')
  const [voiceoverLength, setVoiceoverLength] = useState('short')
  const [edgeGlow, setEdgeGlow] = useState(false)

  // Watermark
  const [watermarkEnabled, setWatermarkEnabled] = useState(false)
  const [watermarkText, setWatermarkText] = useState('')
  const [watermarkPosition, setWatermarkPosition] = useState('top-right')
  const [watermarkOpacity, setWatermarkOpacity] = useState(70)

  // Creative Modes, Review Before Render, Hook Templates & Motion Tracking
  const [jobMode, setJobMode] = useState('clipper') // 'clipper' | 'highlight_reel' | 'story_recap'
  const [reviewBeforeRender, setReviewBeforeRender] = useState(false)
  const [trackingMode, setTrackingMode] = useState('face') // 'face' | 'action' | 'auto'
  const [compileReel, setCompileReel] = useState(true)
  const [hookTemplate, setHookTemplate] = useState('none') // 'none' | 'quote' | 'typewriter' | 'breaking_news' | 'scoreboard'
  const [hookTemplateText, setHookTemplateText] = useState('')
  const [hookTemplateSubtitle, setHookTemplateSubtitle] = useState('')
  const [hookAudioSfx, setHookAudioSfx] = useState('auto')
  const [scoreboardTeamA, setScoreboardTeamA] = useState('HOME')
  const [scoreboardTeamB, setScoreboardTeamB] = useState('AWAY')
  const [scoreboardScoreA, setScoreboardScoreA] = useState('0')
  const [scoreboardScoreB, setScoreboardScoreB] = useState('0')
  const [scoreboardClock, setScoreboardClock] = useState('LIVE')
  const [recapLang, setRecapLang] = useState('id')
  const [recapDuration, setRecapDuration] = useState(60)

  useEffect(() => {
    let cancelled = false
    fetchSettings().then(data => {
      if (cancelled) return
      setSysSettings(data)
      setVllmDefaults({ model: data.vllm_model || '', tokens: data.local_max_tokens || 4096 })
      if (!location.state?.reuseJob) {
        if (!providerTouched.current && ['gemini', 'nvidia', 'vllm'].includes(data.default_ai_provider)) {
          setAiProvider(data.default_ai_provider)
        }
        if (!deviceTouched.current) {
          setWhisperDevice(data.gpu_available ? 'cuda' : 'cpu')
          setWhisperModel(data.gpu_available ? 'large-v3' : 'small')
        }
        setGeminiPreset(
          resolvePresetFromConfig(
            data.default_gemini_model,
            data.default_gemini_auto_fallback,
            data.default_gemini_fallback_models,
          )
        )
        if (data.pexels_api_key_set) {
          setUseBroll(true)
        }
      }
    }).catch(() => {})
    return () => { cancelled = true }
  }, [location.state])

  // Load from location state if user clicked "Clone / Rerun"
  useEffect(() => {
    const reuseJob = location.state?.reuseJob
    if (reuseJob) {
      setReuseJobId(reuseJob.id)
      setUrl(reuseJob.url || '')
      setUploadFilename(reuseJob.upload_filename || '')
      setMode('reuse')
      setSource(reuseJob.source || 'youtube')

      const config = reuseJob.config || {}
      if (config.clips !== undefined) setClips(config.clips)
      if (config.ratio !== undefined) setRatio(config.ratio)
      if (config.font_style !== undefined) setFontStyle(config.font_style)
      if (config.render_height !== undefined) setRenderHeight(String(config.render_height))
      if (config.hook_duration !== undefined) setHookDuration(config.hook_duration)
      if (config.words_per_sub !== undefined) setWordsPerSub(config.words_per_sub)
      if (config.whisper_model !== undefined) setWhisperModel(config.whisper_model)
      if (config.whisper_device !== undefined) setWhisperDevice(config.whisper_device)
      if (config.ai_provider !== undefined) setAiProvider(config.ai_provider)
      if (config.gemini_model !== undefined) {
        setGeminiPreset(resolvePresetFromConfig(config.gemini_model, config.gemini_auto_fallback, config.gemini_fallback_models))
      }
      if (config.vllm_model) setVllmModel(config.vllm_model)
      if (config.local_max_tokens != null) setLocalMaxTokens(String(config.local_max_tokens))
      if (config.face_detector) setFaceDetector(config.face_detector)

      if (config.use_split_screen) setFramingMode('split')
      else if (config.use_camera_switch) setFramingMode('camera_switch')
      else if (config.static_crop) setFramingMode('static')
      else setFramingMode('track')

      if (config.use_broll !== undefined) setUseBroll(config.use_broll)
      if (config.use_hook_glitch !== undefined) setUseHookGlitch(config.use_hook_glitch)
      if (config.use_auto_bgm !== undefined) setUseBgm(config.use_auto_bgm)
      if (config.use_karaoke_effect !== undefined) setUseKaraoke(config.use_karaoke_effect)
      if (config.advanced_text !== undefined) setAdvancedText(config.advanced_text)
      if (config.hook_v2 !== undefined) setHookV2(config.hook_v2)
      if (config.silence_trim !== undefined) setSilenceTrim(config.silence_trim)
      if (config.no_segment_trim !== undefined) setNoSegmentTrim(config.no_segment_trim)
      if (config.use_dlp_subs !== undefined) setUseDlpSubs(config.use_dlp_subs)
      if (config.no_subs !== undefined) setNoSubs(config.no_subs)
      if (config.voiceover !== undefined) setVoiceover(config.voiceover)
      if (config.voiceover_lang) setVoiceoverLang(config.voiceover_lang)
      if (config.voiceover_style) setVoiceoverStyle(config.voiceover_style)
      if (config.voiceover_length) setVoiceoverLength(config.voiceover_length)
      if (config.edge_glow !== undefined) setEdgeGlow(config.edge_glow)
      if (config.watermark_enabled !== undefined) setWatermarkEnabled(config.watermark_enabled)
      if (config.watermark_text) setWatermarkText(config.watermark_text)
      if (config.watermark_position) setWatermarkPosition(config.watermark_position)
      if (config.watermark_opacity != null) setWatermarkOpacity(config.watermark_opacity)

      setLoadGeminiJson(true)
    }
  }, [location.state])

  const handleFileUpload = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return

    setUploading(true)
    setError('')
    try {
      const result = await uploadVideo(file)
      setUploadFilename(result.filename)
      setMode('upload')
    } catch (err) {
      setError(err.message)
    } finally {
      setUploading(false)
    }
  }

  const activePreset = GEMINI_PRESETS[geminiPreset] || GEMINI_PRESETS.auto_hydrogen
  const previewChain = activePreset.autoFallback
    ? [activePreset.primary, ...activePreset.fallbacks]
    : [activePreset.primary]

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    if (mode === 'url' && !url.trim()) {
      setError('URL tidak boleh kosong')
      return
    }
    if (mode === 'upload' && !uploadFilename) {
      setError('Silakan upload video terlebih dahulu')
      return
    }
    if (mode === 'reuse' && !reuseJobId.trim()) {
      setError('Job ID tidak boleh kosong')
      return
    }
    if (aiProvider === 'vllm' && vllmModel.trim() && !/^[A-Za-z0-9._:/@+-]{1,256}$/.test(vllmModel.trim())) {
      setError('Nama model vLLM tidak valid')
      return
    }
    if (aiProvider === 'vllm' && localMaxTokens !== '' && (!Number.isInteger(Number(localMaxTokens)) || Number(localMaxTokens) < 1 || Number(localMaxTokens) > 131072)) {
      setError('Batas token output harus berupa angka bulat antara 1 dan 131072')
      return
    }

    setSubmitting(true)
    try {
      const payload = {
        ...(mode === 'url' ? { url: url.trim() } : mode === 'upload' ? { upload_filename: uploadFilename } : {}),
        source,
        clips,
        ratio,
        source_height: renderHeight === 'source' ? 'max' : renderHeight,
        render_height: renderHeight,
        hook_duration: hookDuration,
        words_per_sub: wordsPerSub,
        font_style: fontStyle,
        advanced_text: advancedText,
        face_detector: faceDetector,
        use_split_screen: framingMode === 'split',
        use_camera_switch: framingMode === 'camera_switch',
        static_crop: framingMode === 'static',
        whisper_model: whisperModel,
        whisper_device: whisperDevice,
        whisper_compute_type: whisperDevice === 'cpu' ? 'int8' : 'auto',
        ai_provider: aiProvider,
        gemini_model: activePreset.primary,
        gemini_auto_fallback: activePreset.autoFallback,
        gemini_fallback_models: activePreset.fallbacks,
        ...(aiProvider === 'vllm' && vllmModel.trim() ? { vllm_model: vllmModel.trim() } : {}),
        ...(aiProvider === 'vllm' && localMaxTokens !== '' ? { local_max_tokens: Number(localMaxTokens) } : {}),
        use_broll: useBroll,
        use_hook_glitch: useHookGlitch,
        use_auto_bgm: useBgm,
        use_karaoke_effect: useKaraoke,
        no_subs: noSubs,
        hook_v2: hookV2,
        silence_trim: silenceTrim,
        no_segment_trim: noSegmentTrim,
        use_dlp_subs: useDlpSubs,
        load_gemini_json: loadGeminiJson,
        voiceover,
        voiceover_lang: voiceoverLang,
        voiceover_style: voiceoverStyle,
        voiceover_length: voiceoverLength,
        edge_glow: edgeGlow,
        watermark_enabled: watermarkEnabled && Boolean(watermarkText.trim()),
        watermark_text: watermarkText.trim() || null,
        watermark_position: watermarkPosition,
        watermark_opacity: watermarkOpacity,
        job_mode: jobMode,
        tracking_mode: jobMode === 'highlight_reel' && trackingMode === 'face' ? 'action' : trackingMode,
        compile_reel: jobMode === 'highlight_reel' ? compileReel : false,
        review_before_render: jobMode !== 'story_recap' ? reviewBeforeRender : false,
        hook_template: hookTemplate,
        hook_template_text: hookTemplateText.trim(),
        hook_template_subtitle: hookTemplateSubtitle.trim(),
        hook_audio_sfx: hookTemplate === 'none' ? 'none' : hookAudioSfx,
        scoreboard_team_a: scoreboardTeamA.trim() || 'HOME',
        scoreboard_team_b: scoreboardTeamB.trim() || 'AWAY',
        scoreboard_score_a: scoreboardScoreA.trim() || '0',
        scoreboard_score_b: scoreboardScoreB.trim() || '0',
        scoreboard_clock: scoreboardClock.trim() || 'LIVE',
        recap_lang: recapLang,
        recap_duration: Number(recapDuration) || 60,
        ...(mode === 'reuse' && reuseJobId.trim() ? { reuse_job_id: reuseJobId.trim() } : {}),
      }

      const job = await createJob(payload)
      navigate(`/job/${job.id}`)
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fade-in">
      <div className="page-header">
        <div>
          <h2>New Clipping Job</h2>
          <p>Ubah video YouTube panjang menjadi klip viral dengan Gemini Auto-Fallback & FFmpeg</p>
        </div>
      </div>

      {sysSettings && aiProvider === 'gemini' && !sysSettings.google_api_key_set && (
        <div
          className="card"
          style={{
            marginBottom: '16px',
            borderColor: 'rgba(245, 158, 11, 0.35)',
            background: 'rgba(245, 158, 11, 0.08)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
          }}
        >
          <span style={{ fontSize: '13px', color: 'var(--warning)' }}>
            ⚠️ Google Gemini API Key belum diatur. Masukkan API Key dulu di halaman Settings.
          </span>
          <Link to="/settings" className="btn btn-secondary btn-sm">⚙️ Buka Settings</Link>
        </div>
      )}

      <form onSubmit={handleSubmit}>
        {/* Creative Mode Selector (Mager-style tabs) */}
        <div className="card" style={{ marginBottom: '16px' }}>
          <div style={{ fontSize: '13px', fontWeight: 700, marginBottom: '10px' }}>🎯 Pilih Jenis Hasil</div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '10px' }}>
            {[
              { id: 'clipper', icon: '✂️', label: 'Clipper', desc: 'Potong momen viral otomatis + skor viral' },
              { id: 'highlight_reel', icon: '⚽', label: 'Highlight Reel', desc: 'Olahraga/aksi — framing ikuti bola & papan skor' },
              { id: 'story_recap', icon: '📖', label: 'Story Recap', desc: 'Ringkas video panjang jadi 1 cerita + narator AI' },
            ].map(tab => (
              <button
                key={tab.id}
                type="button"
                className={`btn btn-sm ${jobMode === tab.id ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => {
                  setJobMode(tab.id)
                  if (tab.id === 'highlight_reel') {
                    setTrackingMode('action')
                    if (hookTemplate === 'none') setHookTemplate('scoreboard')
                  }
                }}
              >
                {tab.icon} {tab.label}
              </button>
            ))}
          </div>
          {jobMode === 'clipper' && (
            <ToggleRow
              label="Cek Dulu Sebelum Dirender (Review Mode)"
              desc="AI pilih kandidat klip & skor viral dulu — kamu pilih mana yang disimpan sebelum dirender"
              checked={reviewBeforeRender}
              onChange={setReviewBeforeRender}
            />
          )}
          {jobMode === 'highlight_reel' && (
            <div style={{ display: 'grid', gap: '8px' }}>
              <ToggleRow
                label="Cek Dulu Sebelum Dirender (Review Mode)"
                desc="Tinjau daftar gol/aksi terbaik dulu sebelum dirender"
                checked={reviewBeforeRender}
                onChange={setReviewBeforeRender}
              />
              <ToggleRow
                label="Gabung Jadi 1 Highlight Reel (Kompilasi)"
                desc="Otomatis menyatukan semua highlight terpilih menjadi highlight_reel_ready.mp4"
                checked={compileReel}
                onChange={setCompileReel}
              />
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Mode Pelacakan Kamera Vertikal</label>
                <select className="form-select" value={trackingMode} onChange={(e) => setTrackingMode(e.target.value)}>
                  <option value="action">Action / Ball Tracking (Ikuti Gerak Permainan)</option>
                  <option value="auto">Auto (Wajah + Fallback Gerak)</option>
                  <option value="face">Face Tracking (Wajah Saja)</option>
                </select>
              </div>
            </div>
          )}
          {jobMode === 'story_recap' && (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Bahasa Narator AI</label>
                <select className="form-select" value={recapLang} onChange={(e) => setRecapLang(e.target.value)}>
                  <option value="id">Bahasa Indonesia (ArdiNeural)</option>
                  <option value="en">English (GuyNeural)</option>
                </select>
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Target Durasi Cerita (detik)</label>
                <input
                  className="form-input"
                  type="number"
                  min="25"
                  max="120"
                  value={recapDuration}
                  onChange={(e) => setRecapDuration(Number(e.target.value) || 60)}
                />
              </div>
            </div>
          )}
        </div>

        {/* Source Selection */}
        <div className="card" style={{ marginBottom: '16px' }}>
          <h3 className="card-title" style={{ marginBottom: '16px' }}>📥 Sumber Video</h3>

          <div style={{ display: 'flex', gap: '8px', marginBottom: '16px', flexWrap: 'wrap' }}>
            <button
              type="button"
              className={`btn ${mode === 'url' ? 'btn-primary' : 'btn-secondary'} btn-sm`}
              onClick={() => setMode('url')}
            >
              🔗 Dari URL
            </button>
            <button
              type="button"
              className={`btn ${mode === 'upload' ? 'btn-primary' : 'btn-secondary'} btn-sm`}
              onClick={() => setMode('upload')}
            >
              📁 Upload File
            </button>
            <button
              type="button"
              className={`btn ${mode === 'reuse' ? 'btn-primary' : 'btn-secondary'} btn-sm`}
              onClick={() => setMode('reuse')}
            >
              🔁 Reuse Job
            </button>
          </div>

          {mode === 'url' && (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 190px', gap: '12px' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">URL Video</label>
                <input
                  className="form-input"
                  type="url"
                  placeholder="https://www.youtube.com/watch?v=..."
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
                <p className="form-hint">Mendukung YouTube, TikTok, Instagram, Google Drive</p>
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Platform</label>
                <select className="form-select" value={source} onChange={(e) => setSource(e.target.value)}>
                  <option value="youtube">YouTube</option>
                  <option value="tiktok">TikTok</option>
                  <option value="instagram">Instagram</option>
                  <option value="gdrive">Google Drive</option>
                </select>
              </div>
            </div>
          )}

          {mode === 'upload' && (
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">Upload Video Lokal</label>
              {uploadFilename ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                  <span style={{ color: 'var(--success)' }}>✅ {uploadFilename}</span>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setUploadFilename(''); fileRef.current?.click() }}>
                    Ganti File
                  </button>
                </div>
              ) : (
                <div>
                  <input
                    ref={fileRef}
                    type="file"
                    accept="video/*"
                    onChange={handleFileUpload}
                    style={{ display: 'none' }}
                  />
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => fileRef.current?.click()}
                    disabled={uploading}
                  >
                    {uploading ? <><span className="spinner"></span> Uploading...</> : '📁 Pilih File Video'}
                  </button>
                  <p className="form-hint">MP4, MKV, AVI, MOV, WebM (maks 2GB)</p>
                </div>
              )}
            </div>
          )}

          {mode === 'reuse' && (
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">Reuse Job ID</label>
              <input
                className="form-input"
                type="text"
                placeholder="Contoh: d20b47341e08"
                value={reuseJobId}
                onChange={(e) => setReuseJobId(e.target.value)}
              />
              <p className="form-hint">Pakai ulang video hasil download & JSON AI sebelumnya agar hemat waktu dan token.</p>
            </div>
          )}
        </div>

        {/* Main Config Grid */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(310px, 1fr))', gap: '16px', marginBottom: '16px' }}>
          {/* AI & Gemini Fallback */}
          <div className="config-section">
            <h4>🤖 AI Kurator & Transkripsi</h4>
            <div className="form-group">
              <label className="form-label">AI Provider</label>
              <select className="form-select" value={aiProvider} onChange={(e) => { providerTouched.current = true; setAiProvider(e.target.value) }}>
                <option value="gemini">Google Gemini (Gratis / Free Tier)</option>
                <option value="nvidia">NVIDIA NIM</option>
                <option value="vllm">vLLM (Self-hosted)</option>
              </select>
            </div>

            {aiProvider === 'gemini' && (
              <div className="form-group">
                <label className="form-label">Model Gemini & Auto-Fallback</label>
                <select className="form-select" value={geminiPreset} onChange={(e) => setGeminiPreset(e.target.value)}>
                  {Object.entries(GEMINI_PRESETS).map(([key, item]) => (
                    <option key={key} value={key}>{item.label}</option>
                  ))}
                </select>
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px', marginTop: '8px' }}>
                  {previewChain.map((m, idx) => (
                    <span key={m} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '11px' }}>
                      <span style={{
                        padding: '3px 8px',
                        borderRadius: '999px',
                        background: idx === 0 ? 'var(--accent-dim)' : 'var(--bg-input)',
                        border: `1px solid ${idx === 0 ? 'var(--border-accent)' : 'var(--border-color-hover)'}`,
                        color: idx === 0 ? 'var(--accent-hover)' : 'var(--text-secondary)',
                        fontFamily: 'var(--font-mono)',
                      }}>
                        {idx + 1}. {m}
                      </span>
                      {idx < previewChain.length - 1 && <span style={{ color: 'var(--text-muted)' }}>→</span>}
                    </span>
                  ))}
                </div>
                <p className="form-hint">
                  {activePreset.autoFallback
                    ? 'Jika model prioritas sibuk (503) atau limit (429), otomatis pindah ke model berikutnya sampai berhasil.'
                    : 'Mode manual: hanya memakai 1 model yang dipilih tanpa fallback.'}
                </p>
              </div>
            )}

            {aiProvider === 'vllm' && (
              <>
                <div className="form-group">
                  <label className="form-label" htmlFor="vllm-model">Model vLLM</label>
                  <input id="vllm-model" className="form-input" maxLength="256" value={vllmModel} onChange={(e) => setVllmModel(e.target.value)} placeholder={vllmDefaults.model || 'Gunakan model default server'} />
                </div>
                <div className="form-group">
                  <label className="form-label" htmlFor="vllm-tokens">Batas token output</label>
                  <input id="vllm-tokens" className="form-input" type="number" min="1" max="131072" step="1" value={localMaxTokens} onChange={(e) => setLocalMaxTokens(e.target.value)} placeholder={String(vllmDefaults.tokens)} />
                </div>
              </>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div className="form-group">
                <label className="form-label">Whisper Model</label>
                <select className="form-select" value={whisperModel} onChange={(e) => setWhisperModel(e.target.value)}>
                  <option value="base">base (Tercepat / CPU)</option>
                  <option value="small">small (Cepat & Bagus)</option>
                  <option value="medium">medium (Seimbang)</option>
                  <option value="large-v3">large-v3 (Terbaik / GPU)</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Device</label>
                <select
                  className="form-select"
                  value={whisperDevice}
                  onChange={(e) => { deviceTouched.current = true; setWhisperDevice(e.target.value) }}
                >
                  <option value="auto">Auto</option>
                  <option value="cpu">CPU (int8)</option>
                  <option value="cuda">CUDA (GPU)</option>
                </select>
              </div>
            </div>
            <ToggleRow
              label="YouTube Auto-Subs (Cepat)"
              desc="Pakai subtitle bawaan YouTube dulu sebelum Whisper"
              checked={useDlpSubs}
              onChange={setUseDlpSubs}
            />
          </div>

          {/* Basic & Framing Settings */}
          <div className="config-section">
            <h4>🎯 Format, Framing & Podcast</h4>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div className="form-group">
                <label className="form-label">Jumlah Klip</label>
                <input className="form-input" type="number" min="1" max="30" value={clips} onChange={(e) => setClips(parseInt(e.target.value) || 5)} />
              </div>
              <div className="form-group">
                <label className="form-label">Resolusi Output</label>
                <select className="form-select" value={renderHeight} onChange={(e) => setRenderHeight(e.target.value)}>
                  <option value="720">720p (Render Cepat)</option>
                  <option value="1080">1080p Full HD</option>
                  <option value="source">Ikuti Source (hingga 2K)</option>
                </select>
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">Rasio Aspek</label>
              <select className="form-select" value={ratio} onChange={(e) => setRatio(e.target.value)}>
                <option value="9:16">9:16 (Vertikal — Shorts / TikTok / Reels)</option>
                <option value="16:9">16:9 (Horizontal — YouTube)</option>
                <option value="1:1">1:1 (Square — Feed)</option>
                <option value="4:5">4:5 (Portrait IG/FB)</option>
                <option value="3:4">3:4 (Portrait Klasik)</option>
              </select>
            </div>

            <div className="form-group">
              <label className="form-label">Mode Framing</label>
              <select className="form-select" value={framingMode} onChange={(e) => setFramingMode(e.target.value)}>
                <option value="track">Smart Face-Tracking (Auto Ikuti Wajah)</option>
                <option value="split">Podcast Split-Screen (Atas-Bawah · butuh HF Token)</option>
                <option value="camera_switch">Podcast Camera Switch (Aktif Speaker · butuh HF Token)</option>
                <option value="static">Static Center Crop (Paling Cepat)</option>
              </select>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div className="form-group">
                <label className="form-label">Gaya Font Subtitle</label>
                <select className="form-select" value={fontStyle} onChange={(e) => setFontStyle(e.target.value)}>
                  <option value="HORMOZI">Hormozi (Bold)</option>
                  <option value="DEFAULT">Default (Montserrat)</option>
                  <option value="STORYTELLER">Storyteller (Inter)</option>
                  <option value="CINEMATIC">Cinematic (Bebas Neue)</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Face Detector</label>
                <select className="form-select" value={faceDetector} onChange={(e) => setFaceDetector(e.target.value)}>
                  <option value="mediapipe">MediaPipe (Cepat, CPU)</option>
                  <option value="yolo">YOLOv8 (Akurat, GPU)</option>
                </select>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Durasi Hook (detik)</label>
                <input className="form-input" type="number" min="1" max="10" value={hookDuration} onChange={(e) => setHookDuration(parseInt(e.target.value) || 3)} />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Kata / Subtitle</label>
                <input className="form-input" type="number" min="1" max="15" value={wordsPerSub} onChange={(e) => setWordsPerSub(parseInt(e.target.value) || 5)} />
              </div>
            </div>
          </div>

          {/* Editing Feature Toggles */}
          <div className="config-section">
            <h4>✨ Efek Editing & Subtitle</h4>
            <ToggleRow label="Karaoke Subtitle (.ASS)" desc="Highlight teks per-kata ala Hormozi" checked={useKaraoke} onChange={setUseKaraoke} />
            <ToggleRow label="Kinetic Typography" desc="Animasi bounce/stagger penekanan kata" checked={advancedText} onChange={setAdvancedText} />
            <ToggleRow label="Hook TV Glitch" desc="Transisi glitch sinematik setelah hook" checked={useHookGlitch} onChange={setUseHookGlitch} />
            <ToggleRow label="Multi-Hook Intro (V2)" desc="3 potongan hook cepat dengan flash" checked={hookV2} onChange={setHookV2} />
            <ToggleRow label="Auto B-Roll (Pexels)" desc="Sisipkan stock footage otomatis (butuh Pexels key)" checked={useBroll} onChange={setUseBroll} />
            <ToggleRow label="Auto BGM & Ducking" desc="Musik latar lokal otomatis mengecil saat bicara" checked={useBgm} onChange={setUseBgm} />
            <ToggleRow label="Silence Trim" desc="Potong jeda hening/dead air" checked={silenceTrim} onChange={setSilenceTrim} />
            <ToggleRow label="Nonaktifkan Segment Trim" desc="Jangan potong bagian tengah klip" checked={noSegmentTrim} onChange={setNoSegmentTrim} />
            <ToggleRow label="Tanpa Subtitle" desc="Render video bersih tanpa teks" checked={noSubs} onChange={setNoSubs} />
            {mode === 'reuse' && (
              <ToggleRow label="Bypass AI (Pakai Cache)" desc="Gunakan ulang hasil JSON Gemini sebelumnya" checked={loadGeminiJson} onChange={setLoadGeminiJson} />
            )}
          </div>
        </div>

        {/* Voice-Over & Watermark */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(310px, 1fr))', gap: '16px', marginBottom: '16px' }}>
          <div className="config-section">
            <h4>🎙️ AI Voice-Over Komentar (Gratis · edge-tts)</h4>
            <ToggleRow
              label="Aktifkan AI Voice-Over"
              desc="Gemini buat skrip reaksi/analisis + dubbing gratis edge-tts"
              checked={voiceover}
              onChange={setVoiceover}
            />
            {voiceover && (
              <div style={{ marginTop: '12px', display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '10px' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">Bahasa</label>
                  <select className="form-select" value={voiceoverLang} onChange={(e) => setVoiceoverLang(e.target.value)}>
                    <option value="id">Indonesia</option>
                    <option value="en">English</option>
                  </select>
                </div>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">Gaya</label>
                  <select className="form-select" value={voiceoverStyle} onChange={(e) => setVoiceoverStyle(e.target.value)}>
                    <option value="analysis">Analisis</option>
                    <option value="reaction">Reaksi</option>
                    <option value="lesson">Pelajaran</option>
                    <option value="summary">Ringkasan</option>
                  </select>
                </div>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">Panjang</label>
                  <select className="form-select" value={voiceoverLength} onChange={(e) => setVoiceoverLength(e.target.value)}>
                    <option value="short">Pendek (~10s)</option>
                    <option value="normal">Sedang (~30s)</option>
                    <option value="long">Panjang (~50s)</option>
                  </select>
                </div>
              </div>
            )}
            {voiceover && (
              <div style={{ marginTop: '8px' }}>
                <ToggleRow label="Ambient Edge Glow" desc="Efek cahaya tepi di seluruh klip" checked={edgeGlow} onChange={setEdgeGlow} />
              </div>
            )}
          </div>

          <div className="config-section">
            <h4>🏷️ Watermark Teks (Opsional)</h4>
            <ToggleRow
              label="Aktifkan Watermark"
              desc="Tambahkan nama channel/brand di hasil klip"
              checked={watermarkEnabled}
              onChange={setWatermarkEnabled}
            />
            {watermarkEnabled && (
              <div style={{ marginTop: '12px' }}>
                <div className="form-group">
                  <label className="form-label">Teks Watermark</label>
                  <input
                    className="form-input"
                    type="text"
                    maxLength={80}
                    placeholder="@ChannelKamu"
                    value={watermarkText}
                    onChange={(e) => setWatermarkText(e.target.value)}
                  />
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 120px', gap: '10px' }}>
                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label className="form-label">Posisi</label>
                    <select className="form-select" value={watermarkPosition} onChange={(e) => setWatermarkPosition(e.target.value)}>
                      <option value="top-left">Atas Kiri</option>
                      <option value="top-center">Atas Tengah</option>
                      <option value="top-right">Atas Kanan</option>
                      <option value="center-left">Tengah Kiri</option>
                      <option value="center">Tengah</option>
                      <option value="center-right">Tengah Kanan</option>
                      <option value="bottom-left">Bawah Kiri</option>
                      <option value="bottom-center">Bawah Tengah</option>
                      <option value="bottom-right">Bawah Kanan</option>
                    </select>
                  </div>
                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label className="form-label">Opacity (%)</label>
                    <input
                      className="form-input"
                      type="number"
                      min="10"
                      max="100"
                      value={watermarkOpacity}
                      onChange={(e) => setWatermarkOpacity(parseInt(e.target.value) || 70)}
                    />
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Hook Templates Siap Pakai */}
        <div className="config-section" style={{ marginBottom: '16px' }}>
          <h4>🎣 Template Hook Siap Pakai & Audio Hook</h4>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '10px', marginBottom: '10px' }}>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">Template Visual</label>
              <select className="form-select" value={hookTemplate} onChange={(e) => setHookTemplate(e.target.value)}>
                <option value="none">Tanpa Template (Standar)</option>
                <option value="quote">💬 Quote Card</option>
                <option value="typewriter">⌨️ Typewriter (Ketik Animasi)</option>
                <option value="breaking_news">🚨 Breaking News + Ticker</option>
                <option value="scoreboard">⚽ Papan Skor (Scoreboard)</option>
              </select>
            </div>
            {hookTemplate !== 'none' && (
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Audio Hook SFX</label>
                <select className="form-select" value={hookAudioSfx} onChange={(e) => setHookAudioSfx(e.target.value)}>
                  <option value="auto">Otomatis sesuai template</option>
                  <option value="whoosh">Whoosh</option>
                  <option value="typewriter">Ketik Typewriter</option>
                  <option value="news_chime">Breaking News Chime</option>
                  <option value="whistle">Peluit Olahraga</option>
                  <option value="none">Tanpa Audio SFX</option>
                </select>
              </div>
            )}
          </div>
          {hookTemplate !== 'none' && (
            <div style={{ display: 'grid', gap: '10px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">Teks Hook (kosongkan = otomatis dari judul klip)</label>
                  <input className="form-input" type="text" maxLength={160} placeholder="Contoh: Rahasia yang jarang dibahas..." value={hookTemplateText} onChange={(e) => setHookTemplateText(e.target.value)} />
                </div>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">Subteks / Penulis / Ticker</label>
                  <input className="form-input" type="text" maxLength={160} placeholder="Contoh: @ChannelKamu atau breaking ticker" value={hookTemplateSubtitle} onChange={(e) => setHookTemplateSubtitle(e.target.value)} />
                </div>
              </div>
              {hookTemplate === 'scoreboard' && (
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 70px 1fr 70px 100px', gap: '8px' }}>
                  <input className="form-input" placeholder="Tim A" value={scoreboardTeamA} onChange={(e) => setScoreboardTeamA(e.target.value)} />
                  <input className="form-input" placeholder="0" value={scoreboardScoreA} onChange={(e) => setScoreboardScoreA(e.target.value)} />
                  <input className="form-input" placeholder="Tim B" value={scoreboardTeamB} onChange={(e) => setScoreboardTeamB(e.target.value)} />
                  <input className="form-input" placeholder="0" value={scoreboardScoreB} onChange={(e) => setScoreboardScoreB(e.target.value)} />
                  <input className="form-input" placeholder="88'" value={scoreboardClock} onChange={(e) => setScoreboardClock(e.target.value)} />
                </div>
              )}
            </div>
          )}
        </div>

        {/* Error */}
        {error && (
          <div style={{ background: 'var(--error-dim)', border: '1px solid rgba(239,68,68,0.2)', borderRadius: 'var(--radius-md)', padding: '12px 16px', marginBottom: '16px', color: 'var(--error)', fontSize: '13px' }}>
            ⚠️ {error}
          </div>
        )}

        {/* Submit */}
        <button type="submit" className="btn btn-primary" disabled={submitting} style={{ fontSize: '14px', padding: '12px 28px' }}>
          {submitting ? <><span className="spinner"></span> Memproses...</> : '🚀 Mulai Clipping'}
        </button>
      </form>
    </div>
  )
}

function ToggleRow({ label, desc, checked, onChange }) {
  return (
    <div className="toggle-row">
      <div>
        <div className="toggle-label">{label}</div>
        {desc && <div className="toggle-desc">{desc}</div>}
      </div>
      <label className="toggle-switch">
        <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <span className="toggle-slider"></span>
      </label>
    </div>
  )
}

export default NewJob
