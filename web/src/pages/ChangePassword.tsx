import { useState, type FormEvent } from 'react'
import { api } from '../api'
import { Card, ErrorBox, Field } from '../components/ui'

export default function ChangePassword() {
  const [cur, setCur] = useState('')
  const [pw, setPw] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [done, setDone] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setDone(false)
    if (pw !== confirm) { setError(new Error('הסיסמאות אינן תואמות.')); return }
    setBusy(true); setError(null)
    try {
      await api.post('/auth/change-password', { current_password: cur, new_password: pw })
      setDone(true); setCur(''); setPw(''); setConfirm('')
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  return (
    <div className="max-w-md space-y-4">
      <div><h1 className="text-xl font-bold">החלפת סיסמה</h1><p className="text-sm text-slate-500">אחרי ההחלפה, החיבורים שלך במכשירים אחרים ינותקו.</p></div>
      <Card>
        <form onSubmit={submit} className="space-y-3">
          <Field label="סיסמה נוכחית"><input className="input ltr" type="password" value={cur} onChange={e => setCur(e.target.value)} required autoComplete="current-password" /></Field>
          <Field label="סיסמה חדשה" hint="לפחות 8 תווים"><input className="input ltr" type="password" value={pw} onChange={e => setPw(e.target.value)} required minLength={8} autoComplete="new-password" /></Field>
          <Field label="אימות סיסמה חדשה"><input className="input ltr" type="password" value={confirm} onChange={e => setConfirm(e.target.value)} required minLength={8} autoComplete="new-password" /></Field>
          <ErrorBox error={error} />
          {done && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">הסיסמה עודכנה.</div>}
          <button className="btn-primary" disabled={busy}>{busy ? 'שומר…' : 'עדכון סיסמה'}</button>
        </form>
      </Card>
    </div>
  )
}
