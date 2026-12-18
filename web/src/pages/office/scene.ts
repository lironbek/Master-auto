// Side-view "building" drawing for the office section.
// Ported from the standalone Liron office app (components/Office.jsx). The SVG is
// built as a string so the original artwork carries over unchanged; every value
// that comes from data goes through esc().
/* eslint-disable */
import type { OfficeAgent, OfficeFloor } from './types'

export const STATUS_HE: Record<string, string> = { idle: 'ממתין', running: 'עובד', done: 'סיים', error: 'שגיאה' };
export const COLORS = ['#2fb573','#2f80ed','#f2a33a','#9b5de5','#ff6b6b','#00b4d8','#ef476f','#6a7fdb'];
export const KIND: Record<string, { wall: string; dark: string; label: string }> = { personal: { wall: '#9ccbd6', dark: '#7fb7c5', label: 'אישי' }, freelance: { wall: '#c7b7e6', dark: '#ad9bd6', label: 'עצמאי' }, comax: { wall: '#b5dcc0', dark: '#95c7a4', label: 'COMAX' }, management: { wall: '#f1d2b2', dark: '#e2b88a', label: 'הנהלה' }, floor: { wall: '#d9d9d9', dark: '#bdbdbd', label: '' } };
export const esc = (s: unknown) => String(s ?? '').replace(/[&<>"]/g, c => (({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;' } as Record<string, string>)[c]));
export const fmt = (ts: unknown) => { if (!ts) return '—'; const d = new Date(Number(ts)); return isNaN(d.getTime()) ? '—' : d.toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }); };
export function cronHe(c: string | null | undefined): string { if (!c) return 'ידני'; const m = c.replace(/^CRON_TZ=\S+\s+/, '').split(/\s+/); if (m.length < 5) return c;
  const [mi, h, dom, , dow] = m; const t = `${h.padStart(2,'0')}:${mi.padStart(2,'0')}`;
  if (dom !== '*') return `ב-${dom} לחודש, ${t}`; if (dow === '*') return `כל יום ${t}`; if (dow === '0-4') return `א׳–ה׳ ${t}`; if (dow === '1-5') return `ב׳–ו׳ ${t}`; return `ימים ${dow}, ${t}`; }
export function liveStatus(a: OfficeAgent): string { let s = a.status || 'idle'; const at = Number(a.updated_at || 0);
  if (s === 'done' && Date.now() - at > 3 * 3600e3) s = 'idle'; if (s === 'running' && Date.now() - at > 2 * 3600e3) s = 'idle'; return s; }

/* ---------- side-view building ---------- */
const FH = 170, BX = 70, BW = 800, SHAFT = 70, TOP = 70;
function figure(a: OfficeAgent, st: string, cx: number, cy: number, i: number, sel: boolean) {
  const initials = (a.name || '?').trim().split(/\s+/).slice(0,2).map(w => w[0]).join(''); const col = a.color || COLORS[i % COLORS.length];
  const accs = [
    `<g><rect x="-11" y="-49" width="9" height="7" rx="2" fill="none" stroke="#2b3a44" stroke-width="1.6"/><rect x="2" y="-49" width="9" height="7" rx="2" fill="none" stroke="#2b3a44" stroke-width="1.6"/><path d="M-2,-46 h4" stroke="#2b3a44" stroke-width="1.6"/></g>`,
    `<g><path d="M-16,-50 a16,16 0 0 1 32,0" stroke="#2b3a44" stroke-width="3" fill="none"/><rect x="-19" y="-50" width="6" height="9" rx="2" fill="#2b3a44"/><rect x="13" y="-50" width="6" height="9" rx="2" fill="#2b3a44"/></g>`,
    `<g><path d="M-17,-52 h34 l-4,-6 h-26z" fill="#2b3a44"/><rect x="-14" y="-66" width="28" height="12" rx="4" fill="#2b3a44"/></g>`,
    `<g><path d="M0,-30 l-4,8 l4,10 l4,-10z" fill="#ffd166"/></g>`];
  const acc = a.is_manager ? `<g><path d="M0,-30 l-4,8 l4,12 l4,-12z" fill="#2b3a44"/></g>` : accs[i % 4];
  const bubble = st === 'running' ? `<g transform="translate(26,-74)"><rect x="-4" y="-14" width="38" height="20" rx="10" fill="var(--surface)" stroke="var(--line)"/><circle cx="7" cy="-4" r="2.4" fill="var(--run)"><animate attributeName="opacity" values="1;.3;1" dur="1s" repeatCount="indefinite"/></circle><circle cx="15" cy="-4" r="2.4" fill="var(--run)"><animate attributeName="opacity" values="1;.3;1" dur="1s" begin=".2s" repeatCount="indefinite"/></circle><circle cx="23" cy="-4" r="2.4" fill="var(--run)"><animate attributeName="opacity" values="1;.3;1" dur="1s" begin=".4s" repeatCount="indefinite"/></circle></g>`
    : st === 'done' ? `<g transform="translate(26,-74)"><rect x="-4" y="-14" width="26" height="20" rx="10" fill="var(--ok)"/><path d="M3,-5 l4,4 l8,-8" stroke="#fff" stroke-width="2.4" fill="none" stroke-linecap="round"/></g>`
    : st === 'error' ? `<g transform="translate(26,-74)"><rect x="-4" y="-14" width="22" height="20" rx="10" fill="var(--err)"/><text x="7" y="0" text-anchor="middle" fill="#fff" font-size="13" font-weight="700">!</text></g>` : '';
  const labelW = a.name.length * 7.6 + 22; const scale = a.is_manager ? 1.1 : 1;
  return `<g class="agent${sel?' sel':''}${a.is_manager?' manager':''}" data-id="${esc(a.id)}" data-s="${st}" transform="translate(${cx},${cy}) scale(${scale})" tabindex="0" role="button" aria-label="${esc(a.name)} – ${STATUS_HE[st]}">
    <ellipse cx="0" cy="3" rx="22" ry="7" fill="rgba(0,0,0,.18)"/>
    <g class="ring" style="transform-origin:0 3px"><ellipse cx="0" cy="3" rx="30" ry="11" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-dasharray="8 6"/></g>
    <g class="figure">
      <rect x="-8" y="-6" width="7" height="8" rx="3" fill="#2b3a44"/><rect x="1" y="-6" width="7" height="8" rx="3" fill="#2b3a44"/>
      <path d="M-16,-6 v-22 a16,14 0 0 1 32,0 v22 z" fill="${col}"/>
      <path d="M-6,-30 l6,8 l6,-8" fill="#fff" opacity=".9"/>
      <g class="arms"><rect x="-23" y="-26" width="9" height="18" rx="4.5" fill="${col}"/><rect x="14" y="-26" width="9" height="18" rx="4.5" fill="${col}"/><circle cx="-18.5" cy="-8" r="4.5" fill="#f3d2b3"/><circle cx="18.5" cy="-8" r="4.5" fill="#f3d2b3"/></g>
      <circle cx="0" cy="-48" r="19" fill="#f3d2b3"/>
      <path d="M-19,-50 a19,19 0 0 1 38,0 v-3 a19,12 0 0 0 -38,0z" fill="#3b2a20"/>
      <circle cx="-7" cy="-46" r="2.3" fill="#1f2a2e"/><circle cx="7" cy="-46" r="2.3" fill="#1f2a2e"/>
      <circle cx="-11" cy="-40" r="3" fill="#f5a3a3" opacity=".6"/><circle cx="11" cy="-40" r="3" fill="#f5a3a3" opacity=".6"/>
      <path d="${st==='error'?'M-5,-37 q5,-3 10,0':'M-5,-39 q5,4 10,0'}" stroke="#1f2a2e" stroke-width="1.6" fill="none" stroke-linecap="round"/>
      ${acc}
      ${a.is_manager ? '' : `<rect x="-9" y="-20" width="18" height="10" rx="3" fill="#fff" opacity=".95"/><text x="0" y="-12.5" text-anchor="middle" font-family="Fredoka,Heebo,sans-serif" font-weight="600" font-size="8" fill="${col}">${esc(initials)}</text>`}
    </g>
    ${bubble}
    <rect x="${-labelW/2}" y="14" width="${labelW}" height="22" rx="11" fill="${a.is_manager?'var(--accent)':'var(--surface)'}" stroke="${a.is_manager?'var(--accent)':'var(--line)'}"/>
    <text x="0" y="29" text-anchor="middle" font-size="12.5" font-family="Heebo,sans-serif" fill="${a.is_manager?'var(--accent-ink)':'var(--fg)'}" font-weight="${a.is_manager?700:500}">${esc(a.name)}</text>
  </g>`;
}
function deskSide(x: number, y: number, st: string, i: number, big: boolean) {
  const w = big ? 150 : 92; const on = st === 'running'; const col = st === 'error' ? 'var(--err)' : on ? 'var(--run)' : '#56748a';
  let s = `<g transform="translate(${x},${y})">`;
  s += `<rect x="${-w/2+8}" y="-2" width="8" height="30" fill="var(--wood-dark)"/><rect x="${w/2-16}" y="-2" width="8" height="30" fill="var(--wood-dark)"/>`;
  s += `<rect x="${-w/2}" y="-8" width="${w}" height="9" rx="3" fill="${big?'#b98257':'var(--wood-top)'}"/><rect x="${-w/2}" y="-1" width="${w}" height="4" fill="${big?'#8a5a35':'var(--wood)'}"/>`;
  // monitor
  s += `<g transform="translate(${big?-30:-14},-8)"><rect x="-3" y="-6" width="6" height="6" fill="var(--metal)"/><rect x="-11" y="-3" width="22" height="3" rx="1.5" fill="var(--metal)"/><rect x="-17" y="-26" width="34" height="21" rx="3" fill="var(--metal)"/><rect class="${on?'screen-on':''}" x="-15" y="-24" width="30" height="17" rx="2" fill="${col}"/>${on?'<rect x="-12" y="-21" width="16" height="2" fill="#fff" opacity=".7"/><rect x="-12" y="-17" width="20" height="2" fill="#fff" opacity=".5"/><rect x="-12" y="-13" width="10" height="2" fill="#fff" opacity=".6"/>':''}</g>`;
  // mug / plant / nameplate
  if (big) s += `<g transform="translate(34,-8)"><rect x="-22" y="-10" width="44" height="10" rx="2" fill="#2b3a44"/><text x="0" y="-2.5" text-anchor="middle" font-size="7" font-family="Heebo,sans-serif" fill="#f3d2b3" font-weight="700">מנהל ראשי</text></g><g transform="translate(62,-8)"><rect x="-5" y="-8" width="10" height="8" rx="2" fill="#c7745a"/><circle cx="-4" cy="-12" r="5" fill="#4caf6e"/><circle cx="4" cy="-13" r="5" fill="#3d9a5c"/><circle cx="0" cy="-17" r="4" fill="#5bbf7a"/></g>`;
  else if (i % 2 === 0) s += `<g transform="translate(30,-8)"><rect x="-4" y="-9" width="8" height="9" rx="2" fill="${COLORS[(i+3)%COLORS.length]}"/><path d="M4,-6 q5,0 0,5" stroke="${COLORS[(i+3)%COLORS.length]}" stroke-width="2" fill="none"/><path class="steam" d="M-1,-11 q2,-3 0,-6" stroke="#999" stroke-width="1.2" fill="none" opacity=".5"/></g>`;
  else s += `<g transform="translate(30,-8)"><rect x="-4" y="-7" width="8" height="7" rx="2" fill="#c7745a"/><circle cx="-3" cy="-10" r="4" fill="#4caf6e"/><circle cx="3" cy="-11" r="4" fill="#3d9a5c"/><circle cx="0" cy="-14" r="3.5" fill="#5bbf7a"/></g>`;
  return s + '</g>';
}
export function buildingSVG(floors: OfficeFloor[], agentsAll: OfficeAgent[], selected: string | null, currentFloor: string | undefined) {
  const ordered = [...floors].sort((a, b) => b.ord - a.ord); // top first
  const H = TOP + ordered.length * FH + 70; const groundY = TOP + ordered.length * FH;
  let out = `<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--sky-a)"/><stop offset="1" stop-color="var(--sky-b)"/></linearGradient><linearGradient id="win" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--window)"/><stop offset="1" stop-color="var(--window)" stop-opacity=".6"/></linearGradient></defs>`;
  out += `<rect x="0" y="0" width="1000" height="${H}" fill="url(#sky)"/>`;
  // sun/moon + clouds
  out += `<circle cx="930" cy="48" r="22" fill="var(--sun)" opacity=".9"/><g fill="var(--cloud)" opacity=".9"><ellipse cx="160" cy="40" rx="40" ry="14"/><ellipse cx="190" cy="32" rx="28" ry="16"/><ellipse cx="820" cy="110" rx="36" ry="12"/></g>`;
  // ground
  out += `<rect x="0" y="${groundY}" width="1000" height="${H-groundY}" fill="var(--grass)"/><rect x="0" y="${groundY}" width="1000" height="6" fill="var(--grass-dark)"/>`;
  // trees
  for (const tx of [30, 975]) out += `<g transform="translate(${tx},${groundY})"><rect x="-4" y="-26" width="8" height="26" fill="#8a5a35"/><circle cx="-10" cy="-34" r="14" fill="#4caf6e"/><circle cx="10" cy="-38" r="15" fill="#3d9a5c"/><circle cx="0" cy="-50" r="14" fill="#5bbf7a"/></g>`;
  // building body + shaft
  out += `<rect x="${BX-10}" y="${TOP-12}" width="${BW+SHAFT+20}" height="${ordered.length*FH+12}" rx="6" fill="var(--facade)"/>`;
  // roof sign
  out += `<rect x="${BX+BW/2-150}" y="${TOP-54}" width="300" height="44" rx="10" fill="var(--accent)"/><text x="${BX+BW/2}" y="${TOP-25}" text-anchor="middle" font-family="Fredoka,Heebo,sans-serif" font-size="22" font-weight="700" fill="var(--accent-ink)">המשרד של לירון</text>`;
  out += `<rect x="${BX+BW/2+150}" y="${TOP-30}" width="4" height="18" fill="var(--metal)"/><rect x="${BX+BW/2-154}" y="${TOP-30}" width="4" height="18" fill="var(--metal)"/>`;
  // antenna
  out += `<rect x="${BX+BW+SHAFT-20}" y="${TOP-44}" width="3" height="32" fill="var(--metal)"/><circle cx="${BX+BW+SHAFT-18.5}" cy="${TOP-46}" r="4" fill="var(--err)"><animate attributeName="opacity" values="1;.2;1" dur="2s" repeatCount="indefinite"/></circle>`;
  const figs: string[] = [];
  ordered.forEach((f, idx) => {
    const y0 = TOP + idx * FH, y1 = y0 + FH; const k = KIND[f.kind] || KIND.floor; const isM = f.kind === 'management';
    const agents = agentsAll.filter(a => a.office_id === f.id && !a.is_manager).sort((a, b) => a.ord - b.ord);
    const manager = isM ? agentsAll.find(a => a.is_manager) : null;
    const active = f.id === currentFloor;
    // room
    out += `<g class="floor" data-id="${esc(f.id)}"><rect x="${BX}" y="${y0}" width="${BW}" height="${FH}" fill="${k.wall}"/>`;
    out += `<rect x="${BX}" y="${y1-22}" width="${BW}" height="22" fill="var(--floor-a)"/><rect x="${BX}" y="${y1-24}" width="${BW}" height="3" fill="var(--floor-edge)"/><rect x="${BX}" y="${y1-2}" width="${BW}" height="2" fill="var(--floor-edge)"/>`;
    // windows
    for (let w = 0; w < 4; w++) { const wx = BX + 60 + w * 190; out += `<rect x="${wx}" y="${y0+22}" width="70" height="50" rx="4" fill="var(--window-frame)"/><rect x="${wx+4}" y="${y0+26}" width="62" height="42" rx="2" fill="url(#win)"/><line x1="${wx+35}" y1="${y0+26}" x2="${wx+35}" y2="${y0+68}" stroke="var(--window-frame)" stroke-width="3"/>`; }
    // floor label plate (right side)
    out += `<rect x="${BX+BW-150}" y="${y0+14}" width="140" height="34" rx="8" fill="${active?'var(--fg)':'var(--surface)'}" stroke="var(--line)" class="floorTab" data-id="${esc(f.id)}" style="cursor:pointer"/>`;
    out += `<text x="${BX+BW-80}" y="${y0+37}" text-anchor="middle" font-family="Fredoka,Heebo,sans-serif" font-size="15" font-weight="600" fill="${active?'var(--bg)':'var(--fg)'}" pointer-events="none">${esc(f.name)}${isM?'':' · קומה '+(f.ord+1)}</text>`;
    if (isM) {
      // wall screen with team status
      const running = agentsAll.filter(a => !a.is_manager && liveStatus(a) === 'running').length; const total = agentsAll.filter(a => !a.is_manager).length;
      out += `<rect x="${BX+40}" y="${y0+20}" width="220" height="70" rx="6" fill="#1f2a33"/><text x="${BX+150}" y="${y0+48}" text-anchor="middle" font-family="Heebo,sans-serif" font-size="13" fill="#9fd3ff">לוח בקרה</text><text x="${BX+150}" y="${y0+76}" text-anchor="middle" font-family="Fredoka,Heebo,sans-serif" font-size="16" font-weight="600" fill="#fff">${running} עובדים · ${total} סוכנים</text>`;
      out += deskSide(BX + BW/2, y1 - 24, 'idle', 0, true);
      if (manager) figs.push(figure(manager, 'idle', BX + BW/2 - 2, y1 - 28, 0, manager.id === selected));
      // sofa + plant
      out += `<g transform="translate(${BX+BW-260},${y1-24})"><rect x="0" y="-26" width="90" height="26" rx="8" fill="#5b6ea6"/><rect x="0" y="-40" width="90" height="18" rx="8" fill="#6f82bb"/><rect x="-6" y="-30" width="10" height="30" rx="4" fill="#5b6ea6"/><rect x="86" y="-30" width="10" height="30" rx="4" fill="#5b6ea6"/></g>`;
    } else {
      const n = agents.length; const slots = Math.max(n, 1); const span = BW - 240; const step = Math.min(220, span / slots);
      const startX = BX + 100 + (span - step * (slots - 1)) / 2;
      agents.forEach((a, i) => { const st = liveStatus(a); const x = startX + i * step; out += deskSide(x, y1 - 24, st, i, false); figs.push(figure(a, st, x - 6, y1 - 28, i, a.id === selected)); });
      if (!n) out += `<text x="${BX+BW/2}" y="${y0+FH/2+10}" text-anchor="middle" font-family="Heebo,sans-serif" font-size="14" fill="#2b3a44" opacity=".6">הקומה ריקה – העבר לכאן סוכן</text>`;
      // plant in corner
      out += `<g transform="translate(${BX+30},${y1-24})"><path d="M-10,0 h20 l-3,-18 h-14z" fill="#c7745a"/><circle cx="-9" cy="-26" r="9" fill="#4caf6e"/><circle cx="9" cy="-28" r="10" fill="#3d9a5c"/><circle cx="0" cy="-38" r="9" fill="#5bbf7a"/></g>`;
    }
    // ceiling line
    out += `<rect x="${BX}" y="${y0}" width="${BW}" height="4" fill="${k.dark}"/></g>`;
    // elevator shaft segment
    out += `<rect x="${BX+BW}" y="${y0}" width="${SHAFT}" height="${FH}" fill="var(--shaft)"/><rect x="${BX+BW+10}" y="${y0+30}" width="${SHAFT-20}" height="${FH-50}" rx="4" fill="var(--shaft-door)" stroke="var(--metal)" stroke-width="2"/><line x1="${BX+BW+SHAFT/2}" y1="${y0+30}" x2="${BX+BW+SHAFT/2}" y2="${y1-20}" stroke="var(--metal)" stroke-width="2"/>`;
    if (active) out += `<rect x="${BX+BW+10}" y="${y0+30}" width="${SHAFT-20}" height="${FH-50}" rx="4" fill="var(--window)" stroke="var(--accent)" stroke-width="3"/><circle cx="${BX+BW+SHAFT/2}" cy="${y0+18}" r="4" fill="var(--ok)"/>`;
  });
  // entrance door
  out += `<rect x="${BX+BW/2-26}" y="${groundY-50}" width="52" height="50" rx="4" fill="#8a5a35"/><rect x="${BX+BW/2-20}" y="${groundY-44}" width="40" height="38" rx="3" fill="#b98257"/><circle cx="${BX+BW/2+12}" cy="${groundY-24}" r="2.5" fill="#f3d2b3"/>`;
  out += figs.join('');
  return { svg: out, viewBox: `0 0 1000 ${H}` };
}

