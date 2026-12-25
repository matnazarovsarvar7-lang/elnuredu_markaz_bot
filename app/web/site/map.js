/* Yo'l xaritasi: har fanning o'z chizig'i. m1 zina, m2 funksiya grafiklari, geometriya uchburchaklar, fizika to'lqin, biologiya DNK. */
const zig = (t) => 1 - Math.abs((t + 100) % 2 - 1); // 0, 1, 0, 1: uchburchak tishlari (geometriya)
const Curve = {
  // keng ekran: t = 0..n, y qiymati
  wide(track, si, n) {
    const P = Math.PI;
    if (track === 'm1') return (t) => 148 - 58 * t / n;
    if (track === 'gm') return (t) => 94 + 40 * zig(t);
    if (track === 'fz') return (t) => 112 - 30 * Math.sin(P * t / 2 + .3);
    if (track === 'bi') return (t) => 112 - 32 * Math.cos(P * t / 1.5);
    return [(t) => 138 - 48 * (t / n) ** 2, (t) => 96 + 38 * (2 * t / n - 1) ** 2, (t) => 112 - 28 * Math.sin(P * t / 1.6),
      (t) => 118 - 30 * Math.abs(Math.sin(P * t / 2)), (t) => 138 - 48 * (1 - Math.exp(-2 * t))][si % 5];
  },
  tall(track, n, W) {
    const c = W / 2, A = Math.min(96, W * .27), P = Math.PI;
    if (track === 'm1') return (t) => c - A + 2 * A * t / n;
    if (track === 'm2') return (t) => c + A * Math.sin(P * t / 2 + .5);
    if (track === 'gm') return (t) => c + A * (2 * zig(t) - 1);
    return (t) => c - A * Math.cos(P * t) * (track === 'bi' ? -1 : 1);
  }
};
function drawSection(track, si, first, topics, W, state, flagged = true) {
  const cap = Math.max(3, Math.floor((W - 150) / 125));
  if (W >= 700 && topics.length > cap) { // uzun bo'lim bir necha qatorga bo'linadi
    const rows = Math.ceil(topics.length / cap), out = [];
    for (let r = 0, a = 0; r < rows; r++) { const b = a + Math.ceil((topics.length - a) / (rows - r)), s = state.slice(a, b); s.sec = state.sec; out.push(drawSection(track, si, first + a, topics.slice(a, b), W, s, r === rows - 1)); a = b; }
    return out.join('');
  }
  const wide = W >= 700, n = topics.length, H = wide ? 232 : 104 + n * 98 + 34, mob = !wide;
  const gap = wide ? Math.min(n < 3 ? 230 : 190, (W - 150) / n) : 98, f = wide ? Curve.wide(track, si, n) : Curve.tall(track, n, W);
  const pt = (t) => wide ? [76 + t * gap, f(t) + 4] : [f(t), 98 + t * gap];
  const poly = (a, b, g = pt) => { let s = []; if (track === 'm1') { for (let t = a; t < b - 1e-6; t += .5) { const p = g(t), q = g(t + .5); s.push(p, wide ? [q[0], p[1]] : [p[0], q[1]]); } s.push(g(b)); }
    else for (let k = 0, N = Math.max(2, Math.ceil((b - a) * 26)); k <= N; k++) s.push(g(a + (b - a) * k / N)); return s.map((p) => p.map((v) => v.toFixed(1)).join()).join(' '); };
  let done = 0; while (done < n && state[done].cls === 'd') done++;
  const lim = done === n ? n : done;
  let svg = '';
  if (track === 'bi') { // ikkinchi zanjir va zinalar
    const g2 = (t) => { const p = pt(t), mid = wide ? 116 : W / 2; return wide ? [p[0], 2 * mid - p[1]] : [2 * mid - p[0], p[1]]; };
    for (let t = .2; t < n; t += .2) { const p = pt(t), q = g2(t); svg += `<path d="M${p}L${q}" stroke="var(--line)" stroke-width="2"/>`; }
    svg += `<polyline points="${poly(0, n, g2)}" fill="none" stroke="var(--line)" stroke-width="3"/>`;
  }
  svg += `<polyline points="${poly(0, n)}" fill="none" stroke="var(--mut)" opacity=".55" stroke-width="3" stroke-dasharray="1 8" stroke-linecap="round"/>`;
  if (lim) svg += `<polyline points="${poly(0, lim)}" fill="none" stroke="var(--gold)" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>`;
  const C = 2 * Math.PI * 29;
  const st = topics.map((t, i) => { const [x, y] = pt(i), s = state[i], no = first + i;
    return `<a class="stn ${s.cls} ${mob ? (x > W / 2 ? 'L' : 'R') : ''}" href="#${track}-${no}" data-topic="${track}-${no}" style="left:${x}px;top:${y}px;--lw:${Math.min(gap - 6, 150)}px" aria-label="${no}-mavzu: ${esc(t)}, ${s.pct}%">
      <svg viewBox="0 0 66 66"><circle cx="33" cy="33" r="29" fill="var(--card)" stroke="var(--line)" stroke-width="${s.cls ? 5 : 2}" ${s.cls ? '' : 'stroke-dasharray="4 5"'}/>${s.pct ? `<circle cx="33" cy="33" r="29" fill="none" stroke="${s.cls === 'd' ? 'var(--gold)' : 'var(--btn)'}" stroke-width="5" stroke-linecap="round" stroke-dasharray="${C * s.pct / 100} ${C}" transform="rotate(-90 33 33)"/>` : ''}</svg>
      <em>${no}</em>${s.cls === 'd' ? `<u>${ic('check')}</u>` : ''}<b>${esc(t)}${s.pct ? `<small>${s.pct}%</small>` : ''}</b></a>`; }).join('');
  const [fx, fy] = pt(n), sd = state.sec;
  const flag = `<a class="stn flag ${sd != null ? 'd' : ''} ${mob ? (fx > W / 2 ? 'L' : 'R') : ''}" href="#${track}-nazorat-${si + 1}" style="left:${fx}px;top:${fy}px;--lw:110px"><em>${ic('flag')}</em><b>Bo'lim nazorati${sd != null ? `<small>${sd}%</small>` : ''}</b></a>`;
  return `<div class="pm ${wide ? 'wide' : 'tall'}" style="height:${H}px"><svg aria-hidden="true">${svg}</svg>${st}${flagged ? flag : ''}</div>`;
}
/* fan kartasi va bosh sahifa uchun naqshlar */
const MOTIF = {
  m1: '<svg class="art" viewBox="0 0 220 110" aria-hidden="true"><path d="M4 104H50V80H94V56H138V32H182V8H216" fill="none" stroke="#0E2A47" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"/></svg>',
  m2: '<svg class="art" viewBox="0 0 220 110" aria-hidden="true"><path d="M4 92C40 70 62 74 92 86S170 104 214 8" fill="none" stroke="#E9A23B" stroke-width="7" stroke-linecap="round"/></svg>',
  gm: '<svg class="art" viewBox="0 0 220 110" aria-hidden="true"><g fill="none" stroke="#F0C3B4" stroke-width="6" stroke-linejoin="round"><circle cx="152" cy="55" r="48"/><path d="M8 103L82 8L152 103Z"/></g></svg>',
  fz: '<svg class="art" viewBox="0 0 220 110" aria-hidden="true"><path d="M4 55C40 -20 72 -20 108 55S180 130 216 55" fill="none" stroke="#9CC8F0" stroke-width="7" stroke-linecap="round"/></svg>',
  bi: (() => { let r = ''; for (let x = 12; x < 214; x += 14) { const y = 44 * Math.sin((x - 4) / 212 * 2 * Math.PI); r += `<path d="M${x} ${55 - y}V${55 + y}"/>`; }
    return `<svg class="art" viewBox="0 0 220 110" aria-hidden="true"><g stroke="#8FD3AE" stroke-width="3" opacity=".6">${r}</g><path d="M4 55C40 -5 72 -5 110 55S180 115 216 55" fill="none" stroke="#A9E5C4" stroke-width="6" stroke-linecap="round"/><path d="M4 55C40 115 72 115 110 55S180 -5 216 55" fill="none" stroke="#8FD3AE" stroke-width="6" stroke-linecap="round"/></svg>`; })()
};
