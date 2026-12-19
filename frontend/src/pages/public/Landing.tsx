import { Bot, Camera, CheckCircle2, MapPin, Search, Send, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import PublicShell from '../../components/PublicShell'

const STEPS = [
  { icon: Camera, title: 'Take a photo', text: 'Photograph the problem: a pothole, a leaking pipe, garbage, a broken street light.' },
  { icon: MapPin, title: 'Share the location', text: 'Your GPS location is attached automatically. You can adjust the pin on the map.' },
  { icon: Bot, title: 'AI agents investigate', text: 'Agents read the photo, find duplicates, check the area history and route it to the right department.' },
  { icon: CheckCircle2, title: 'Officials resolve', text: 'The local body assigns the work, tracks deadlines and verifies the fix before closing.' },
]

export default function Landing() {
  return (
    <PublicShell>
      <section className="bg-gradient-to-b from-blue-700 to-blue-600 text-white">
        <div className="mx-auto grid max-w-5xl gap-10 px-4 py-14 md:grid-cols-2 md:py-20">
          <div>
            <h1 className="text-3xl font-bold leading-tight md:text-4xl">See a civic problem? Report it in under a minute.</h1>
            <p className="mt-4 text-blue-100">No registration, no login. Just a photo, your location and a mobile number to track progress.
              Your complaint reaches the right department of your local body automatically.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/report" className="btn bg-white px-5 py-3 text-base text-blue-700 hover:bg-blue-50"><Send className="h-5 w-5" /> Report an issue</Link>
              <Link to="/track" className="btn border border-white/40 px-5 py-3 text-base text-white hover:bg-white/10"><Search className="h-5 w-5" /> Track complaint</Link>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 self-center text-sm">
            {['Roads', 'Water Supply', 'Electricity', 'Sanitation', 'Construction', 'Public Services'].map((c) => (
              <div key={c} className="rounded-xl bg-white/10 px-4 py-3 font-medium ring-1 ring-white/20">{c}</div>
            ))}
          </div>
        </div>
      </section>
      <section className="mx-auto max-w-5xl px-4 py-12">
        <h2 className="text-xl font-semibold text-slate-900">How it works</h2>
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(({ icon: Icon, title, text }, i) => (
            <div key={title} className="card p-5">
              <div className="flex items-center gap-2 text-blue-600"><Icon className="h-5 w-5" /><span className="text-xs font-semibold">STEP {i + 1}</span></div>
              <div className="mt-2 font-semibold text-slate-900">{title}</div>
              <p className="mt-1 text-sm text-slate-500">{text}</p>
            </div>
          ))}
        </div>
        <div className="mt-8 flex items-start gap-3 rounded-xl border border-blue-100 bg-blue-50 p-4 text-sm text-blue-900">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0" />
          <p>Your phone number is used only to let you track the complaint and is visible only to the officials handling it.
            AI suggestions are always reviewed by an official before any action is taken.</p>
        </div>
      </section>
    </PublicShell>
  )
}
