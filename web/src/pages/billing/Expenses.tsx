import { useEffect, useState, type FormEvent } from 'react'
import { Download, GraduationCap } from 'lucide-react'
import { api, download } from '../../api'
import { Card, Empty, ErrorBox, Field, Spinner, Stat, Table } from '../../components/ui'
import { FirstWorkspace } from '../../components/cc'
import { useWorkspace } from '../../workspace'
import { expenseCategory, ils, today, type BlCustomer, type BlExpense, type BlExpenseRule } from './types'
import { BrandTile } from '../../components/brand'

export default function BlExpenses() {
  const { workspaces, current, qs, loading } = useWorkspace()
  const [items, setItems] = useState<BlExpense[] | null>(null)
  const [edit, setEdit] = useState<BlExpense | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [f, setF] = useState({ q: '', category: '', recurring: '', from: '', to: '', customer_id: '', rebill: '' })
  const [customers, setCustomers] = useState<BlCustomer[]>([])
  const [rules, setRules] = useState<BlExpenseRule[]>([])
  const [learn, setLearn] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const ws = current?.id || workspaces[0]?.id
  const load = () => Promise.all([api.get<BlExpense[]>(`/billing/expenses${qs}`), api.get<BlCustomer[]>(`/billing/customers${qs}`), ws ? api.get<BlExpenseRule[]>(`/billing/expense-rules?workspace_id=${ws}`) : Promise.resolve([] as BlExpenseRule[])])
    .then(([e, c, r]) => { setItems(e); setCustomers(c); setRules(r) }).catch(setError)
  useEffect(() => { if (!loading && workspaces.length) load() }, [qs, loading, workspaces.length])
  if (loading) return <Spinner />
  if (workspaces.length === 0) return <FirstWorkspace />
  async function save(e: FormEvent) {
    e.preventDefault(); const fd = new FormData(e.target as HTMLFormElement)
    const body = { name: fd.get('name'), amount: Number(fd.get('amount') || 0), currency: fd.get('currency'), category: fd.get('category'), expense_date: fd.get('expense_date'), description: fd.get('description'), recurring: fd.get('recurring') === 'on', rate: fd.get('rate') ? Number(fd.get('rate')) : undefined,
      customer_id: String(fd.get('customer_id') ?? ''), rebill: fd.get('rebill') === 'on', explanation: String(fd.get('explanation') ?? '') }
    try {
      if (edit) await api.patch(`/billing/expenses/${edit.id}`, body); else await api.post('/billing/expenses', { workspace_id: fd.get('workspace_id') || ws, ...body, customer_id: body.customer_id || null })
      let msg = edit ? 'ההוצאה עודכנה.' : 'ההוצאה נוספה.'
      if (learn && (fd.get('rule_match') || edit?.vendor)) {
        const r = await api.post<{ applied: number }>('/billing/expense-rules', { workspace_id: edit?.workspace_id || ws, vendor: edit?.vendor ?? '', match: fd.get('rule_match') || '', customer_id: body.customer_id || null, category: fd.get('rule_category') ? body.category : null, rebill: body.rebill, explanation: body.explanation, apply_existing: true })
        msg += ` המערכת למדה את הכלל והחילה אותו על ${r.applied} הוצאות דומות.`
      }
      setEdit(null); setLearn(false); (e.target as HTMLFormElement).reset(); setNote(msg); load()
    } catch (err) { setError(err) }
  }
  async function removeRule(r: BlExpenseRule) { if (!confirm('למחוק את הכלל? ההוצאות שכבר סווגו נשארות.')) return; try { await api.del(`/billing/expense-rules/${r.id}`); load() } catch (err) { setError(err) } }
  const suggestMatch = (name: string) => { const cut = name.split(/ [–-] |·|\(/)[0].trim(); return cut.split(' ').slice(0, 3).join(' ') }
  async function remove(id: string) { if (!confirm('למחוק את ההוצאה?')) return; try { await api.del(`/billing/expenses/${id}`); load() } catch (err) { setError(err) } }
  const shown = (items ?? []).filter(x => (!f.q || `${x.name} ${x.description}`.toLowerCase().includes(f.q.toLowerCase())) && (!f.category || x.category === f.category)
    && (!f.recurring || String(x.recurring) === f.recurring) && (!f.from || x.expense_date >= f.from) && (!f.to || x.expense_date <= f.to)
    && (!f.customer_id || x.customer_id === f.customer_id) && (!f.rebill || String(!!x.rebill) === f.rebill))
    .sort((a, b) => String(b.expense_date).localeCompare(String(a.expense_date)))
  const total = shown.reduce((a, x) => a + Number(x.amount_ils), 0)
  const month = today().slice(0, 7)
  const monthTotal = (items ?? []).filter(x => String(x.expense_date).startsWith(month)).reduce((a, x) => a + Number(x.amount_ils), 0)
  const recurring = (items ?? []).filter(x => x.recurring).reduce((a, x) => a + Number(x.amount_ils), 0)
  const rebilled = shown.filter(x => x.rebill).reduce((a, x) => a + Number(x.amount_ils), 0)
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="text-xl font-bold">הוצאות</h1><p className="text-sm text-slate-500">הוצאות העסק בכל מטבע, מומרות לש"ח לפי שער היום (או שער ידני). חשבוניות של Supabase, Vercel, Claude, GitHub ושאר הספקים נמשכות אוטומטית מהחשבונות ומהמייל (ראו docs/INVOICES.md) ומסומנות בלוגו הספק.</p></div>
        <button className="btn-secondary" onClick={() => ws && download(`/billing/exports/expenses.xlsx?workspace_id=${ws}`, 'expenses.xlsx')}><Download className="h-4 w-4" /> אקסל</button>
      </div>
      <ErrorBox error={error} />
      {note && <div className="rounded-xl bg-emerald-50 px-4 py-2 text-sm text-emerald-800">{note}</div>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="סה״כ בסינון" value={ils(total)} hint={`${shown.length} הוצאות`} />
        <Stat label="החודש" value={ils(monthTotal)} tone="rose" />
        <Stat label="הוצאות חוזרות (חודשי)" value={ils(recurring)} />
        <Stat label="מחויב ללקוחות מחדש (בסינון)" value={ils(rebilled)} tone="emerald" hint={`עלות נטו ${ils(total - rebilled)}`} />
        <Stat label="קטגוריה גדולה" value={(() => { const m: Record<string, number> = {}; shown.forEach(x => { m[x.category] = (m[x.category] ?? 0) + Number(x.amount_ils) }); const top = Object.entries(m).sort((a, b) => b[1] - a[1])[0]; return top ? expenseCategory[top[0]] ?? top[0] : '—' })()} />
      </div>
      <Card>
        <div className="grid gap-3 md:grid-cols-7">
          <Field label="חיפוש"><input className="input" value={f.q} onChange={e => setF({ ...f, q: e.target.value })} /></Field>
          <Field label="קטגוריה"><select className="input" value={f.category} onChange={e => setF({ ...f, category: e.target.value })}><option value="">הכול</option>{Object.entries(expenseCategory).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="חוזרת"><select className="input" value={f.recurring} onChange={e => setF({ ...f, recurring: e.target.value })}><option value="">הכול</option><option value="true">כן</option><option value="false">לא</option></select></Field>
          <Field label="מתאריך"><input className="input ltr" type="date" value={f.from} onChange={e => setF({ ...f, from: e.target.value })} /></Field>
          <Field label="עד תאריך"><input className="input ltr" type="date" value={f.to} onChange={e => setF({ ...f, to: e.target.value })} /></Field>
          <Field label="לקוח"><select className="input" value={f.customer_id} onChange={e => setF({ ...f, customer_id: e.target.value })}><option value="">הכול</option>{customers.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
          <Field label="מחויב ללקוח"><select className="input" value={f.rebill} onChange={e => setF({ ...f, rebill: e.target.value })}><option value="">הכול</option><option value="true">כן</option><option value="false">לא</option></select></Field>
        </div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="הוצאות" className="lg:col-span-2">
          {!items ? <Spinner /> : shown.length === 0 ? <Empty>אין הוצאות.</Empty> : (
            <Table head={['תאריך', 'הוצאה', 'קטגוריה', 'סכום', 'בש"ח', 'חוזרת', '']}>
              {shown.map(x => (
                <tr key={x.id}>
                  <td className="px-3 py-2 text-xs ltr">{String(x.expense_date).slice(0, 10)}</td>
                  <td className="px-3 py-2 font-medium"><span className="flex items-center gap-2">{x.vendor && <BrandTile name={x.vendor === 'anthropic' ? 'claude' : x.vendor} size="sm" />}{x.name}</span><div className="text-xs text-slate-500">{x.description}{x.invoice_number ? ` · ${x.invoice_number}` : ''}{x.project_hint ? ` · ${x.project_hint}` : ''}{x.invoice_url && <a href={x.invoice_url} target="_blank" rel="noopener noreferrer" className="mr-1 text-indigo-600">חשבונית ↗</a>}</div>{(x.explanation || x.customer_name || x.rebill) && <div className="mt-1 flex flex-wrap items-center gap-1 text-xs">{x.customer_name && <span className="badge bg-sky-100 text-sky-800">{x.customer_name}</span>}{x.rebill && <span className="badge bg-emerald-100 text-emerald-800">מחויב ללקוח</span>}{x.explanation && <span className="text-slate-700">{x.explanation}</span>}{x.rule_id && <span className="text-slate-400" title="סווג אוטומטית לפי כלל שלמדת">· לפי כלל</span>}</div>}</td>
                  <td className="px-3 py-2 text-xs">{expenseCategory[x.category] ?? x.category}</td>
                  <td className="px-3 py-2 text-sm"><bdi>{Number(x.amount).toLocaleString('he-IL')} {x.currency}</bdi>{x.currency !== 'ILS' && <div className="text-[10px] text-slate-400">שער {Number(x.rate_used)}{x.rate_source === 'manual' ? ' (ידני)' : ''}</div>}</td>
                  <td className="px-3 py-2 font-semibold"><bdi>{ils(x.amount_ils)}</bdi></td>
                  <td className="px-3 py-2 text-xs">{x.recurring ? 'כן' : 'לא'}</td>
                  <td className="px-3 py-2 text-xs"><div className="flex gap-2"><button className="text-indigo-700" onClick={() => setEdit(x)}>עריכה</button><button className="text-rose-700" onClick={() => remove(x.id)}>מחק</button></div></td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        <Card title={edit ? 'עריכת הוצאה' : 'הוצאה חדשה'} actions={edit && <button className="text-xs text-slate-500" onClick={() => setEdit(null)}>ביטול</button>}>
          <form key={edit?.id ?? 'new'} onSubmit={save} className="space-y-3">
            {!current && !edit && <Field label="מרחב"><select className="input" name="workspace_id" defaultValue={ws}>{workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>}
            <Field label="שם"><input className="input" name="name" defaultValue={edit?.name ?? ''} required /></Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="סכום"><input className="input ltr" name="amount" type="number" min={0} step="0.01" defaultValue={edit ? Number(edit.amount) : ''} required /></Field>
              <Field label="מטבע"><select className="input" name="currency" defaultValue={edit?.currency ?? 'ILS'}><option>ILS</option><option>USD</option><option>EUR</option></select></Field>
            </div>
            <Field label="קטגוריה"><select className="input" name="category" defaultValue={edit?.category ?? 'software'}>{Object.entries(expenseCategory).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="תאריך"><input className="input ltr" name="expense_date" type="date" defaultValue={edit ? String(edit.expense_date).slice(0, 10) : today()} /></Field>
            <Field label="שער ידני (אופציונלי)" hint="ריק = שער היום לפי טבלת השערים"><input className="input ltr" name="rate" type="number" min={0} step="0.0001" /></Field>
            <Field label="תיאור"><input className="input" name="description" defaultValue={edit?.description ?? ''} /></Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="recurring" defaultChecked={edit?.recurring ?? false} /> הוצאה חוזרת</label>
            <div className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-3 space-y-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-indigo-900"><GraduationCap className="h-4 w-4" /> מה זה? (ללמד את המערכת)</div>
              <Field label="הסבר במילים שלך" hint="למשל: תיבות מייל לנווה מיכאל, מחויב ללקוח מדי חודש"><textarea className="input" name="explanation" rows={2} defaultValue={edit?.explanation ?? ''} /></Field>
              <div className="grid grid-cols-2 gap-2">
                <Field label="עבור לקוח"><select className="input" name="customer_id" defaultValue={edit?.customer_id ?? ''}><option value="">ללא</option>{customers.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
                <label className="flex items-end gap-2 pb-2 text-sm"><input type="checkbox" name="rebill" defaultChecked={edit?.rebill ?? false} /> מחויב ללקוח מחדש</label>
              </div>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={learn} onChange={e => setLearn(e.target.checked)} /> להחיל על כל ההוצאות הדומות, קיימות ועתידיות</label>
              {learn && <>
                <Field label="תבנית התאמה (טקסט בשם ההוצאה)" hint={edit?.vendor ? `יחד עם הספק ${edit.vendor}` : 'הכלל יתאים לכל הוצאה שהשם שלה מכיל את הטקסט'}><input className="input" name="rule_match" defaultValue={edit ? suggestMatch(edit.name) : ''} required /></Field>
                <label className="flex items-center gap-2 text-xs text-slate-600"><input type="checkbox" name="rule_category" /> גם לקבוע את הקטגוריה שנבחרה למעלה</label>
              </>}
            </div>
            <button className="btn-primary w-full justify-center">{edit ? 'שמירה' : 'הוספה'}</button>
          </form>
        </Card>
      </div>
      {rules.length > 0 && (
        <Card title="מה המערכת למדה (כללי סיווג)">
          <Table head={['ספק', 'תבנית', 'לקוח', 'מחויב ללקוח', 'קטגוריה', 'הסבר', '']}>
            {rules.map(r => (
              <tr key={r.id}>
                <td className="px-3 py-2 text-xs ltr">{r.vendor || 'כל ספק'}</td>
                <td className="px-3 py-2 text-sm">{r.match || 'כל שם'}</td>
                <td className="px-3 py-2 text-sm">{r.customer_name || '—'}</td>
                <td className="px-3 py-2 text-xs">{r.rebill ? 'כן' : 'לא'}</td>
                <td className="px-3 py-2 text-xs">{r.category ? expenseCategory[r.category] ?? r.category : '—'}</td>
                <td className="px-3 py-2 text-sm">{r.explanation}</td>
                <td className="px-3 py-2 text-xs"><button className="text-rose-700" onClick={() => removeRule(r)}>מחק</button></td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </div>
  )
}
