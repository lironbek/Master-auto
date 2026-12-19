// "עלויות AI": every AI-service invoice that reached the expenses (from the mailbox import or by hand),
// totalled for this month, the last 12 months and per vendor. The same payment often arrives twice
// (a provider invoice and a Stripe receipt), so rows with the same vendor, day and amount count once.
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, Sparkles } from 'lucide-react'
import { api } from '../api'
import { useWorkspace } from '../workspace'
import { BrandTile, hasBrand } from './brand'
import { ils, periodLabel, type BlExpense } from '../pages/billing/types'

const AI_VENDORS: Record<string, string> = {
  anthropic: 'Claude', openai: 'OpenAI', xai: 'Grok (xAI)', hedra: 'Hedra', elevenlabs: 'ElevenLabs', cursor: 'Cursor',
  lovable: 'Lovable', gemini: 'Gemini', perplexity: 'Perplexity', midjourney: 'Midjourney', replit: 'Replit', runway: 'Runway',
}
const brand: Record<string, string> = { anthropic: 'claude', openai: 'openai', gemini: 'gemini' }

function isAi(e: BlExpense): boolean {
  const v = (e.vendor || '').toLowerCase()
  return v in AI_VENDORS || v.endsWith('x.ai') || v.includes('anthropic') || v.includes('openai')
}
const vendorKey = (e: BlExpense) => { const v = (e.vendor || '').toLowerCase(); return v.endsWith('x.ai') ? 'xai' : v.includes('anthropic') ? 'anthropic' : v.includes('openai') ? 'openai' : v }

function dedupeAi(rows: BlExpense[]): BlExpense[] {
  const seen = new Set<string>()
  return rows.filter(isAi).filter(e => {
    const k = `${vendorKey(e)}|${String(e.expense_date).slice(0, 10)}|${Number(e.amount).toFixed(2)}|${e.currency}`
    if (seen.has(k)) return false
    seen.add(k); return true
  })
}

export default function AiCosts() {
  const { qs, workspaces, loading } = useWorkspace()
  const [rows, setRows] = useState<BlExpense[] | null>(null)
  useEffect(() => {
    if (loading || !workspaces.length) return
    let alive = true
    api.get<BlExpense[]>(`/billing/expenses${qs}`).then(r => alive && setRows(r)).catch(() => alive && setRows([]))
    return () => { alive = false }
  }, [qs, loading, workspaces.length])
  const s = useMemo(() => {
    const ai = dedupeAi(rows ?? [])
    const month = new Date().toISOString().slice(0, 7)
    const yearAgo = new Date(); yearAgo.setMonth(yearAgo.getMonth() - 11)
    const from = yearAgo.toISOString().slice(0, 7)
    const byVendor = new Map<string, number>()
    let monthTotal = 0, yearTotal = 0, all = 0
    for (const e of ai) {
      const m = String(e.expense_date).slice(0, 7), v = Number(e.amount_ils) || 0
      all += v
      if (m >= from) { yearTotal += v; byVendor.set(vendorKey(e), (byVendor.get(vendorKey(e)) ?? 0) + v) }
      if (m === month) monthTotal += v
    }
    const last = ai.map(e => String(e.expense_date)).sort().pop()
    return { count: ai.length, monthTotal, yearTotal, all, month, last, vendors: [...byVendor.entries()].sort((a, b) => b[1] - a[1]) }
  }, [rows])
  if (!rows) return null
  return (
    <section className="card p-4" aria-label="עלויות AI">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-700"><Sparkles className="h-4 w-4 text-violet-500" /> עלויות AI</h2>
        <Link to="/billing/expenses" className="text-xs font-semibold text-indigo-600">לכל החשבוניות <ArrowLeft className="inline h-3 w-3" /></Link>
      </div>
      {s.count === 0 ? <p className="text-sm text-slate-500">עוד לא נכנסו חשבוניות של שירותי AI להוצאות.</p> : <>
        <div className="grid gap-4 sm:grid-cols-3">
          <div><div className="text-xs text-slate-500">{periodLabel(s.month)}</div><div className="text-xl font-bold">{ils(s.monthTotal)}</div></div>
          <div><div className="text-xs text-slate-500">12 חודשים אחרונים</div><div className="text-xl font-bold">{ils(s.yearTotal)}</div></div>
          <div><div className="text-xs text-slate-500">סה"כ מאז ההתחלה</div><div className="text-xl font-bold">{ils(s.all)}</div></div>
        </div>
        <ul className="mt-3 flex flex-wrap gap-2">
          {s.vendors.map(([v, amt]) => <li key={v} className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2 py-1 text-xs ring-1 ring-slate-200">{hasBrand(brand[v] ?? v) && <BrandTile name={brand[v] ?? v} size="sm" />}{AI_VENDORS[v] ?? v} <bdi className="font-semibold">{ils(amt)}</bdi></li>)}
        </ul>
        <p className="mt-2 text-[11px] text-slate-400">{s.count} חשבוניות · אחרונה מ-{s.last} · בשקלים לפי שער יום החשבונית. תשלום שהגיע פעמיים (חשבונית וקבלה) נספר פעם אחת.</p>
      </>}
    </section>
  )
}
