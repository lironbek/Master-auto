// Project page: everything connected to the project, grouped by tool (GitHub, Vercel, Supabase ...),
// with the last activity and this month's cost per tool, and an unlink button per item.
// Unlinking only removes the item from this project in the control center; nothing is deleted at the provider.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Unlink } from 'lucide-react'
import type { CcProjectDetail } from '../api'
import { Card, Empty } from './ui'
import { BrandTile, hasBrand } from './brand'
import { assetKind, fmtRel, provider as providerName, t, usd } from '../i18n'

const thisMonth = () => new Date().toISOString().slice(0, 7)

export default function ConnectedTools({ d, onUnlink }: { d: CcProjectDetail; onUnlink: (assetId: string) => Promise<void> }) {
  const [confirm, setConfirm] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const groups = new Map<string, typeof d.assets>()
  for (const a of d.assets) groups.set(a.provider, [...(groups.get(a.provider) ?? []), a])
  const lastEvent = (assetId: string) => d.events.find(e => e.asset_id === assetId)
  const costByProvider = new Map<string, number>()
  for (const c of d.costs) {
    const m = String(c.period_start || c.created_at || '').slice(0, 7)
    if (m === thisMonth()) costByProvider.set(c.provider, (costByProvider.get(c.provider) ?? 0) + (Number(c.amount) || 0))
  }
  const otherCosts = [...costByProvider.entries()].filter(([pv]) => !groups.has(pv))

  return (
    <Card title="מה מחובר לפרויקט">
      {d.assets.length === 0 ? <Empty>אין כלים מחוברים. אפשר לשייך נכסים בלשונית "נכסים".</Empty> : (
        <div className="space-y-4">
          {[...groups.entries()].map(([pv, assets]) => (
            <div key={pv} className="rounded-xl bg-white/70 p-3 ring-1 ring-slate-100">
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-semibold text-slate-800">
                  {hasBrand(pv) ? <BrandTile name={pv} size="sm" title={t(providerName, pv)} /> : null}{t(providerName, pv)}
                  <span className="text-xs font-normal text-slate-400">{assets.length} פריטים</span>
                </div>
                <span className="text-xs text-slate-600">החודש: <bdi className="font-semibold">{usd(costByProvider.get(pv) ?? 0)}</bdi></span>
              </div>
              <ul className="divide-y divide-slate-100 text-sm">
                {assets.map(a => {
                  const ev = lastEvent(a.id)
                  return (
                    <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <div className="min-w-0">
                        <Link to={`/assets/${a.id}`} className="font-medium text-indigo-700"><bdi>{a.name}</bdi></Link>
                        <span className="mr-2 text-xs text-slate-400">{t(assetKind, a.kind)}</span>
                        <div className="text-xs text-slate-500">{ev ? `פעילות אחרונה ${fmtRel(ev.occurred_at)} · ${ev.title}` : a.last_seen_at ? `נראה לאחרונה ${fmtRel(a.last_seen_at)}` : 'אין פעילות מדווחת'}</div>
                      </div>
                      {confirm === a.id ? (
                        <span className="flex items-center gap-2 text-xs">
                          <span className="text-slate-600">לנתק רק מהפרויקט הזה? ב-{t(providerName, pv)} לא יימחק כלום.</span>
                          <button className="rounded-lg bg-rose-600 px-2 py-1 font-semibold text-white disabled:opacity-50" disabled={busy === a.id} onClick={async () => { setBusy(a.id); try { await onUnlink(a.id) } finally { setBusy(null); setConfirm(null) } }}>נתק</button>
                          <button className="text-slate-500" onClick={() => setConfirm(null)}>ביטול</button>
                        </span>
                      ) : (
                        <button className="inline-flex items-center gap-1 text-xs text-rose-700 hover:underline" onClick={() => setConfirm(a.id)}><Unlink className="h-3.5 w-3.5" /> נתק מהפרויקט</button>
                      )}
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
          {otherCosts.length > 0 && <div className="text-xs text-slate-500">עלויות נוספות החודש: {otherCosts.map(([pv, v]) => `${t(providerName, pv)} ${usd(v)}`).join(' · ')}</div>}
        </div>
      )}
    </Card>
  )
}
