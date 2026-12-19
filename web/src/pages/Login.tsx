import { useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { Shield } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { ErrorBox, Field } from '../components/ui'

export default function Login() {
  const { me, login, phoneLogin, register } = useAuth()
  const [mode, setMode] = useState<'login' | 'phone' | 'register'>('login')
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [codeSent, setCodeSent] = useState('')
  const [phoneOk, setPhoneOk] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [org, setOrg] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const location = useLocation()
  const justReset = Boolean((location.state as { reset?: boolean } | null)?.reset)

  useEffect(() => { api.get<{ available: boolean }>('/auth/phone/available').then(r => setPhoneOk(r.available)).catch(() => setPhoneOk(false)) }, [])

  if (me) {
    if (me.user.role === 'agent_only') {
      return <Navigate to={`/agent-chat/${me.user.allowed_agent_slug || 'telm'}`} replace />
    }
    return <Navigate to="/" replace />
  }

  async function sendCode(e?: FormEvent) {
    e?.preventDefault()
    setBusy(true); setError(null)
    try {
      const r = await api.post<{ message: string }>('/auth/phone/request', { phone })
      setCodeSent(r.message); setCode('')
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  async function verify(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setError(null)
    try { await phoneLogin(phone, code) } catch (err) { setError(err) } finally { setBusy(false) }
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setError(null)
    try {
      if (mode === 'login') await login(email, password)
      else await register(org, email, password, name)
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="card w-full max-w-md p-6">
        <div className="mb-6 flex items-center gap-3">
          <Shield className="h-8 w-8 text-indigo-600" />
          <div>
            <h1 className="text-lg font-bold">PT Agent</h1>
            <p className="text-xs text-slate-500">פלטפורמה לסקרי אבטחה ובדיקות חדירה מורשות</p>
          </div>
        </div>
        <div className="mb-4 flex rounded-lg bg-slate-100 p-1 text-sm">
          <button className={`flex-1 rounded-md py-1.5 ${mode === 'login' ? 'bg-white shadow font-semibold' : 'text-slate-600'}`} onClick={() => setMode('login')}>כניסה</button>
          {phoneOk && <button className={`flex-1 rounded-md py-1.5 ${mode === 'phone' ? 'bg-white shadow font-semibold' : 'text-slate-600'}`} onClick={() => { setMode('phone'); setError(null) }}>קוד בוואטסאפ</button>}
          <button className={`flex-1 rounded-md py-1.5 ${mode === 'register' ? 'bg-white shadow font-semibold' : 'text-slate-600'}`} onClick={() => setMode('register')}>פתיחת ארגון חדש</button>
        </div>
        {justReset && (
          <div className="mb-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">הסיסמה עודכנה. אפשר להתחבר עם הסיסמה החדשה.</div>
        )}
        {mode === 'phone' ? (
          !codeSent ? (
            <form onSubmit={sendCode} className="space-y-3">
              <Field label="מספר טלפון" hint="המספר ששמרת בהגדרות החשבון"><input className="input ltr" type="tel" inputMode="tel" value={phone} onChange={e => setPhone(e.target.value)} required autoComplete="tel" placeholder="050-1234567" /></Field>
              <ErrorBox error={error} />
              <button className="btn-primary w-full justify-center" disabled={busy}>{busy ? 'שולח…' : 'שליחת קוד בוואטסאפ'}</button>
            </form>
          ) : (
            <form onSubmit={verify} className="space-y-3">
              <div className="rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-800">{codeSent}</div>
              <Field label="הקוד שקיבלת"><input className="input ltr text-center tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ''))} required /></Field>
              <ErrorBox error={error} />
              <button className="btn-primary w-full justify-center" disabled={busy || code.length !== 6}>{busy ? 'בודק…' : 'כניסה'}</button>
              <div className="flex justify-between text-sm">
                <button type="button" className="text-indigo-600" onClick={() => sendCode()} disabled={busy}>שליחה מחדש</button>
                <button type="button" className="text-slate-500" onClick={() => { setCodeSent(''); setError(null) }}>מספר אחר</button>
              </div>
            </form>
          )
        ) : (
        <form onSubmit={submit} className="space-y-3">
          {mode === 'register' && (
            <>
              <Field label="שם הארגון"><input className="input" value={org} onChange={e => setOrg(e.target.value)} required /></Field>
              <Field label="שם מלא"><input className="input" value={name} onChange={e => setName(e.target.value)} /></Field>
            </>
          )}
          <Field label="אימייל"><input className="input ltr" type="email" value={email} onChange={e => setEmail(e.target.value)} required autoComplete="username" /></Field>
          <Field label="סיסמה" hint={mode === 'register' ? 'לפחות 8 תווים' : undefined}>
            <input className="input ltr" type="password" value={password} onChange={e => setPassword(e.target.value)} required minLength={8} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} />
          </Field>
          <ErrorBox error={error} />
          <button className="btn-primary w-full justify-center" disabled={busy}>{mode === 'login' ? 'כניסה' : 'פתיחת ארגון וכניסה'}</button>
          {mode === 'login' && <Link to="/forgot-password" className="block text-center text-sm text-indigo-600">שכחתי סיסמה</Link>}
        </form>
        )}
        <p className="mt-4 text-xs text-slate-400">הרשאה לבדיקה אינה נובעת מעצם הזנת כתובת אתר. כל ריצה מחייבת חוזה בדיקה מאושר.</p>
      </div>
    </div>
  )
}
