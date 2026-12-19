import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Download, Printer } from 'lucide-react'
import { api, download, openPrint } from '../../api'
import { Card, Empty, ErrorBox, Field, Spinner, Stat } from '../../components/ui'
import { FirstWorkspace } from '../../components/cc'
import { useWorkspace } from '../../workspace'
import { hhmm, monthStart, ticketSource, today, type BlCustomer, type BlHoursReport } from './types'

const groupings: [string, string][] = [['category', 'קטגוריה של הלקוח (מחלקה / קבוצה)'], ['ticket', 'קריאה'], ['employee', 'מטפל'], ['customer', 'לקוח'], ['month', 'חודש'], ['none', 'ללא קיבוץ']]
const fmtD = (iso: string) => { const s = iso.slice(0, 10); return `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` }

export default function BlHoursReport() {
  const { workspaces, current, loading } = useWorkspace()
  const [customers, setCustomers] = useState<BlCustomer[]>([])
  const [rep, setRep] = useState<BlHoursReport | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [f, setF] = useState({ customer_id: '', from: monthStart(), to: today(), group_by: 'category', category: '', source: '', q: '' })
  const [month, setMonth] = useState('')
  const pickMonth = (ym: string) => { setMonth(ym); if (!ym) return; const [y, m] = ym.split('-').map(Number); const last = new Date(y, m, 0).getDate(); setF(x => ({ ...x, from: `${ym}-01`, to: `${ym}-${String(last).padStart(2, '0')}` })) }
  // No area picked = every area, so customers filed in another area (e.g. Neve Michael) are not hidden.
  const ws = current?.id || ''
  const wsQ = ws ? `workspace_id=${ws}&` : ''
  useEffect(() => { if (workspaces.length) api.get<BlCustomer[]>(`/billing/customers${ws ? `?workspace_id=${ws}` : ''}`).then(cs => { setCustomers(cs); if (!f.customer_id && cs.length === 1) setF(x => ({ ...x, customer_id: cs[0].id })) }).catch(setError) }, [ws, workspaces.length])
  const query = () => `${wsQ}from=${f.from}&to=${f.to}&group_by=${f.group_by}${f.customer_id ? `&customer_id=${f.customer_id}` : ''}${f.category ? `&category=${encodeURIComponent(f.category === '—' ? '' : f.category)}` : ''}${f.source ? `&source=${f.source}` : ''}${f.q ? `&q=${encodeURIComponent(f.q)}` : ''}`
  useEffect(() => { if (workspaces.length) api.get<BlHoursReport>(`/billing/reports/hours?${query()}`).then(setRep).catch(setError) }, [workspaces.length, ws, f.customer_id, f.from, f.to, f.group_by, f.category, f.source, f.q])
  if (loading) return <Spinner />
  if (workspaces.length === 0) return <FirstWorkspace />
  const head = { category: 'קטגוריה', ticket: 'קריאה', employee: 'מטפל', customer: 'לקוח', month: 'חודש' }[f.group_by] ?? ''
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="text-xl font-bold">דוח פירוט עדכוני טיפול</h1><p className="text-sm text-slate-500">הדוח שהלקוח מקבל: זמני טיפול בלבד, בלי סכומים, מקובצים לפי הקטגוריות שלו (המחלקה או הקבוצה של כל קריאה) עם סיכום לכל קטגוריה. אפשר להדפיס, לשמור כ-PDF או לייצא לאקסל.</p></div>
        <div className="flex gap-2"><button className="btn-primary" onClick={() => openPrint(`/billing/reports/hours?${query()}&format=html`)}><Printer className="h-4 w-4" /> הפק דוח ללקוח (הדפסה / PDF)</button><button className="btn-secondary" onClick={() => download(`/billing/reports/hours?${query()}&format=xlsx`, `report_${f.from}_${f.to}.xlsx`)}><Download className="h-4 w-4" /> אקסל</button></div>
      </div>
      <ErrorBox error={error} />
      <Card>
        <div className="grid gap-3 md:grid-cols-4 lg:grid-cols-8">
          <Field label="לקוח"><select className="input" value={f.customer_id} onChange={e => setF({ ...f, customer_id: e.target.value })}><option value="">כל הלקוחות</option>{customers.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
          <Field label="חודש"><input className="input ltr" type="month" value={month} onChange={e => pickMonth(e.target.value)} /></Field>
          <Field label="מתאריך"><input className="input ltr" type="date" value={f.from} onChange={e => { setMonth(''); setF({ ...f, from: e.target.value }) }} /></Field>
          <Field label="עד תאריך"><input className="input ltr" type="date" value={f.to} onChange={e => { setMonth(''); setF({ ...f, to: e.target.value }) }} /></Field>
          <Field label="קטגוריה / סוג"><select className="input" value={f.category} onChange={e => setF({ ...f, category: e.target.value })}><option value="">הכול</option>{(rep?.categories ?? []).map(c => <option key={c} value={c}>{c}</option>)}<option value="—">ללא קטגוריה</option></select></Field>
          <Field label="מקור (פנימי)"><select className="input" value={f.source} onChange={e => setF({ ...f, source: e.target.value })}><option value="">הכול</option>{Object.entries(ticketSource).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="חיפוש"><input className="input" placeholder="כותרת, תיאור, איש קשר…" value={f.q} onChange={e => setF({ ...f, q: e.target.value })} /></Field>
          <Field label="קיבוץ לפי"><select className="input" value={f.group_by} onChange={e => setF({ ...f, group_by: e.target.value })}>{groupings.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        </div>
        <p className="mt-2 text-xs text-slate-500">סינון המקור והסימון "#" ליד קריאה הם מידע פנימי למסך הזה בלבד. הדוח המודפס ללקוח מציג רק תאריך, קריאה, מטפל, תיאור וזמן, עם סיכום לכל חלק.</p>
      </Card>
      {!rep ? <Spinner /> : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="שעות" value={Math.floor(rep.total_minutes / 60)} tone="indigo" />
            <Stat label="דקות נוספות" value={rep.total_minutes % 60} />
            <Stat label="עדכונים" value={rep.entries.length} />
            <Stat label="קריאות" value={rep.tickets} />
            <Stat label={head || 'קבוצות'} value={rep.groups.filter(g => g.name).length} />
          </div>
          {rep.entries.length === 0 ? <Card><Empty>לא נמצאו עדכוני זמן טיפול בתקופה הנבחרת.</Empty></Card> : rep.groups.map(g => (
            <Card key={g.key || '_'} title={g.name ? <span>{head}: {g.name} <span className="badge mr-2 bg-indigo-50 text-indigo-700">{g.entries.length} עדכונים · {hhmm(g.minutes)} שעות</span></span> : 'פירוט עדכוני הטיפול'}>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead><tr className="text-right text-xs text-slate-500"><th className="px-3 py-2 font-medium">תאריך</th><th className="px-3 py-2 font-medium">קריאה</th><th className="px-3 py-2 font-medium">מטפל</th><th className="px-3 py-2 font-medium">תיאור הטיפול</th><th className="px-3 py-2 font-medium">זמן</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {g.entries.map(e => <tr key={e.id}><td className="px-3 py-2 text-xs ltr">{fmtD(e.entry_date)}</td><td className="px-3 py-2"><Link to={`/billing/tickets/${e.ticket_id}`} className="text-indigo-700">{e.ticket_title}</Link>{e.source_id && <span className="badge mr-2 bg-violet-50 text-violet-700 ltr" title={`פנימי: מספר הקריאה במערכת השירות של הלקוח (${ticketSource[e.source ?? 'customer_system']})`}>#{e.source_id}</span>}{e.contact_person && <div className="text-xs text-slate-500">{e.contact_person}</div>}</td><td className="px-3 py-2 text-sm">{e.employee_name || '—'}</td><td className="px-3 py-2 text-sm">{e.description}</td><td className="px-3 py-2 text-sm ltr font-medium">{hhmm(e.minutes)}</td></tr>)}
                  </tbody>
                  <tfoot><tr className="bg-slate-50 font-semibold"><td className="px-3 py-2" colSpan={4}>סה״כ {g.name}</td><td className="px-3 py-2 ltr">{hhmm(g.minutes)}</td></tr></tfoot>
                </table>
              </div>
            </Card>
          ))}
          {rep.entries.length > 0 && <div className="flex justify-between rounded-2xl bg-slate-900 px-5 py-3 text-white"><span className="font-semibold">סה״כ זמן טיפול בתקופה</span><span className="text-lg font-bold ltr">{hhmm(rep.total_minutes)}</span></div>}
        </>
      )}
    </div>
  )
}
