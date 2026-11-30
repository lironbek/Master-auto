import { useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Plus, Printer } from 'lucide-react'
import { api } from '../../api'
import { Card, Empty, ErrorBox, Field, Spinner, Stat, Table } from '../../components/ui'
import { FirstWorkspace } from '../../components/cc'
import { fmtDate } from '../../i18n'
import { useWorkspace } from '../../workspace'
import { hhmm, priorityTone, sourceOf, ticketPriority, ticketSource, ticketSourceTone, ticketStatus, ticketStatusTone, type BlCustomer, type BlEmployee, type BlProduct, type BlTicket } from './types'

export default function BlTickets() {
  const { workspaces, current, qs, loading } = useWorkspace()
  const [params, setParams] = useSearchParams()
  const [items, setItems] = useState<BlTicket[] | null>(null)
  const [customers, setCustomers] = useState<BlCustomer[]>([])
  const [products, setProducts] = useState<BlProduct[]>([])
  const [employees, setEmployees] = useState<BlEmployee[]>([])
  const [error, setError] = useState<unknown>(null)
  const [q, setQ] = useState('')
  const [f, setF] = useState({ month: '', customer_id: '', source: '', category: '' })
  const [printBy, setPrintBy] = useState<'category' | 'customer' | 'month' | 'source' | 'none'>('category')
  const status = params.get('status') ?? 'active'
  const open = params.get('new') === '1'
  const ws = current?.id || workspaces[0]?.id
  const load = () => Promise.all([api.get<BlTicket[]>(`/billing/tickets${qs}`), api.get<BlCustomer[]>(`/billing/customers${qs}`), api.get<BlProduct[]>(`/billing/products${qs}`), api.get<BlEmployee[]>(`/billing/employees${qs}`)])
    .then(([t, c, p, e]) => { setItems(t); setCustomers(c); setProducts(p); setEmployees(e.filter(x => x.active)) }).catch(setError)
  useEffect(() => { if (!loading && workspaces.length) load() }, [qs, loading, workspaces.length])
  if (loading) return <Spinner />
  if (workspaces.length === 0) return <FirstWorkspace />
  const setOpen = (v: boolean) => { const p = new URLSearchParams(params); if (v) p.set('new', '1'); else { p.delete('new'); p.delete('customer') }; setParams(p) }
  const setStatus = (s: string) => { const p = new URLSearchParams(params); p.set('status', s); setParams(p) }
  async function create(e: FormEvent) {
    e.preventDefault(); const fd = new FormData(e.target as HTMLFormElement)
    const cust = customers.find(c => c.id === fd.get('customer_id'))
    try {
      await api.post('/billing/tickets', { workspace_id: cust?.workspace_id || ws, customer_id: fd.get('customer_id'), product_id: fd.get('product_id') || null, employee_id: fd.get('employee_id') || null, title: fd.get('title'), description: fd.get('description'),
        priority: fd.get('priority'), contact_person: fd.get('contact_person'), contact_phone: fd.get('contact_phone'), group_name: fd.get('group_name'), image_url: fd.get('image_url'),
        opened_at: fd.get('opened_at') ? new Date(String(fd.get('opened_at'))).toISOString() : undefined, initial_minutes: Number(fd.get('initial_minutes') || 0) })
      setOpen(false); load()
    } catch (err) { setError(err) }
  }
  const shown = (items ?? []).filter(t => (status === 'all' || (status === 'active' ? ['open', 'in_progress'].includes(t.status) : t.status === status))
    && (!q || `${t.title} ${t.customer_name} ${t.number_label} ${t.contact_person} ${t.description} ${t.source?.id ?? ''}`.toLowerCase().includes(q.toLowerCase()))
    && (!f.month || String(t.opened_at).slice(0, 7) === f.month) && (!f.customer_id || t.customer_id === f.customer_id)
    && (!f.source || sourceOf(t) === f.source) && (!f.category || (t.group_name || '') === (f.category === '—' ? '' : f.category)))
  const categories = Array.from(new Set((items ?? []).map(t => t.group_name || ''))).sort((a, b) => a.localeCompare(b, 'he'))
  const heMonth = (ym: string) => { const m = ['ינואר', 'פברואר', 'מרץ', 'אפריל', 'מאי', 'יוני', 'יולי', 'אוגוסט', 'ספטמבר', 'אוקטובר', 'נובמבר', 'דצמבר'][Number(ym.slice(5, 7)) - 1]; return m ? `${m} ${ym.slice(0, 4)}` : ym }
  const totalMin = shown.reduce((a, t) => a + (t.minutes ?? 0), 0)
  function printList() {
    const esc = (v: unknown) => String(v ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] as string))
    const keyOf = (t: BlTicket) => printBy === 'customer' ? (t.customer_name || '—') : printBy === 'month' ? heMonth(String(t.opened_at).slice(0, 7)) : printBy === 'source' ? ticketSource[sourceOf(t)] : printBy === 'category' ? (t.group_name || 'ללא קטגוריה') : ''
    const groups = new Map<string, BlTicket[]>()
    shown.forEach(t => { const k = keyOf(t); groups.set(k, [...(groups.get(k) ?? []), t]) })
    const head = { category: 'קטגוריה', customer: 'לקוח', month: 'חודש', source: 'מקור', none: '' }[printBy]
    const row = (t: BlTicket) => `<tr><td>${esc(t.number_label)}</td><td>${esc(t.customer_name)}</td><td>${esc(t.title)}${t.group_name && printBy !== 'category' ? `<div class=muted>${esc(t.group_name)}</div>` : ''}</td><td>${esc(t.contact_person)} ${esc(t.contact_phone)}</td><td>${esc(ticketStatus[t.status])}</td><td>${esc(t.employee_name ?? '')}</td><td class=num>${fmtDate(t.opened_at)}</td><td class=num>${hhmm(t.minutes)}</td></tr>`
    const sections = Array.from(groups.entries()).map(([k, ts]) => {
      const mins = ts.reduce((a, t) => a + (t.minutes ?? 0), 0)
      return `${k ? `<h2>${esc(head)}: ${esc(k)} <span class=badge>${ts.length} קריאות · ${hhmm(mins)} שעות</span></h2>` : ''}<table><thead><tr><th>מספר</th><th>לקוח</th><th>כותרת</th><th>איש קשר</th><th>סטטוס</th><th>מטפל</th><th>נפתחה</th><th>זמן</th></tr></thead><tbody>${ts.map(row).join('')}</tbody><tfoot><tr class=sub><td colspan=7>סה"כ ${esc(k)}</td><td class=num>${hhmm(mins)}</td></tr></tfoot></table>`
    }).join('')
    const filters = [f.month && `חודש ${heMonth(f.month)}`, f.customer_id && customers.find(c => c.id === f.customer_id)?.name, f.category && `קטגוריה ${f.category}`, status !== 'all' && ({ active: 'פעילות', open: 'פתוחות', in_progress: 'בטיפול', resolved: 'נפתרו', closed: 'סגורות' }[status] ?? status), q && `חיפוש "${q}"`].filter(Boolean).join(' · ')
    const w = window.open('', '_blank'); if (!w) return
    w.document.write(`<!doctype html><html dir="rtl" lang="he"><head><meta charset="utf-8"><title>ריכוז קריאות שירות</title><style>body{font-family:Heebo,Arial;padding:24px;color:#0f172a}h1{margin:0 0 4px}h2{font-size:15px;margin:22px 0 6px;padding-bottom:4px;border-bottom:2px solid #0f172a}.badge{font-size:11px;font-weight:normal;background:#eef2ff;color:#3730a3;border-radius:999px;padding:2px 8px;margin-right:6px}table{width:100%;border-collapse:collapse;font-size:12px}th,td{border-bottom:1px solid #e2e8f0;padding:6px;text-align:right;vertical-align:top}th{background:#f1f5f9}.num{direction:ltr;text-align:right;white-space:nowrap}.muted{color:#64748b;font-size:11px}.sub td{font-weight:700;background:#f8fafc}.grand{margin-top:18px;display:flex;justify-content:space-between;background:#0f172a;color:#fff;padding:10px 14px;border-radius:10px;font-weight:700}.meta{color:#64748b;font-size:12px}@media print{button{display:none}}</style></head><body><h1>ריכוז קריאות שירות</h1><div class=meta>${esc(filters) || 'כל הקריאות'} · ${shown.length} קריאות · הודפס ${fmtDate(new Date().toISOString())}</div>${sections}<div class=grand><span>סה"כ זמן טיפול</span><span class=num>${hhmm(totalMin)} שעות</span></div><script>window.print()</script></body></html>`)
    w.document.close()
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="text-xl font-bold">קריאות שירות</h1><p className="text-sm text-slate-500">כל קריאה צוברת רישומי זמן, ולקוח יכול לדווח בעצמו דרך קישור חיצוני. עמודת "מקור" היא מידע פנימי בלבד (מערכת השירות של הלקוח / ייבוא / נפתחה כאן) ואינה מופיעה בדוחות ללקוח. ההדפסה מרכזת את הקריאות המסוננות עם סיכום שעות לכל חלק.</p></div>
        <div className="flex gap-2"><button className="btn-secondary" onClick={printList}><Printer className="h-4 w-4" /> הדפסה</button><button className="btn-primary" onClick={() => setOpen(!open)}><Plus className="h-4 w-4" /> קריאה חדשה</button></div>
      </div>
      <ErrorBox error={error} />
      {open && (
        <Card title="קריאה חדשה">
          {customers.length === 0 ? <Empty>אין לקוחות במרחב. <Link to="/billing/customers" className="text-indigo-600">הוסף לקוח</Link> קודם.</Empty> : (
            <form onSubmit={create} className="grid gap-3 md:grid-cols-4">
              <Field label="לקוח"><select className="input" name="customer_id" defaultValue={params.get('customer') ?? customers[0].id} required>{customers.filter(c => c.status !== 'closed').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
              <Field label="מוצר"><select className="input" name="product_id" defaultValue=""><option value="">ללא</option>{products.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
              <Field label="מטפל"><select className="input" name="employee_id" defaultValue={employees[0]?.id ?? ''}><option value="">לא שויך</option>{employees.map(e => <option key={e.id} value={e.id}>{e.name}</option>)}</select></Field>
              <Field label="תאריך פתיחה"><input className="input ltr" name="opened_at" type="datetime-local" defaultValue={new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16)} /></Field>
              <Field label="כותרת"><input className="input" name="title" required /></Field>
              <Field label="איש קשר"><input className="input" name="contact_person" /></Field>
              <Field label="טלפון"><input className="input ltr" name="contact_phone" /></Field>
              <Field label="קבוצה" hint="למשל: בנק שעות, פרויקט, תקלה"><input className="input" name="group_name" /></Field>
              <Field label="עדיפות"><select className="input" name="priority" defaultValue="medium">{Object.entries(ticketPriority).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
              <Field label="זמן ראשוני (דקות)"><input className="input ltr" name="initial_minutes" type="number" min={0} defaultValue={0} /></Field>
              <Field label="קישור לתמונה" hint="כתובת של צילום מסך / תמונה"><input className="input ltr" name="image_url" /></Field>
              <Field label="תיאור"><textarea className="input" name="description" rows={2} /></Field>
              <div className="md:col-span-4 flex gap-2"><button className="btn-primary">פתיחת קריאה</button><button type="button" className="btn-secondary" onClick={() => setOpen(false)}>ביטול</button></div>
            </form>
          )}
        </Card>
      )}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="בסינון" value={shown.length} />
        <Stat label="פעילות" value={(items ?? []).filter(t => ['open', 'in_progress'].includes(t.status)).length} tone="amber" />
        <Stat label="נפתרו / נסגרו" value={(items ?? []).filter(t => ['resolved', 'closed'].includes(t.status)).length} tone="emerald" />
        <Stat label="זמן טיפול בסינון" value={hhmm(totalMin)} />
      </div>
      <Card>
        <div className="grid gap-3 md:grid-cols-6">
          <Field label="חיפוש"><input className="input" placeholder="לקוח, כותרת, מספר, תיאור…" value={q} onChange={e => setQ(e.target.value)} /></Field>
          <Field label="חודש"><input className="input ltr" type="month" value={f.month} onChange={e => setF({ ...f, month: e.target.value })} /></Field>
          <Field label="לקוח"><select className="input" value={f.customer_id} onChange={e => setF({ ...f, customer_id: e.target.value })}><option value="">כל הלקוחות</option>{customers.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
          <Field label="קטגוריה / סוג"><select className="input" value={f.category} onChange={e => setF({ ...f, category: e.target.value })}><option value="">הכול</option>{categories.map(c => <option key={c || '—'} value={c || '—'}>{c || 'ללא קטגוריה'}</option>)}</select></Field>
          <Field label="מקור (פנימי)"><select className="input" value={f.source} onChange={e => setF({ ...f, source: e.target.value })}><option value="">הכול</option>{Object.entries(ticketSource).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="ריכוז בהדפסה לפי"><select className="input" value={printBy} onChange={e => setPrintBy(e.target.value as typeof printBy)}><option value="category">קטגוריה</option><option value="customer">לקוח</option><option value="month">חודש</option><option value="source">מקור</option><option value="none">ללא קיבוץ</option></select></Field>
        </div>
      </Card>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex gap-1">{[['active', 'פעילות'], ['open', 'פתוחות'], ['in_progress', 'בטיפול'], ['resolved', 'נפתרו'], ['closed', 'סגורות'], ['all', 'הכול']].map(([k, l]) => <button key={k} className={`rounded-lg px-3 py-1.5 text-xs ${status === k ? 'bg-slate-800 text-white' : 'bg-white text-slate-600 ring-1 ring-slate-200'}`} onClick={() => setStatus(k)}>{l}</button>)}</div>
      </div>
      <Card>
        {!items ? <Spinner /> : shown.length === 0 ? <Empty>אין קריאות בסינון הזה.</Empty> : (
          <Table head={['מספר', 'לקוח', 'כותרת', 'מקור', 'מטפל', 'עדיפות', 'סטטוס', 'זמן', 'נפתחה']}>
            {shown.map(t => (
              <tr key={t.id}>
                <td className="px-3 py-2 text-xs ltr"><Link to={`/billing/tickets/${t.id}`} className="text-indigo-700">{t.number_label}</Link></td>
                <td className="px-3 py-2 text-sm"><Link to={`/billing/customers/${t.customer_id}`} className="text-slate-800">{t.customer_name}</Link></td>
                <td className="px-3 py-2"><Link to={`/billing/tickets/${t.id}`} className="font-medium text-indigo-700">{t.title}</Link>{t.group_name && <span className="badge mr-2 bg-slate-100 text-slate-600">{t.group_name}</span>}<div className="truncate text-xs text-slate-500" style={{ maxWidth: 360 }}>{t.description}</div></td>
                <td className="px-3 py-2"><span className={`badge ${ticketSourceTone[sourceOf(t)]}`} title={t.source?.id ? `מספר הקריאה אצל הלקוח: ${t.source.id}${t.source.synced_at ? ` · סונכרן ${fmtDate(t.source.synced_at)}` : ''}` : t.legacy_id ? `מזהה במערכת הישנה: ${t.legacy_id}` : 'נפתחה במרכז הבקרה'}>{ticketSource[sourceOf(t)]}{t.source?.id ? <span className="ltr mr-1 opacity-70">#{t.source.id}</span> : null}</span></td>
                <td className="px-3 py-2 text-sm">{t.employee_name || '—'}</td>
                <td className="px-3 py-2"><span className={`badge ${priorityTone[t.priority]}`}>{ticketPriority[t.priority]}</span></td>
                <td className="px-3 py-2"><span className={`badge ${ticketStatusTone[t.status]}`}>{ticketStatus[t.status]}</span></td>
                <td className="px-3 py-2 text-sm ltr">{hhmm(t.minutes)}</td>
                <td className="px-3 py-2 text-xs">{fmtDate(t.opened_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  )
}
