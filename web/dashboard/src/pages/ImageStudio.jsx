import { useState, useEffect, useRef } from 'react'
import {
  fetchImageTemplates,
  fetchImages,
  uploadReferenceImage,
  generateImages,
  deleteImage,
  resolveMediaUrl,
} from '../api'

function ImageStudio() {
  const fileRef = useRef(null)
  const [templates, setTemplates] = useState([])
  const [history, setHistory] = useState([])
  const [prompt, setPrompt] = useState('')
  const [ratio, setRatio] = useState('auto')
  const [quality, setQuality] = useState('standard')
  const [count, setCount] = useState(1)
  const [enhance, setEnhance] = useState(true)
  const [refs, setRefs] = useState([])
  const [busy, setBusy] = useState(false)
  const [uploadingRef, setUploadingRef] = useState(false)
  const [error, setError] = useState('')

  const loadData = async () => {
    try {
      const [tplRes, histRes] = await Promise.all([fetchImageTemplates(), fetchImages()])
      setTemplates(tplRes.templates || [])
      setHistory(histRes.items || [])
    } catch (err) {
      setError(err.message)
    }
  }

  useEffect(() => {
    loadData()
  }, [])

  const handleUploadRef = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setUploadingRef(true)
    setError('')
    try {
      const res = await uploadReferenceImage(file)
      const nextIdx = refs.length + 1
      setRefs(prev => [...prev, res])
      setPrompt(prev => prev ? `${prev} @gambar${nextIdx}` : `Foto produk studio profesional menggunakan @gambar${nextIdx}`)
    } catch (err) {
      setError(err.message)
    } finally {
      setUploadingRef(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const handleGenerate = async (e) => {
    e.preventDefault()
    if (!prompt.trim()) {
      setError('Tulis permintaan gambar terlebih dahulu.')
      return
    }
    setBusy(true)
    setError('')
    try {
      await generateImages({
        prompt: prompt.trim(),
        ratio,
        quality,
        count: Number(count) || 1,
        enhance,
        reference_files: refs.map(r => r.filename),
      })
      await loadData()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (id) => {
    try {
      await deleteImage(id)
      setHistory(prev => prev.filter(item => item.id !== id))
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="fade-in">
      <div className="page-header">
        <div>
          <h2>🎨 Gambar AI Studio</h2>
          <p>Satu kalimat jadi foto produk, mockup UMKM, poster, atau thumbnail — bebas dipakai tanpa kredit/membership.</p>
        </div>
      </div>

      {/* Template Chips */}
      {templates.length > 0 && (
        <div className="card" style={{ marginBottom: '16px' }}>
          <div style={{ fontSize: '12px', fontWeight: 700, marginBottom: '8px', color: 'var(--text-secondary)' }}>
            ✨ Template Siap Pakai
          </div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            {templates.map(tpl => (
              <button
                key={tpl.id}
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setPrompt(tpl.prompt)
                  if (tpl.ratio) setRatio(tpl.ratio)
                }}
              >
                {tpl.name}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Generator Form */}
      <form onSubmit={handleGenerate} className="card" style={{ marginBottom: '20px' }}>
        <div className="form-group">
          <label className="form-label">Tulis Permintaan Gambar (lampirkan foto & panggil dengan @gambar1, @gambar2)</label>
          <textarea
            className="form-input"
            rows={3}
            placeholder="Contoh: Foto produk kopi susu di meja kayu, cahaya pagi yang hangat..."
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />
        </div>

        {/* Attached Reference Photos */}
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap', marginBottom: '14px' }}>
          <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,.webp" style={{ display: 'none' }} onChange={handleUploadRef} />
          <button type="button" className="btn btn-secondary btn-sm" disabled={uploadingRef} onClick={() => fileRef.current?.click()}>
            {uploadingRef ? 'Mengunggah...' : '📎 Tambah Foto Produk'}
          </button>
          {refs.map((r, idx) => (
            <span key={r.filename} style={{ fontSize: '12px', padding: '4px 10px', borderRadius: '999px', background: 'var(--accent-dim)', color: 'var(--accent-hover)' }}>
              @gambar{idx + 1} ({r.size_kb} KB)
              <button
                type="button"
                style={{ marginLeft: '6px', background: 'none', border: 'none', color: 'inherit', cursor: 'pointer' }}
                onClick={() => setRefs(prev => prev.filter((_, i) => i !== idx))}
              >
                ×
              </button>
            </span>
          ))}
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '10px', marginBottom: '14px' }}>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label">Rasio</label>
            <select className="form-select" value={ratio} onChange={(e) => setRatio(e.target.value)}>
              <option value="auto">Otomatis</option>
              <option value="1:1">1:1 (Square)</option>
              <option value="9:16">9:16 (Story / Reels)</option>
              <option value="16:9">16:9 (Thumbnail)</option>
              <option value="4:5">4:5 (Feed IG)</option>
              <option value="3:4">3:4 (Poster)</option>
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label">Kualitas</label>
            <select className="form-select" value={quality} onChange={(e) => setQuality(e.target.value)}>
              <option value="standard">Standar</option>
              <option value="hd">HD</option>
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label">Jumlah Gambar</label>
            <select className="form-select" value={count} onChange={(e) => setCount(Number(e.target.value))}>
              <option value={1}>1 gambar</option>
              <option value={2}>2 gambar</option>
              <option value={3}>3 gambar</option>
              <option value={4}>4 gambar</option>
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0, display: 'flex', alignItems: 'flex-end' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', cursor: 'pointer', paddingBottom: '8px' }}>
              <input type="checkbox" checked={enhance} onChange={(e) => setEnhance(e.target.checked)} />
              ✨ Enhance Prompt (Gratis)
            </label>
          </div>
        </div>

        {error && <div style={{ color: 'var(--error)', fontSize: '13px', marginBottom: '12px' }}>⚠️ {error}</div>}

        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? '⏳ Membuat Gambar...' : '🎨 Buat Gambar'}
        </button>
      </form>

      {/* Generated Gallery */}
      <h3 style={{ fontSize: '15px', fontWeight: 700, marginBottom: '12px' }}>🖼️ Riwayat Gambar ({history.length})</h3>
      <div className="clip-grid">
        {history.map(item => (
          <div key={item.id} className="clip-card">
            {item.urls?.[0] && (
              <img
                src={resolveMediaUrl(item.urls[0])}
                alt={item.prompt}
                style={{ width: '100%', maxHeight: '320px', objectFit: 'cover', display: 'block' }}
              />
            )}
            <div className="clip-body">
              <div className="clip-title" style={{ fontSize: '13px' }}>{item.prompt}</div>
              <div className="clip-stats">
                <span>{item.ratio}</span>
                <span>{item.quality.toUpperCase()}</span>
                <span>{item.engine}</span>
              </div>
              <div className="clip-actions" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                {(item.urls || []).map((u, idx) => (
                  <a key={u} href={resolveMediaUrl(u)} download className="btn btn-primary btn-sm">
                    ⬇️ PNG {item.urls.length > 1 ? `#${idx + 1}` : ''}
                  </a>
                ))}
                <button type="button" className="btn btn-ghost btn-sm" style={{ color: 'var(--error)' }} onClick={() => handleDelete(item.id)}>
                  🗑️
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

export default ImageStudio
