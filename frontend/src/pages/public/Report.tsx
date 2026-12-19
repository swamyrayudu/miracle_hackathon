import { Camera, Check, Copy, Crosshair, FileText, ImagePlus, Loader2, MapPin, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { LocationMap } from '../../components/MapView'
import PublicShell from '../../components/PublicShell'
import { ErrorBox } from '../../components/ui'
import { api, errorMessage } from '../../lib/api'
import { CATEGORY_LABELS } from '../../lib/format'

type GeoState = 'idle' | 'locating' | 'ok' | 'denied' | 'unavailable'
const MAX_PHOTOS = 5
const MAX_MB = 10

export default function Report() {
  const [photos, setPhotos] = useState<File[]>([])
  const [docs, setDocs] = useState<File[]>([])
  const [lat, setLat] = useState<number | null>(null)
  const [lng, setLng] = useState<number | null>(null)
  const [accuracy, setAccuracy] = useState<number | null>(null)
  const [geo, setGeo] = useState<GeoState>('idle')
  const [category, setCategory] = useState('')
  const [description, setDescription] = useState('')
  const [landmark, setLandmark] = useState('')
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [email, setEmail] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<{ tracking_code: string; location_source: string } | null>(null)
  const [copied, setCopied] = useState(false)

  const previews = useMemo(() => photos.map((f) => URL.createObjectURL(f)), [photos])
  useEffect(() => () => previews.forEach((u) => URL.revokeObjectURL(u)), [previews])

  const locate = () => {
    if (!('geolocation' in navigator)) return setGeo('unavailable')
    setGeo('locating')
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLat(+pos.coords.latitude.toFixed(6)); setLng(+pos.coords.longitude.toFixed(6))
        setAccuracy(Math.round(pos.coords.accuracy)); setGeo('ok')
      },
      (err) => setGeo(err.code === err.PERMISSION_DENIED ? 'denied' : 'unavailable'),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 },
    )
  }
  useEffect(locate, [])

  const addPhotos = (files: FileList | null) => {
    if (!files) return
    setError(null)
    const ok = Array.from(files).filter((f) => {
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(f.type)) { setError(`${f.name}: please use JPG, PNG or WEBP photos`); return false }
      if (f.size > MAX_MB * 1024 * 1024) { setError(`${f.name} is larger than ${MAX_MB} MB`); return false }
      return true
    })
    setPhotos((p) => [...p, ...ok].slice(0, MAX_PHOTOS))
  }

  const phoneDigits = phone.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '')
  const phoneValid = /^[6-9]\d{9}$/.test(phoneDigits)
  const canSubmit = photos.length > 0 && name.trim().length >= 2 && phoneValid && !submitting

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!canSubmit) return
    setSubmitting(true); setError(null)
    const form = new FormData()
    form.append('citizen_name', name.trim())
    form.append('citizen_phone', phoneDigits)
    if (email.trim()) form.append('citizen_email', email.trim())
    form.append('description', description.trim())
    if (category) form.append('category', category)
    if (landmark.trim()) form.append('landmark', landmark.trim())
    if (lat !== null && lng !== null) {
      form.append('latitude', String(lat)); form.append('longitude', String(lng))
      if (accuracy) form.append('location_accuracy_m', String(accuracy))
    }
    photos.forEach((p) => form.append('photos', p))
    docs.forEach((d) => form.append('documents', d))
    try {
      setResult(await api.upload('/api/public/complaints', form))
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  if (result) {
    return (
      <PublicShell>
        <div className="mx-auto max-w-lg px-4 py-12">
          <div className="card p-8 text-center">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-600"><Check className="h-7 w-7" /></div>
            <h1 className="mt-4 text-xl font-semibold">Complaint registered</h1>
            <p className="mt-1 text-sm text-slate-500">Our AI agents are analysing your photo and routing it to the right department.</p>
            <div className="mt-6 rounded-xl bg-slate-50 p-4">
              <div className="text-xs uppercase tracking-wide text-slate-400">Your tracking code</div>
              <div className="mt-1 font-mono text-2xl font-bold tracking-wider text-blue-700">{result.tracking_code}</div>
              <button className="btn-secondary mt-3" onClick={() => { navigator.clipboard?.writeText(result.tracking_code); setCopied(true) }}>
                {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />} {copied ? 'Copied' : 'Copy code'}
              </button>
            </div>
            <p className="mt-4 text-xs text-slate-500">Save this code. You will need it and the last 4 digits of your mobile number to track progress.</p>
            <div className="mt-6 flex justify-center gap-2">
              <Link to={`/track/${result.tracking_code}`} className="btn-primary">Track progress</Link>
              <button className="btn-secondary" onClick={() => window.location.reload()}>Report another</button>
            </div>
          </div>
        </div>
      </PublicShell>
    )
  }

  return (
    <PublicShell>
      <form onSubmit={submit} className="mx-auto max-w-3xl space-y-5 px-4 py-8">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Report a civic issue</h1>
          <p className="mt-1 text-sm text-slate-500">No login needed. Fields marked * are required.</p>
        </div>

        {/* 1. Photos */}
        <div className="card p-5">
          <h2 className="flex items-center gap-2 font-semibold"><Camera className="h-5 w-5 text-blue-600" /> 1. Photo of the problem *</h2>
          <p className="mt-1 text-sm text-slate-500">A clear photo helps our AI identify the issue. Up to {MAX_PHOTOS} photos.</p>
          <div className="mt-4 grid grid-cols-3 gap-3 sm:grid-cols-5">
            {previews.map((src, i) => (
              <div key={src} className="group relative aspect-square overflow-hidden rounded-lg border border-slate-200">
                <img src={src} alt={`Photo ${i + 1}`} className="h-full w-full object-cover" />
                <button type="button" onClick={() => setPhotos((p) => p.filter((_, j) => j !== i))}
                  className="absolute right-1 top-1 rounded-full bg-white/90 p-1 text-red-600 shadow" aria-label="Remove photo">
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
            {photos.length < MAX_PHOTOS && (
              <label className="flex aspect-square cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed border-blue-200 bg-blue-50/50 text-blue-600 hover:bg-blue-50">
                <ImagePlus className="h-6 w-6" />
                <span className="text-xs font-medium">Add photo</span>
                <input type="file" accept="image/jpeg,image/png,image/webp" capture="environment" multiple className="hidden"
                  onChange={(e) => { addPhotos(e.target.files); e.target.value = '' }} />
              </label>
            )}
          </div>
        </div>

        {/* 2. Location */}
        <div className="card p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 font-semibold"><MapPin className="h-5 w-5 text-blue-600" /> 2. Location</h2>
            <button type="button" className="btn-secondary py-1.5" onClick={locate} disabled={geo === 'locating'}>
              {geo === 'locating' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Crosshair className="h-4 w-4" />} Use my location
            </button>
          </div>
          <p className="mt-1 text-sm text-slate-500">
            {geo === 'ok' && `Location captured (accuracy about ${accuracy} m). Drag the pin or tap the map if it is not exact.`}
            {geo === 'locating' && 'Getting your location…'}
            {geo === 'denied' && 'Location permission was denied. Tap the map to place the pin, or we will try to read the location from your photo.'}
            {geo === 'unavailable' && 'Could not get your location. Tap the map to place the pin, or we will try to read it from your photo.'}
            {geo === 'idle' && 'Tap the map to place the pin.'}
          </p>
          <div className="mt-3">
            <LocationMap lat={lat} lng={lng} accuracy={accuracy} onChange={(a, b) => { setLat(+a.toFixed(6)); setLng(+b.toFixed(6)); setAccuracy(null); setGeo('ok') }} />
          </div>
          <div className="mt-3">
            <label className="label" htmlFor="landmark">Nearby landmark</label>
            <input id="landmark" className="input" placeholder="e.g. Opposite bus stand, near temple" value={landmark} maxLength={200}
              onChange={(e) => setLandmark(e.target.value)} />
          </div>
        </div>

        {/* 3. Details */}
        <div className="card space-y-4 p-5">
          <h2 className="flex items-center gap-2 font-semibold"><FileText className="h-5 w-5 text-blue-600" /> 3. Details</h2>
          <div>
            <span className="label">Type of problem (optional: AI will detect it from the photo)</span>
            <div className="flex flex-wrap gap-2">
              {Object.entries(CATEGORY_LABELS).filter(([k]) => k !== 'unclassified').map(([k, v]) => (
                <button type="button" key={k} onClick={() => setCategory(category === k ? '' : k)}
                  className={`rounded-full border px-3 py-1.5 text-sm ${category === k ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:border-blue-400'}`}>
                  {v}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="label" htmlFor="desc">Describe the problem</label>
            <textarea id="desc" className="input min-h-24" maxLength={4000} value={description} onChange={(e) => setDescription(e.target.value)}
              placeholder="What is the problem, since when, and who is affected? English or Telugu." />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="name">Your name *</label>
              <input id="name" className="input" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div>
              <label className="label" htmlFor="phone">Mobile number *</label>
              <input id="phone" className="input" required inputMode="tel" placeholder="10-digit mobile" value={phone} onChange={(e) => setPhone(e.target.value)} />
              {phone && !phoneValid && <p className="mt-1 text-xs text-red-600">Enter a valid 10-digit Indian mobile number</p>}
            </div>
            <div className="sm:col-span-2">
              <label className="label" htmlFor="email">Email (optional)</label>
              <input id="email" type="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
          </div>
          <div>
            <span className="label">Supporting documents (optional, PDF)</span>
            <input type="file" accept="application/pdf" multiple className="text-sm"
              onChange={(e) => setDocs(Array.from(e.target.files ?? []).slice(0, 3))} />
          </div>
        </div>

        {error && <ErrorBox message={error} />}
        <div className="flex flex-col-reverse items-stretch gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-slate-500">{photos.length === 0 ? 'Add at least one photo to submit.' : 'By submitting you confirm the information is true.'}</p>
          <button type="submit" className="btn-primary px-6 py-3 text-base" disabled={!canSubmit}>
            {submitting ? <><Loader2 className="h-5 w-5 animate-spin" /> Submitting…</> : 'Submit complaint'}
          </button>
        </div>
      </form>
    </PublicShell>
  )
}
