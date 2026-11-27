import { useState, useEffect, useRef } from 'react'
import { changeYoutubeCookies, fetchSettings, updateSettings, testGeminiModels } from '../api'

const PasswordInput = ({ value, onChange, placeholder, isSet }) => {
  const [show, setShow] = useState(false)
  return (
    <div style={{ position: 'relative' }}>
      <input
        className="form-input"
        type={show ? 'text' : 'password'}
        placeholder={isSet ? '••••••••••••••••' : placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        style={{ paddingRight: '40px' }}
      />
      <button
        type="button"
        onClick={() => setShow(!show)}
        style={{
          position: 'absolute',
          right: '12px',
          top: '50%',
          transform: 'translateY(-50%)',
          background: 'none',
          border: 'none',
          color: 'var(--text-secondary)',
          cursor: 'pointer',
          fontSize: '14px',
          padding: '4px',
        }}
        title={show ? 'Hide' : 'Show'}
      >
        {show ? '👀' : '👁️'}
      </button>
    </div>
  )
}

function YoutubeCookies({ settings, onStatus }) {
  const fileInput = useRef(null)
  const [hasSelection, setHasSelection] = useState(false)
  const [pasteMode, setPasteMode] = useState(false)
  const [pasteText, setPasteText] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [isError, setIsError] = useState(false)
  const supported = typeof settings?.youtube_cookies_uploaded === 'boolean'
  const invalid = 'Pilih file cookies.txt format Netscape yang berisi cookies YouTube (maksimal 1 MiB).'

  function selectFile() {
    const file = fileInput.current.files[0]
    if (file && (!file.size || file.size > 20 * 1024 * 1024)) {
      fileInput.current.value = ''
      setHasSelection(false)
      setIsError(true)
      setMessage('File terlalu besar atau kosong (maksimal 20 MiB sebelum difilter).')
    } else {
      setHasSelection(!!file)
      setIsError(false)
      setMessage('')
    }
  }

  async function submit(remove) {
    const payload = remove ? null : (pasteMode ? pasteText : fileInput.current?.files?.[0])
    if (busy || !supported || (!remove && !payload)) return
    setBusy(true)
    setIsError(false)
    setMessage(remove ? 'Menghapus cookies…' : 'Memfilter cookie YouTube & mengunggah…')
    try {
      const status = await changeYoutubeCookies(payload)
      onStatus(previous => ({ ...previous, youtube_cookies_set: status.youtube_cookies_set, youtube_cookies_uploaded: status.youtube_cookies_uploaded }))
      if (fileInput.current) fileInput.current.value = ''
      setHasSelection(false)
      setPasteText('')
      setIsError(false)
      setMessage(
        remove
          ? '✅ Cookies unggahan dihapus.'
          : `✅ ${status.filteredCount} cookie YouTube berhasil disimpan (cookie situs lain otomatis dibuang di browser)!`
      )
    } catch (err) {
      setIsError(true)
      setMessage('❌ ' + (err.message || 'Gagal memperbarui cookies.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="settings-section" style={{ marginTop: '16px' }}>
      <h3>🍪 Cookies YouTube (Opsional)</h3>
      <p className="form-hint" id="cookies-help" style={{ marginBottom: '10px' }}>
        Untuk video yang memicu bot-check atau butuh login, ekspor cookies dari youtube.com dengan ekstensi Get cookies.txt LOCALLY lalu unggah atau tempel isinya di sini (maks 1 MiB).
      </p>

      <div style={{ display: 'flex', gap: '8px', marginBottom: '10px' }}>
        <button type="button" className={`btn btn-sm ${!pasteMode ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setPasteMode(false)}>
          📁 Upload File .txt
        </button>
        <button type="button" className={`btn btn-sm ${pasteMode ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setPasteMode(true)}>
          📋 Tempel Teks Cookies
        </button>
      </div>

      {!pasteMode ? (
        <>
          <label className="form-label" htmlFor="cookies-file">File cookies YouTube (.txt)</label>
          <input id="cookies-file" className="form-input" type="file" accept=".txt,text/plain" aria-describedby="cookies-help" ref={fileInput} onChange={selectFile} disabled={!supported || busy} />
        </>
      ) : (
        <>
          <label className="form-label" htmlFor="cookies-paste">Isi file cookies.txt (format Netscape)</label>
          <textarea
            id="cookies-paste"
            className="form-input"
            rows={5}
            placeholder="# Netscape HTTP Cookie File&#10;.youtube.com	TRUE	/	TRUE	..."
            value={pasteText}
            onChange={(e) => setPasteText(e.target.value)}
            disabled={!supported || busy}
            style={{ fontFamily: 'var(--font-mono)', fontSize: '11px' }}
          />
        </>
      )}

      <p className="form-hint" style={{ marginTop: '6px' }}>
        {!supported
          ? 'Perbarui backend untuk mengunggah cookies.'
          : settings.youtube_cookies_uploaded
            ? '✅ Sesi backend ini memakai cookies yang Anda unggah.'
            : settings.youtube_cookies_set
              ? '✅ Memakai cookies dari konfigurasi backend.'
              : 'Cookies YouTube belum diatur.'}
      </p>
      <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => submit(false)}
          disabled={!supported || (pasteMode ? !pasteText.trim() : !hasSelection) || busy}
        >
          {busy ? 'Mengunggah...' : 'Unggah Cookies'}
        </button>
        {settings?.youtube_cookies_uploaded && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => submit(true)} disabled={busy}>Hapus file unggahan</button>
        )}
      </div>
      {message && (
        <p className="form-hint" role="status" style={{ marginTop: '8px', color: isError ? 'var(--error)' : 'var(--success)' }}>
          {message}
        </p>
      )}
    </div>
  )
}

function Settings() {
  const [settings, setSettings] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')

  // Form fields
  const [googleKey, setGoogleKey] = useState('')
  const [pexelsKey, setPexelsKey] = useState('')
  const [hfToken, setHfToken] = useState('')
  const [nvidiaKey, setNvidiaKey] = useState('')
  const [defaultAiProvider, setDefaultAiProvider] = useState('gemini')
  const [defaultGeminiModel, setDefaultGeminiModel] = useState('gemini-4-hydrogen')
  const [defaultGeminiAutoFallback, setDefaultGeminiAutoFallback] = useState(true)
  const [defaultGeminiFallbacksText, setDefaultGeminiFallbacksText] = useState('gemini-3.8-flash, gemini-3.6-flash')

  // Live Gemini probe state
  const [testing, setTesting] = useState(false)
  const [testResults, setTestResults] = useState(null)
  const [testError, setTestError] = useState('')

  useEffect(() => {
    fetchSettings()
      .then(data => {
        setSettings(data)
        setDefaultAiProvider(data.default_ai_provider || 'gemini')
        setDefaultGeminiModel(data.default_gemini_model || 'gemini-4-hydrogen')
        setDefaultGeminiAutoFallback(data.default_gemini_auto_fallback !== false)
        setDefaultGeminiFallbacksText((data.default_gemini_fallback_models || ['gemini-3.8-flash', 'gemini-3.6-flash']).join(', '))
        setLoading(false)
      })
      .catch(() => setLoading(false))
  }, [])

  const parsedFallbacks = defaultGeminiFallbacksText
    .split(',')
    .map(s => s.trim())
    .filter(Boolean)

  const handleSave = async (e) => {
    e.preventDefault()
    setSaving(true)
    setMsg('')
    try {
      const payload = {}
      if (googleKey) payload.google_api_key = googleKey
      if (pexelsKey) payload.pexels_api_key = pexelsKey
      if (hfToken) payload.hf_token = hfToken
      if (nvidiaKey) payload.nvidia_api_key = nvidiaKey
      if (defaultAiProvider !== settings?.default_ai_provider) payload.default_ai_provider = defaultAiProvider
      if (defaultGeminiModel !== settings?.default_gemini_model) payload.default_gemini_model = defaultGeminiModel
      if (defaultGeminiAutoFallback !== settings?.default_gemini_auto_fallback) {
        payload.default_gemini_auto_fallback = defaultGeminiAutoFallback
      }
      const prevChain = (settings?.default_gemini_fallback_models || []).join(',')
      if (parsedFallbacks.join(',') !== prevChain) {
        payload.default_gemini_fallback_models = parsedFallbacks
      }

      if (Object.keys(payload).length === 0) {
        setMsg('Tidak ada perubahan')
        setSaving(false)
        return
      }

      const updated = await updateSettings(payload)
      setSettings(updated)
      setGoogleKey('')
      setPexelsKey('')
      setHfToken('')
      setNvidiaKey('')
      setMsg('✅ Settings berhasil diperbarui!')
    } catch (err) {
      setMsg('❌ Gagal menyimpan: ' + err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleTestGemini = async () => {
    setTesting(true)
    setTestError('')
    setTestResults(null)
    try {
      const models = defaultGeminiAutoFallback
        ? [defaultGeminiModel, ...parsedFallbacks]
        : [defaultGeminiModel]
      const res = await testGeminiModels({
        ...(googleKey.trim() ? { google_api_key: googleKey.trim() } : {}),
        models,
      })
      setTestResults(res)
    } catch (err) {
      setTestError(err.message)
    } finally {
      setTesting(false)
    }
  }

  if (loading) return <div className="empty-state"><div className="spinner"></div></div>

  return (
    <div className="fade-in">
      <div className="page-header">
        <div>
          <h2>Settings</h2>
          <p>Konfigurasi API keys gratis, rantai fallback Gemini, dan sistem</p>
        </div>
      </div>

      <form onSubmit={handleSave}>
        <div className="settings-grid">
          {/* API Keys */}
          <div className="settings-section">
            <h3>🔑 API Keys (100% Free-Tier Friendly)</h3>

            <div className="form-group">
              <label className="form-label">
                Google Gemini API Key
                {settings?.google_api_key_set && <span style={{ color: 'var(--success)', marginLeft: '8px' }}>✅ Aktif</span>}
              </label>
              <PasswordInput
                value={googleKey}
                onChange={setGoogleKey}
                placeholder="Tempel Gemini API key Anda"
                isSet={settings?.google_api_key_set}
              />
              <p className="form-hint">
                Wajib untuk kurator AI. <a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener" style={{ color: 'var(--accent)' }}>Ambil gratis di AI Studio →</a>
              </p>
            </div>

            <div className="form-group">
              <label className="form-label">
                Pexels API Key (Opsional)
                {settings?.pexels_api_key_set && <span style={{ color: 'var(--success)', marginLeft: '8px' }}>✅ Aktif</span>}
              </label>
              <PasswordInput
                value={pexelsKey}
                onChange={setPexelsKey}
                placeholder="Untuk Auto B-Roll stock footage (gratis)"
                isSet={settings?.pexels_api_key_set}
              />
              <p className="form-hint">Gratis di pexels.com/api — opsional jika pakai fitur B-Roll</p>
            </div>

            <div className="form-group">
              <label className="form-label">
                HuggingFace Token (Opsional)
                {settings?.hf_token_set && <span style={{ color: 'var(--success)', marginLeft: '8px' }}>✅ Aktif</span>}
              </label>
              <PasswordInput
                value={hfToken}
                onChange={setHfToken}
                placeholder="Untuk Podcast Split-Screen / Camera Switch"
                isSet={settings?.hf_token_set}
              />
              <p className="form-hint">Gratis — dibutuhkan untuk Pyannote speaker diarization</p>
            </div>

            <div className="form-group">
              <label className="form-label">
                NVIDIA API Key (Opsional)
                {settings?.nvidia_api_key_set && <span style={{ color: 'var(--success)', marginLeft: '8px' }}>✅ Aktif</span>}
              </label>
              <PasswordInput
                value={nvidiaKey}
                onChange={setNvidiaKey}
                placeholder="Untuk provider NVIDIA NIM"
                isSet={settings?.nvidia_api_key_set}
              />
            </div>
          </div>

          {/* Gemini Fallback & System Info */}
          <div className="settings-section">
            <h3>⚡ Rantai Fallback Gemini & Sistem</h3>

            <div className="form-group">
              <label className="form-label" htmlFor="default-ai-provider">Default AI Provider</label>
              <select id="default-ai-provider" className="form-select" value={defaultAiProvider} onChange={(e) => setDefaultAiProvider(e.target.value)}>
                <option value="gemini">Google Gemini</option>
                <option value="nvidia">NVIDIA NIM</option>
                <option value="vllm">vLLM (Self-hosted)</option>
              </select>
            </div>

            <div className="form-group">
              <label className="form-label">Model Utama Gemini</label>
              <select className="form-select" value={defaultGeminiModel} onChange={(e) => setDefaultGeminiModel(e.target.value)}>
                <option value="gemini-4-hydrogen">gemini-4-hydrogen (Terbaru)</option>
                <option value="gemini-3.8-flash">gemini-3.8-flash</option>
                <option value="gemini-3.6-flash">gemini-3.6-flash (Stabil Free Tier)</option>
                <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite (Paling Ringan)</option>
              </select>
            </div>

            <div className="toggle-row" style={{ marginBottom: '12px' }}>
              <div>
                <div className="toggle-label">Auto-Fallback Otomatis</div>
                <div className="toggle-desc">Jika model utama sibuk (503) / kuota habis (429), lanjut ke cadangan</div>
              </div>
              <label className="toggle-switch">
                <input type="checkbox" checked={defaultGeminiAutoFallback} onChange={(e) => setDefaultGeminiAutoFallback(e.target.checked)} />
                <span className="toggle-slider"></span>
              </label>
            </div>

            {defaultGeminiAutoFallback && (
              <div className="form-group">
                <label className="form-label">Urutan Model Cadangan (pisahkan dengan koma)</label>
                <input
                  className="form-input"
                  type="text"
                  value={defaultGeminiFallbacksText}
                  onChange={(e) => setDefaultGeminiFallbacksText(e.target.value)}
                  placeholder="gemini-3.8-flash, gemini-3.6-flash"
                />
                <p className="form-hint">Contoh: <code>gemini-3.8-flash, gemini-3.6-flash</code></p>
              </div>
            )}

            <div style={{ marginTop: '12px', marginBottom: '16px' }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleTestGemini}
                disabled={testing || (!googleKey.trim() && !settings?.google_api_key_set)}
              >
                {testing ? <><span className="spinner"></span> Mengecek model...</> : '🔍 Cek Status Model Gemini Sekarang'}
              </button>

              {testError && (
                <p style={{ marginTop: '8px', fontSize: '12px', color: 'var(--error)' }}>⚠️ {testError}</p>
              )}

              {testResults && (
                <div style={{ marginTop: '10px', padding: '10px 12px', borderRadius: 'var(--radius-md)', background: 'var(--bg-input)', border: '1px solid var(--border-color-hover)', fontSize: '12px' }}>
                  {testResults.results.map(item => (
                    <div key={item.model} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', padding: '4px 0', borderBottom: '1px solid var(--border-color)' }}>
                      <code style={{ color: 'var(--text-primary)' }}>{item.model}</code>
                      <span style={{
                        color: item.ok ? 'var(--success)' : item.status === 'busy' ? 'var(--warning)' : 'var(--error)',
                        textAlign: 'right',
                      }}>
                        {item.ok ? '✅ Siap' : item.status === 'busy' ? '⏳ Sibuk (503)' : item.status === 'quota_exceeded' ? '🚫 Kuota 0 (429)' : `❌ ${item.message}`}
                      </span>
                    </div>
                  ))}
                  <div style={{ marginTop: '8px', color: testResults.active_model ? 'var(--success)' : 'var(--error)', fontWeight: 600 }}>
                    {testResults.active_model
                      ? `✅ Model yang akan aktif sekarang: ${testResults.active_model}`
                      : '❌ Belum ada model dalam rantai yang merespons.'}
                  </div>
                </div>
              )}
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13px', borderTop: '1px solid var(--border-color)', paddingTop: '12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span style={{ color: 'var(--text-secondary)' }}>GPU</span>
                <span style={{ color: settings?.gpu_available ? 'var(--success)' : 'var(--text-tertiary)' }}>
                  {settings?.gpu_available ? '✅ CUDA Available' : '⚪ CPU Mode (int8)'}
                </span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span style={{ color: 'var(--text-secondary)' }}>Default Whisper</span>
                <span>{settings?.default_whisper_model} ({settings?.default_whisper_device})</span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span style={{ color: 'var(--text-secondary)' }}>Default Ratio</span>
                <span>{settings?.default_ratio}</span>
              </div>
            </div>
          </div>
        </div>

        <YoutubeCookies settings={settings} onStatus={setSettings} />

        {msg && (
          <div style={{ marginTop: '16px', fontSize: '13px', color: msg.startsWith('✅') ? 'var(--success)' : 'var(--error)' }}>
            {msg}
          </div>
        )}

        <button type="submit" className="btn btn-primary" disabled={saving} style={{ marginTop: '20px' }}>
          {saving ? <><span className="spinner"></span> Menyimpan...</> : '💾 Simpan Settings'}
        </button>
      </form>
    </div>
  )
}

export default Settings
