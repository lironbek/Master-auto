import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Shield } from 'lucide-react'
import { api, ApiError } from '../api'
import { ErrorBox, Field } from '../components/ui'

function Shell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="card w-full max-w-md p-6">
        <div className="mb-6 flex items-center gap-3">
          <Shield className="h-8 w-8 text-indigo-600" />
          <div>
            <h1 className="text-lg font-bold">{title}</h1>
            <p className="text-xs text-slate-500">מרכז הבקרה</p>
          </div>
        </div>
        {children}
      </div>
    </div>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [done, setDone] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setError(null)
    try {
      const r = await api.post<{ message: string }>('/auth/forgot-password', { email })
      setDone(r.message)
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  return (
    <Shell title="שכחתי סיסמה">
      {done ? (
        <div className="space-y-4">
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{done}</div>
          <p className="text-xs text-slate-500">הקישור בתוקף לשעה אחת ולשימוש חד-פעמי. אם ההודעה לא הגיעה, כדאי לבדוק גם בתיקיית הספאם.</p>
          <Link to="/login" className="btn-primary w-full justify-center">חזרה לכניסה</Link>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3">
          <p className="text-sm text-slate-600">יש להזין את כתובת האימייל של המשתמש, ונשלח אליה קישור לבחירת סיסמה חדשה.</p>
          <Field label="אימייל"><input className="input ltr" type="email" value={email} onChange={e => setEmail(e.target.value)} required autoComplete="username" autoFocus /></Field>
          <ErrorBox error={error} />
          <button className="btn-primary w-full justify-center" disabled={busy}>{busy ? 'שולח…' : 'שליחת קישור לאיפוס'}</button>
          <Link to="/login" className="block text-center text-sm text-indigo-600">חזרה לכניסה</Link>
        </form>
      )}
    </Shell>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const nav = useNavigate()
  const [pw, setPw] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [invalidLink, setInvalidLink] = useState(!token)
  const [done, setDone] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (pw !== confirm) { setError(new Error('הסיסמאות אינן תואמות.')); return }
    setBusy(true); setError(null)
    try {
      await api.post('/auth/reset-password', { token, new_password: pw })
      setDone(true)
      setTimeout(() => nav('/login', { replace: true, state: { reset: true } }), 2000)
    } catch (err) {
      if (err instanceof ApiError && err.status === 400 && typeof err.detail === 'string' && err.detail.includes('קישור')) setInvalidLink(true)
      setError(err)
    } finally { setBusy(false) }
  }

  return (
    <Shell title="בחירת סיסמה חדשה">
      {done ? (
        <div className="space-y-4">
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">הסיסמה עודכנה. מעבירים אותך למסך הכניסה…</div>
          <Link to="/login" className="btn-primary w-full justify-center">למסך הכניסה</Link>
        </div>
      ) : invalidLink ? (
        <div className="space-y-4">
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">הקישור לאיפוס הסיסמה אינו תקף, כבר נוצל או שפג תוקפו.</div>
          <Link to="/forgot-password" className="btn-primary w-full justify-center">בקשת קישור חדש</Link>
          <Link to="/login" className="block text-center text-sm text-indigo-600">חזרה לכניסה</Link>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3">
          <Field label="סיסמה חדשה" hint="לפחות 8 תווים">
            <input className="input ltr" type="password" value={pw} onChange={e => setPw(e.target.value)} required minLength={8} autoComplete="new-password" autoFocus />
          </Field>
          <Field label="אימות סיסמה חדשה">
            <input className="input ltr" type="password" value={confirm} onChange={e => setConfirm(e.target.value)} required minLength={8} autoComplete="new-password" />
          </Field>
          <ErrorBox error={error} />
          <button className="btn-primary w-full justify-center" disabled={busy}>{busy ? 'שומר…' : 'שמירת סיסמה חדשה'}</button>
        </form>
      )}
    </Shell>
  )
}
