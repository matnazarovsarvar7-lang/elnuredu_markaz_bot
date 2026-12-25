/* ELNUR EDU sayti: sahifalar va o'quv yo'li. Manzil # orqali (masalan #m2-6-test). */
const ICON = {check: '<path d="M20 6 9 17l-5-5"/>', x: '<path d="M18 6 6 18M6 6l12 12"/>', down: '<path d="m6 9 6 6 6-6"/>', arrow: '<path d="M5 12h14M12 5l7 7-7 7"/>', back: '<path d="m15 18-6-6 6-6"/>', play: '<path d="M6 4l14 8-14 8z"/>',
  book: '<path d="M12 7v14M3 18V5a1 1 0 0 1 1-1h4a4 4 0 0 1 4 3 4 4 0 0 1 4-3h4a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-5a3 3 0 0 0-3 2 3 3 0 0 0-3-2H4a1 1 0 0 1-1-1z"/>', list: '<path d="M10 6h11M10 12h11M10 18h11M4 6h1v4M4 10h2M6 18H4c0-1 2-2 2-3s-1-1.500-2-1"/>', target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 14l2 2 4-4"/>', pdf: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h4"/>', video: '<rect x="2" y="5" width="14" height="14" rx="2"/><path d="m16 10 6-3v10l-6-3"/>', lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  flag: '<path d="M5 21V4M5 4h13l-3 4.500 3 4.500H5"/>', send: '<path d="m22 2-7 20-4-9-9-4zM22 2 11 13"/>', menu: '<path d="M4 6h16M4 12h16M4 18h16"/>', clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', pin: '<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0z"/><circle cx="12" cy="10" r="3"/>', phone: '<path d="M6 3h4l2 5-3 2a12 12 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A17 17 0 0 1 4 5a2 2 0 0 1 2-2z"/>',
  award: '<circle cx="12" cy="8" r="6"/><path d="m8.500 13-1.500 9 5-3 5 3-1.500-9"/>', chart: '<path d="M4 21V10M10 21V4M16 21v-8M21 21H3"/>', user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>', users: '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0M16 4a4 4 0 0 1 0 8M19 21a7 7 0 0 0-3-6"/>', shield: '<path d="M12 3l8 3v6c0 4.500-3 8-8 9-5-1-8-4.500-8-9V6zM9 12l2 2 4-4"/>', bulb: '<path d="M9 18h6M10 22h4M8 14a6 6 0 1 1 8 0c-1 1-1 2-1 4H9c0-2 0-3-1-4z"/>', camera: '<path d="M4 7h3l2-3h6l2 3h3a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="4"/>'};
const ic = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICON[n] || ''}</svg>`;
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
/* matematik yozuv → HTML */
function mx(s) {
  let h = esc(s), p;
  h = h.replace(/√\(([^()]*)\)/g, '√<span class="rt">$1</span>');
  do { p = h; h = h.replace(/\[\[((?:(?!\[\[|\]\]|\|).)*)\|((?:(?!\[\[|\]\]).)*?)\]\]/g, '<span class="fr"><span>$1</span><span>$2</span></span>'); } while (h !== p);
  return h.replace(/\{\{(.*?)\}\}/g, (_, x) => `<span class="sys">${x.split(/;\s*/).map((y) => `<span>${y}</span>`).join('')}</span>`);
}
const $ = (s) => document.querySelector(s), view = $('#view'), dlg = $('#dlg');

const page = (h) => `<div class="w pg">${h}</div>`;

/* ---------- server bilan aloqa ---------- */
async function api(path, body = {}) {
  let r; try { r = await fetch('/s/api/' + path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Elnur': '1'}, body: JSON.stringify(body)}); }
  catch (e) { throw new Error('Internet aloqasini tekshiring va qayta urining.'); }
  const d = await r.json().catch(() => ({error: 'Server javob bermadi. Birozdan keyin urining.'}));
  if (!d.ok) { const e = new Error(d.error || 'Xatolik yuz berdi'); Object.assign(e, d); if (d.login && st.user) { st.user = null; } throw e; }
  return d;
}
const tmp = {get(k) { try { return sessionStorage.getItem('elnur-' + k) || ''; } catch (e) { return ''; } }, set(k, v) { try { v ? sessionStorage.setItem('elnur-' + k, v) : sessionStorage.removeItem('elnur-' + k); } catch (e) {} }};

/* ---------- holat: hammasi serverdan ---------- */
let st = {user: null}, INFO = null; const TC = {};
const slug = (code) => { const k = code.slice(0, 2), n = TRACKS[k]?.codes.indexOf(code) + 1; return n ? `${k}-${n}` : 'yol'; };
const codeOf = (id) => { const [k, n] = id.split('-'); return TRACKS[k].codes[n - 1]; };
async function refresh() {
  const d = await api('me'), T = {};
  for (const [k, t] of Object.entries(d.tracks)) { const l = t.sec.flatMap((s) => s.topics); T[k] = {...LOOK[k], name: t.name, sub: t.sub, level: t.level, sec: t.sec.map((s) => [s.name, s.topics.map((x) => x.t)]), secn: t.sec.map((s) => s.n), secq: t.sec.map((s) => s.q), nz: t.sec.map((s) => s.nz), own: t.sec.map((s) => s.own), exams: t.exams || [], codes: l.map((x) => x.c), topics: l}; }
  TRACKS = T; st = {...d, prog: {}, opened: {}, secs: d.secs || {}, exams: d.exams || {}};
  for (const [c, v] of Object.entries(d.prog || {})) st.prog[slug(c)] = v;
  for (const c of d.opened || []) st.opened[slug(c)] = 1;
}
const info = async () => INFO || (INFO = await api('info').catch(() => ({exams: [], subjects: [], bot: ''})));
const topicData = async (id) => TC[id] || (TC[id] = await api('topic', {code: codeOf(id)}));

/* ---------- o'quv yo'li hisobi ---------- */
const list = (k) => TRACKS[k].sec.flatMap((s) => s[1]);
const meta = (id) => { const [k, n] = id.split('-'); return TRACKS[k]?.topics[n - 1] || {t: 'Mavzu'}; };
const pr = (id) => st.prog[id] || [0, 0, 0, 0];
const pct = (id) => { const p = pr(id); return Math.round(30 * p[0] + 20 * p[2] + .5 * p[3]); };
const passed = (id) => pr(id)[3] >= 70;
const secOk = (k, si) => (st.secs[`${k}:${TRACKS[k].secn[si]}`] || 0) >= 70 || !(TRACKS[k].own[si] || TRACKS[k].nz[si]); // nazoratdan o'tilgan yoki nazorat hali yo'q
const isOpen = (k, n) => n === 1 || (meta(`${k}-${n}`).lesson && !meta(`${k}-${n - 1}`).x) || // oldingi mavzuning testi hali yo'q bo'lsa, qulflamaydi
  (passed(`${k}-${n - 1}`) && (place(k, n).first !== n || secOk(k, place(k, n).si - 1))) || !!st.opened[`${k}-${n}`] || pct(`${k}-${n}`) > 0;
const total = (k) => { const l = list(k); return !l.length ? 0 : Math.round(l.reduce((a, _, i) => a + pct(`${k}-${i + 1}`), 0) / l.length); };
function current(k) { const n = list(k).length; for (let i = 1; i <= n; i++) if (!passed(`${k}-${i}`) && meta(`${k}-${i}`).lesson && isOpen(k, i)) return i; for (let i = 1; i <= n; i++) if (!passed(`${k}-${i}`) && isOpen(k, i)) return i; for (let i = 1; i <= n; i++) if (!passed(`${k}-${i}`)) return i; return n; }
function place(k, n) { let a = 0; for (let i = 0; i < TRACKS[k].sec.length; i++) { const l = TRACKS[k].sec[i][1].length; if (n <= a + l) return {si: i, first: a + 1, name: TRACKS[k].sec[i][0]}; a += l; } }
const STEPS = [['dars', 'Video dars'], ['test', "O'zlashtirish testi"], ['mashq', 'Uyga vazifa']];
function nextStep(id) { const p = pr(id), m = meta(id), has = [m.lesson, m.x, m.v], full = [p[0] >= 1, p[3] >= 70, p[2] >= 1];
  const i = STEPS.findIndex((_, j) => has[j] && !full[j]); return STEPS[i < 0 ? (has[1] ? 1 : 0) : i]; }

/* ---------- umumiy qismlar ---------- */
const btn = (h, t, c = '', i = '') => `<a class="btn ${c}" href="#${h}">${i ? ic(i) : ''}${t}</a>`;
const bar = (p) => `<div class="bar" role="img" aria-label="${p}%"><i style="width:${p}%"></i></div>`;
const slot = (i, t, d, c = '') => `<div class="slot ${c}">${ic(i)}<div><b>${t}</b><span class="s">${d}</span></div></div>`;
const crumb = (a) => `<nav class="crumb" aria-label="Yo'l">${a.map((x) => x[1] ? `<a href="#${x[1]}">${x[0]}</a>` : `<span>${x[0]}</span>`).join('<span aria-hidden="true">›</span>')}</nav>`;
const MENU = [['yol', "O'quv yo'li"], ['imtihonlar', 'Imtihonlar'], ['kurslar', 'Kurslar'], ['attestatsiya', 'Attestatsiya'], ['markaz', 'Markaz haqida']];
function shell(r) {
  $('#top').innerHTML = `<div class="demo"><div class="w"><span>Sinov davri: mavzular to'ldirilmoqda</span><a href="#reja">Hamma sahifalar</a></div></div>
  <div class="hd"><div class="w"><a class="logo" href="#bosh"><i>E</i>ELNUR EDU</a>
  <nav aria-label="Asosiy menyu">${MENU.map(([h, t]) => `<a href="#${h}" ${r === h || (h === 'yol' && TRACKS[r]) ? 'aria-current="page"' : ''}>${t}</a>`).join('')}</nav>
  <div class="r">${st.user ? `<a class="me" href="#kabinet"><i class="av" style="font-style:normal">${esc(st.user.ini)}</i><span>${esc(st.user.name.split(' ').slice(0, 2).join(' '))}</span></a>` : btn('kirish', 'Kirish', 'sm', 'user')}
  <button id="burger" aria-label="Menyu" aria-expanded="false">${ic('menu')}</button></div></div></div>`;
  $('#burger').onclick = (e) => { const o = $('.hd').classList.toggle('open'); e.currentTarget.setAttribute('aria-expanded', o); };
  $('#foot').innerHTML = `<div class="w"><div><a class="logo" href="#bosh" style="color:#fff"><i>E</i>ELNUR EDU</a><p>O'quv markazi va onlayn tayyorgarlik.</p></div>
  <div><b>O'rganish</b>${Object.keys(TRACKS).map((k) => `<a href="#${k}">${TRACKS[k].name}</a>`).join('')}</div>
  <div><b>Markaz</b><a href="#kurslar">Kurslar</a><a href="#ariza">Kursga yozilish</a><a href="#markaz">Manzil va aloqa</a><a href="#sertifikat">Sertifikatni tekshirish</a></div>
  <div><b>Muhim</b>${st.sample ? '<a href="#namuna">Namuna savollar</a>' : ''}<a href="#shartlar">Shartlar va maxfiylik</a><a href="#reja">Hamma sahifalar</a></div></div>`;
}
function ask(t, d, acts) {
  dlg.innerHTML = `<h3 id="dlgt">${t}</h3><p style="margin:10px 0 20px">${d}</p><div class="gr" style="gap:10px">${acts.map((a, i) => `<button class="btn ${a[2] || ''}" data-i="${i}">${a[0]}</button>`).join('')}</div>`;
  dlg.querySelectorAll('button').forEach((b) => b.onclick = () => { dlg.close(); acts[+b.dataset.i][1]?.(); });
  dlg.showModal();
}
const go = (h) => { if (location.hash === '#' + h) route(); else location.hash = h; };
const sorry = (e) => ask('Bajarilmadi', esc(e.message), [['Yaxshi', null]]);
function need(h) { if (st.user) return true; tmp.set('back', h); location.replace('#kirish'); return false; }

/* ---------- bosh sahifa ---------- */
const HERO = (() => {
  const P = [[70, 392], [168, 352], [262, 372], [350, 296], [430, 226], [520, 118]], L = ['Video dars', 'Test', 'Uyga vazifa'], F = [30, 50, 20];
  let g = ''; for (let x = 0; x <= 600; x += 40) g += `M${x} 0V470`; for (let y = 30; y <= 470; y += 40) g += `M0 ${y}H600`;
  const curve = 'M70 392C105 372 130 352 168 352S225 384 262 372S320 330 350 296S395 252 430 226S500 170 520 118';
  return `<svg class="art" viewBox="0 0 600 470" role="img" aria-label="Grafik bo'ylab ko'tarilgan o'quv yo'li">
  <path d="${g}" stroke="#ffffff14" stroke-width="1.5"/><path d="M34 0V436H600" fill="none" stroke="#ffffff66" stroke-width="3"/>
  <path d="${curve}V436H70Z" fill="#E9A23B" opacity=".13"/><path class="ln" pathLength="1" d="${curve}" fill="none" stroke="#E9A23B" stroke-width="9" stroke-linecap="round"/>
  ${P.slice(0, 5).map(([x, y], i) => `<g><path d="M${x} ${y + 34}V436" stroke="#ffffff3d" stroke-width="2" stroke-dasharray="3 7"/><circle cx="${x}" cy="${y}" r="${i === 4 ? 35 : 28}" fill="${i < 3 ? '#F8F4EA' : i === 4 ? '#E9A23B' : '#F8F4EA'}" stroke="#0E2A47" stroke-width="7"/><text x="${x}" y="${y + (i === 4 ? 10 : 8)}" text-anchor="middle" style="font:700 ${i === 4 ? 29 : 23}px Fraunces,Georgia,serif" fill="#0E2A47">${i + 1}</text></g>`).join('')}
  <g transform="translate(520 118)"><path d="M0 0V-92" stroke="#F8F4EA" stroke-width="7" stroke-linecap="round"/><path d="M4 -90H74L56 -66L74 -42H4Z" fill="#E9A23B"/><circle r="9" fill="#F8F4EA"/></g>
  <g transform="translate(52 40)"><rect width="236" height="190" rx="22" fill="#FFFDF8"/><text x="24" y="42" style="font:600 18px Fraunces,Georgia,serif" fill="#0E2A47">Har mavzuda 3 qadam</text>
  ${L.map((t, i) => `<g transform="translate(24 ${72 + i * 29})"><circle cx="9" cy="-5" r="10" fill="${i < 1 ? '#1F6B4A' : i === 1 ? '#E9A23B' : '#EDE5D6'}"/>${i < 1 ? '<path d="M4.500 -5l3.500 3.500 6-7" fill="none" stroke="#fff" stroke-width="2.500" stroke-linecap="round" stroke-linejoin="round"/>' : ''}<text x="32" y="1" style="font:600 17px Inter,sans-serif" fill="#0E2A47">${t}</text><text x="188" y="1" text-anchor="end" style="font:500 16px Inter,sans-serif" fill="#55657A">${F[i]}%</text></g>`).join('')}</g></svg>`;
})();
const filled = () => Object.keys(TRACKS).filter((k) => list(k).length);
const subCard = (k) => { const t = TRACKS[k], p = st.user ? total(k) : 0;
  if (!list(k).length) return `<div class="sub ${k}">${MOTIF[k]}<h3>${esc(t.name)}</h3><p>${esc(t.sub)}</p><span class="big">Tez orada</span><p>Mavzular tayyorlanmoqda</p></div>`;
  return `<a class="sub ${k}" href="#${k}">${MOTIF[k]}<h3>${esc(t.name)}</h3><p>${esc(t.sub)}</p><span class="big">${p ? p + '%' : list(k).length + ' mavzu'}</span><span class="btn sm">${p ? 'Davom etish' : "Yo'lni ko'rish"}${ic('arrow')}</span></a>`; };
const som = (n) => n ? String(n).replace(/\B(?=(\d{3})+$)/g, ' ') + " so'm" : 'Bepul';
const examRow = (e) => `<div class="li" style="flex-wrap:wrap"><div class="x" style="min-width:210px"><b>${esc(e.t)}</b><small>${e.when} · ${e.n} savol, ${e.min} daqiqa</small></div><b class="nw">${som(e.price)}</b>${e.link ? `<a class="btn o sm" href="${esc(e.link)}" target="_blank" rel="noopener">Botda yozilish</a>` : ''}</div>`;
const exams = (l) => l.length ? `<div class="card">${l.map(examRow).join('')}</div>` : slot('clock', "Hozircha e'lon qilingan imtihon yo'q", "Yangi imtihon e'lon qilinsa, shu yerda chiqadi");
const V = {};
V.bosh = async () => { const I = await info(); return `<section class="hero"><div class="w"><div><h1>Imtihonga qadam-qadam tayyorlaning</h1><p>Matematika, fizika va biologiya mavzulari tartib bilan. Bir mavzuni tushunasiz, keyin keyingisi ochiladi.</p>
  <div class="row">${btn('yol', st.user ? 'Davom etish' : "Yo'lni boshlash", 'g', 'play')}${st.sample ? btn('namuna', "Savollarni sinab ko'rish", 't') : ''}</div></div>${HERO}</div></section>
  <section class="w band"><div class="row sb" style="margin-bottom:22px"><h2>Yo'lingizni tanlang</h2><button class="lk" data-go="daraja">Darajamni aniqlash</button></div><div class="gr g2">${Object.keys(TRACKS).map(subCard).join('')}</div></section>
  <section style="background:var(--soft)"><div class="w band"><h2 style="margin-bottom:30px">Bir mavzu qanday o'tadi</h2><div class="steps s3">${[['video', 'Video dars', "Muhim joyda to'xtab, savol beradi."], ['file', "O'zlashtirish testi", "15 savol. 70% dan o'tsangiz, keyingi mavzu ochiladi."], ['target', 'Uyga vazifa', "O'zingiz yechasiz. Xato ustiga bossangiz, yechimi chiqadi."]].map((x) => `<div><div class="ic">${ic(x[0])}</div><h3>${x[1]}</h3><p class="m" style="margin-top:6px">${x[2]}</p></div>`).join('')}</div></div></section>
  <section class="w band side"><div><div class="row sb" style="margin-bottom:16px"><h2>Yaqin imtihonlar</h2><a class="lk" href="#imtihonlar">Hammasi</a></div>${exams(I.exams.slice(0, 3))}</div>
  <div class="card n st0"><h3>Markazda o'qimoqchimisiz?</h3><p class="m">Ariza qoldiring, administrator o'zi bog'lanadi.</p>${btn('ariza', 'Kursga yozilish', 'g full')}</div></section>`; };

/* ---------- yo'l ---------- */
V.yol = () => page(`<h1>Qaysi yo'ldan boshlaysiz?</h1><p class="m" style="margin:10px 0 26px">Har fan oddiydan murakkabga qarab boradi.</p><div class="gr g2">${Object.keys(TRACKS).map(subCard).join('')}</div>
  <div class="card row" style="margin-top:18px">${ic('target')}<div style="flex:1;min-width:220px"><b>Qayerdan boshlashni bilmaysizmi?</b><div class="m s">Qisqa sinov sizga mos mavzuni ko'rsatadi</div></div>${btn('daraja', 'Darajamni aniqlash', 'o')}</div>
  <h2 style="margin:clamp(40px,5vw,64px) 0 8px">Ish rejasi</h2><p class="m" style="margin-bottom:22px">Fanni bosing, bo'limlari tartib bilan chiqadi.</p>
  <div class="gr">${filled().map((k) => { const t = TRACKS[k]; let a = 1; return `<details class="card prg"><summary><i style="background:${t.color}"></i><h3>${esc(t.name)}</h3><span class="m s">${t.sec.length} bo'lim, ${list(k).length} mavzu</span>${ic('down')}</summary><ol>${t.sec.map(([n, l]) => { const h = `<li><a href="#${k}-${a}">${esc(n)}</a><span class="m s">${l.length} mavzu</span></li>`; a += l.length; return h; }).join('')}</ol></details>`; }).join('')}</div>`);

// hamma mavzusi o'tilgan, lekin nazorati topshirilmagan birinchi bo'lim (1 dan), bo'lmasa 0
function waitSec(k) { let a = 0; for (let si = 0; si < TRACKS[k].sec.length; si++) { const l = TRACKS[k].sec[si][1].length; for (let i = 1; i <= l; i++) if (!passed(`${k}-${a + i}`)) return 0; if (!secOk(k, si)) return si + 1; a += l; } return 0; }
const revCard = () => st.review?.topics ? `<div class="card y"><b>Bugungi takrorlash</b><p class="s" style="margin:6px 0 14px">${st.review.list.map(esc).join(', ')}. ${st.review.n} ta savol, esdan chiqmasligi uchun.</p>${btn('takror', 'Takrorlash', 'full')}</div>` : '';
function todayCard(k) { const ws = waitSec(k); if (ws) return `<div class="card n"><span class="m s">Bugungi qadam</span><h3 style="margin:6px 0">${ws}-bo'lim nazorati</h3><p class="m" style="margin-bottom:16px">Bo'lim mavzulari tugadi. Nazoratdan 70% olsangiz, keyingi bo'lim ochiladi.</p>${btn(`${k}-nazorat-${ws}`, "Nazoratga o'tish", 'g full', 'play')}</div>`;
  const n = current(k), id = `${k}-${n}`, s = nextStep(id), l = list(k), p = pr(id);
  return `<div class="card n"><span class="m s">Bugungi qadam</span><h3 style="margin:6px 0">${esc(l[n - 1])}</h3><p class="m" style="margin-bottom:16px">${'Keyingi ish: ' + s[1].toLowerCase() + '.'}</p>${btn(id, st.user && total(k) ? 'Davom etish' : 'Boshlash', 'g full', 'play')}</div>`; }
// testdan o'tilgan, uyga vazifasi hali bajarilmagan mavzular (oxirgisi birinchi)
const homeworks = (k) => list(k).map((_, i) => `${k}-${i + 1}`).filter((id) => passed(id) && meta(id).v && pr(id)[2] < 1).reverse();
const hwCard = (k) => { const l = homeworks(k); return l.length ? `<div class="card"><b>Uyga vazifa</b>${l.slice(0, 3).map((id) => `<div class="li"><div class="x"><b>${esc(meta(id).t)}</b><small>${pr(id)[2] ? `${Math.round(pr(id)[2] * meta(id).v)} / ${meta(id).v} savol bajarildi` : `${meta(id).v} savol`}</small></div><a class="btn o sm" href="#${id}-mashq">Bajarish</a></div>`).join('')}</div>` : ''; };
const DAYS = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya'];
const weekCard = () => `<div class="card"><div class="row sb"><b>Bu hafta</b><a class="lk s" href="#tahlil">Tahlil</a></div><div style="display:grid;grid-template-columns:repeat(7,1fr);gap:6px;text-align:center" class="s">${st.week.days.map((x, i) => `<div><div style="height:34px;border-radius:9px;display:grid;place-items:center;background:${x ? 'var(--ok)' : 'var(--soft)'};color:var(--card);${i === st.week.today ? 'outline:2px solid var(--gold);outline-offset:1px' : ''}">${x ? ic('check') : ''}</div>${DAYS[i]}</div>`).join('')}</div></div>`;
function vMap(k) {
  if (!list(k).length) return page(`${crumb([["O'quv yo'li", 'yol'], [esc(TRACKS[k].name)]])}<h1 style="margin:6px 0 4px">${esc(TRACKS[k].name)}</h1><p class="m" style="margin-bottom:22px">${esc(TRACKS[k].sub)}</p>${slot('list', 'Mavzular tez orada', "Bu yo'lning ish rejasi tayyorlanmoqda")}<div style="margin-top:18px">${btn('yol', "Boshqa yo'lni tanlash")}</div>`);
  const t = TRACKS[k], p = total(k), weak = list(k).map((x, i) => [x, `${k}-${i + 1}`]).filter(([, id]) => pr(id)[3] && pr(id)[3] <= 80).slice(0, 2);
  return page(`${crumb([["O'quv yo'li", 'yol'], [esc(t.name)]])}<div class="row sb" style="margin:6px 0 20px"><div><h1 style="font-size:clamp(29px,3.6vw,42px)">${esc(t.name)}</h1><p class="m">${esc(t.sub)}</p></div><div class="row" style="flex:0 1 260px"><div style="flex:1">${bar(p)}</div><b class="f" style="font-size:27px">${p}%</b></div></div>
  <div class="side"><div><div id="maps" data-k="${k}"></div>${k === 'gm' && list(k).length < 20 ? `<div style="margin-top:18px">${slot('list', 'Qolgan mavzular tez orada', 'Geometriya rejasi tayyorlanmoqda')}</div>` : ''}</div><aside class="gr">${todayCard(k)}${hwCard(k)}${revCard()}${t.exams.length || mixed(k) >= 10 ? `<div class="card"><b>Sinov imtihoni</b><p class="m s" style="margin:6px 0 14px">Butun yo'l bo'yicha vaqtli test.</p>${btn('variant', 'Tanlash', 'o full')}</div>` : ''}${st.user ? weekCard() : `<div class="card"><b>Natija saqlansin desangiz</b><p class="m s" style="margin:6px 0 14px">Telegram orqali kiring. Parol kerak emas.</p>${btn('kirish', 'Kirish', 'o full')}</div>`}
  ${weak.length ? `<div class="card"><b>Qaytarish kerak</b><div style="margin-top:14px">${weak.map(([x, id]) => `<div class="li"><div class="x"><b>${esc(x)}</b><small>testda ${pr(id)[3]}%</small></div><a class="btn o sm" href="#${id}">Mavzuni ochish</a></div>`).join('')}</div></div>` : ''}</aside></div>`);
}
function drawMaps() {
  const box = $('#maps'); if (!box) return; const k = box.dataset.k, W = box.clientWidth - 2; let first = 1, part = '';
  box.innerHTML = TRACKS[k].sec.map(([name, l], si) => {
    const cur = waitSec(k) ? 0 : current(k), [, pt, nm] = name.match(/^(Planimetriya|Stereometriya|\d-qism)\. (.+)$/) || [0, '', name], top = pt && pt !== part ? `<h2 class="part">${pt}</h2>` : '', state = l.map((_, i) => { const n = first + i, id = `${k}-${n}`; return {pct: pct(id), cls: passed(id) ? 'd' : n === cur ? 'a' : ''}; });
    state.sec = st.secs[`${k}:${TRACKS[k].secn[si]}`];
    const all = state.every((s) => s.cls === 'd'), h = `${top}<section class="sec"><header><h3>${si + 1}. ${esc(nm)}</h3><span>${all ? 'tugadi' : state.some((s) => s.cls === 'a') ? 'hozir shu yerdasiz' : l.length + ' mavzu'}</span></header>${drawSection(k, si, first, l, W, state)}</section>`;
    part = pt; first += l.length; return h; }).join('');
}

/* ---------- mavzu ---------- */
async function vTopic(k, n) {
  const id = `${k}-${n}`, l = list(k), pl = place(k, n), p = pr(id), m = meta(id), nx = nextStep(id), C = await topicData(id), bad = (C.mistakes || []).length, nq = C.videos.reduce((a, v) => a + v.quiz.length, 0);
  const rows = [['dars', 'Video dars', m.lesson ? nq ? `${C.videos.length > 1 ? C.videos.length + ' ta video, ichida' : 'Video ichida'} ${nq} ta savol` : C.videos.length > 1 ? `${C.videos.length} ta video` : `${m.lesson} ekran` : "Tez orada to'ldiriladi", C.videos.length ? 'play' : 'book', p[0]],
    ['test', "O'zlashtirish testi", !m.x ? "Tez orada to'ldiriladi" : p[3] ? `O'zlashtirish ${p[3]}%` : `${m.x} savol, o'tish chegarasi 70%`, 'file', p[3] >= 70 ? 1 : p[3] / 100], ['mashq', 'Uyga vazifa', !m.v ? "Tez orada to'ldiriladi" : p[2] && p[2] < 1 ? `${m.v} savoldan ${Math.round(p[2] * m.v)} tasi bajarildi` : `${m.v} savol, xato qilganingizning yechimi ochiladi`, 'target', p[2]]];
  return page(`${crumb([[esc(TRACKS[k].name), k], [`${pl.si + 1}-bo'lim, ${esc(pl.name)}`, k]])}<div class="row sb" style="margin:4px 0 24px"><h1 style="font-size:clamp(28px,3.6vw,42px)">${n}. ${esc(l[n - 1])}</h1><div class="row"><span class="m s">Mavzu bajarildi</span><b class="f" style="font-size:30px">${pct(id)}%</b></div></div>
  <div class="side"><div>${rows.map(([h, t, d, i, v]) => { const a = nx[0] === h && v < 1; return `<div class="stp ${v >= 1 ? 'd' : a ? 'a' : ''}"><div class="o">${ic(v >= 1 ? 'check' : i)}</div><a class="card ${a ? 'n' : ''}" href="#${id}-${h}"><div><h3>${t}</h3><p class="m s">${d}</p>${a && v ? `<div style="margin-top:10px">${bar(Math.round(v * 100))}</div>` : ''}</div>${a ? `<span class="btn g sm">${v ? 'Davom etish' : 'Boshlash'}</span>` : v >= 1 ? `<b>${h === 'test' ? p[3] + '%' : '100%'}</b>` : ic('arrow')}</a></div>`; }).join('')}
  <div class="row sb" style="margin-top:22px">${n > 1 ? `<a class="lk" href="#${k}-${n - 1}">${ic('back')}Oldingi mavzu</a>` : '<span></span>'}${n < l.length ? `<a class="lk" href="#${k}-${n + 1}" data-topic="${k}-${n + 1}">Keyingi mavzu${ic('arrow')}</a>` : ''}</div></div>
  <aside class="gr">${C.goals.length ? `<div class="card"><b>Shu mavzuda o'rganasiz</b><ul style="margin:10px 0 0;padding-left:20px">${C.goals.map((x) => `<li style="margin:5px 0">${esc(x)}</li>`).join('')}</ul></div>` : slot('book', 'Mavzu rejasi', "O'rganiladigan qoidalar ro'yxati shu yerda turadi")}
  ${bad ? `<div class="card y"><b>Uyga vazifadagi xatolaringiz</b><p class="s" style="margin:6px 0 14px">${bad} ta savolda xato bor. Yechimini ko'rib chiqing.</p><a class="btn o sm" href="#${id}-xato">Xatolarni ko'rish</a></div>` : ''}
  <div class="card s"><b>Foiz qanday chiqadi</b>${[['Video dars', 30], ["O'zlashtirish testi", 50], ['Uyga vazifa', 20]].map(([x, y]) => `<div class="row sb" style="margin-top:6px"><span class="m">${x}</span><b>${y}%</b></div>`).join('')}</div></aside></div>`);
}
const runTop = (back, t, i, n) => `<div class="row" style="flex-wrap:nowrap;margin-bottom:12px"><a class="x44" href="#${back}" aria-label="Yopish">${ic('x')}</a><b style="flex:1">${t}</b><span class="m nw">${i} / ${n}</span></div><div class="segs" style="margin-bottom:26px" aria-hidden="true">${Array.from({length: n}, (_, j) => `<i class="${j < i ? 'y' : ''}"></i>`).join('')}</div>`;
function empty(id, h, t) { const [k, n] = id.split('-'), full = Object.keys(TRACKS).flatMap((x) => TRACKS[x].codes.map((c, i) => `${x}-${i + 1}`)).find((x) => { const m = meta(x); return h === 'dars' ? m.lesson : h === 'mashq' ? m.v : m.x; });
  return page(`<div class="run">${crumb([[esc(TRACKS[k].name), k], [esc(list(k)[n - 1]), id], [t]])}<h1 style="font-size:clamp(28px,3.4vw,40px);margin:4px 0 20px">${t}</h1><div class="gr">
  ${h === 'dars' ? slot('video', 'Video dars', 'Tez orada', 'v') + slot('book', "Dars matni", 'Qoida, chizma va formula. Tez orada') + slot('pdf', "PDF konspekt", "Tez orada")
    : slot(h === 'mashq' ? 'target' : 'file', 'Savollar hali yuklanmagan', "Bu mavzu savollari tez orada qo'shiladi")}
  ${full ? `<div class="card y"><b>Tayyor mavzuni ko'ring</b><p style="margin:6px 0 14px">«${esc(meta(full).t)}» mavzusi to'ldirilgan.</p>${btn(full + '-' + h, "Ochib ko'rish")}</div>` : ''}</div></div>`); }
let step = 0;
// bitta video dars matnining birinchi ekranida turadi; bir nechta bo'lsa, har biri alohida ekran, matn keyin
const lessonSteps = (C) => C.videos.length > 1 ? [...C.videos.map((v, i) => ({h: v.h || `${i + 1}-video`, vi: i})), ...C.lesson.filter((x) => x.p || x.f || x.fig)] : C.lesson.map((x, i) => i ? x : {...x, vi: 0});
async function vLesson(id) {
  if (!meta(id).lesson) return empty(id, 'dars', 'Video dars'); const C = await topicData(id), S = lessonSteps(C), n = S.length; step = Math.min(step, n - 1); const s = S[step];
  const nxt = step === n - 1 ? 'Tushundim, testga' : 'Tushundim, keyingisi';
  return page(`<div class="run">${runTop(id, 'Video dars', step + 1, n)}<div class="gr"><div><h1 style="font-size:clamp(28px,3.6vw,40px)">${esc(s.h)}</h1>${s.p ? `<p style="margin-top:10px;font-size:18px;white-space:pre-line">${mx(s.p)}</p>` : ''}</div>${s.vi != null ? videoHtml(C, s.vi, codeOf(id)) : ''}${s.fig ? `<div class="fig">${s.fig}</div>` : ''}${s.f?.length ? `<div class="form">${s.f.map((x) => `<div>${mx(x)}</div>`).join('')}</div>` : ''}${s.n ? `<p>${mx(s.n)}</p>` : ''}${step === n - 1 ? (C.pdf ? `<a class="btn o" href="${C.pdf}" target="_blank" rel="noopener">${ic('pdf')}PDF konspektni ochish</a>` : slot('pdf', 'PDF konspekt', 'Tez orada')) : ''}
  <div class="row sb">${step ? '<button class="btn o" data-step="-1">Orqaga</button>' : '<span></span>'}<button class="btn" id="vnext" data-t="${nxt}" data-step="1" data-of="${n}" data-end="${id}|dars|test">${nxt}</button></div></div></div>`);
}
async function vMist(id) { const [k, n] = id.split('-'), b = (await topicData(id)).mistakes || []; if (!b.length) { location.replace('#' + id); return ''; }
  return page(`<div class="run">${crumb([[esc(TRACKS[k].name), k], [esc(list(k)[n - 1]), id], ['Xatolar']])}<h1 style="margin:4px 0 8px">Uyga vazifadagi xatolar</h1>${review(b)}<div style="margin-top:20px">${btn(id + '-mashq', 'Vazifaga qaytish')}</div></div>`); }

/* ---------- savollar: mashq, test, nazorat, daraja, namuna, variant ---------- */
const L4 = 'ABCDE';
let Q = null;
async function runQ(kind, ref, back, title) { // null: savollar hali yo'q
  const r = await api('run/start', {kind, ref, run: tmp.get('run')}); if (r.empty) return null;
  if (!st.user) tmp.set('run', r.run);
  let i = r.qs.findIndex((q) => q.m == null); if (i < 0) i = r.qs.length - 1;
  Q = {...r, back, title, i, end: r.left == null ? 0 : Date.now() + r.left * 1000}; Q.qs.forEach((q) => q.sent = q.m != null); return runHtml();
}
const runHtml = () => Q.end || Q.kind === 'imtihon' ? exHtml() : qHtml(); // vaqtli testda savollar xaritasi ham chiqadi
const optHtml = (q, open) => q.o.map((t, j) => { const c = open ? (j === q.a ? 'k' : j === q.m ? 'b' : '') : ''; return `<button class="op ${c}" data-op="${j}" aria-pressed="${!open && q.m === j}" ${open ? 'disabled' : ''}><i>${L4[j]}</i><span>${mx(t)}</span>${open && j === q.a ? ic('check') : open && j === q.m ? ic('x') : ''}</button>`; }).join('');
// yechim: «1) Nomi» — qadam, «=» li nuqtasiz qator — formula katagi, «Javob: …» — yashil katak, <svg> — yechim chizmasi (serverda tekshirilgan)
function solHtml(s) {
  let fig = ''; s = (s || '').replace(/<svg[\s\S]*<\/svg>/, (x) => { fig = `<div class="fig sf">${x}</div>`; return ''; });
  const out = []; for (const ln of s.split('\n').map((x) => x.trim()).filter(Boolean)) { let m; const last = out.at(-1);
    if ((m = ln.match(/^(\d{1,2})\) (.+)$/))) out.push(['h', `<i>${m[1]}</i>${mx(m[2])}`]);
    else if ((m = ln.match(/^Javob:\s*(.+)$/))) out.push(['j', `<b>Javob</b><div>${mx(m[1])}</div>`]);
    else if (/[=≈<>≤≥]/.test(ln) && !/[.!?]$/.test(ln)) last?.[0] === 'f' ? last[1] += `<div>${mx(ln)}</div>` : out.push(['f', `<div>${mx(ln)}</div>`]);
    else out.push(['p', mx(ln)]); }
  return fig + out.map(([c, x]) => `<div class="s${c}">${x}</div>`).join('');
}
const why = (q) => q.m === q.a ? '<div class="card k" style="margin-top:16px" role="status"><b>To\'g\'ri</b></div>' : `<div class="sol" role="status"><h3>${q.m == null ? 'Javob berilmagan. Yechimi' : 'Yechimi'}</h3>${solHtml(q.s) || '<div class="sp">Yechimi hali yozilmagan.</div>'}</div>`;
function qHtml() {
  const {qs, live, i} = Q, q = qs[i], open = live && q.a != null, last = i === qs.length - 1;
  return page(`<div class="run">${runTop(Q.back, Q.title, i + 1, qs.length)}${q.fig ? `<div class="fig" style="margin-bottom:18px">${q.fig}</div>` : ''}<p class="q" style="margin-bottom:20px">${mx(q.q)}</p>${optHtml(q, open)}${open ? why(q) : ''}
  <div class="row sb" style="margin-top:22px">${!live && i ? '<button class="btn o" data-q="-1">Oldingi</button>' : `<span class="m s">${live ? 'Javob tanlang, izohi darrov chiqadi' : 'Yechimlar oxirida ochiladi'}</span>`}<button class="btn" data-q="1" ${(live ? q.a : q.m) == null ? 'disabled' : ''}>${last ? (live || Q.kind === 'takror' ? 'Tugatish' : Q.kind === 'mashq' ? 'Vazifani topshirish' : 'Testni topshirish') : 'Keyingi savol'}</button></div></div>`);
}
async function answer(j) {
  const R = Q, i = R.i, q = R.qs[i]; if (R.busy) return; q.m = j; q.sent = false; const y = scrollY, put = () => { if (Q !== R) return; view.innerHTML = runHtml(); clock(); scrollTo(0, y); view.querySelector('[data-q="1"]:not([disabled])')?.focus({preventScroll: true}); };
  if (!R.live) put(); else R.busy = true;
  try { const r = await api('run/answer', {run: R.run, i, a: j, flags: R.flags}); if (q.m === j) q.sent = true; if (R.live) { q.m = r.m; q.a = r.a; q.s = r.s; R.moved = true; } }
  catch (e) { if (e.over) return finish(); if (R.live) { q.m = null; sorry(e); } }
  R.busy = false; if (R.live) put();
}
async function finish() {
  const R = Q; if (R.fin) return; R.fin = true;
  try { for (let i = 0; i < R.qs.length; i++) if (R.qs[i].m != null && !R.qs[i].sent) await api('run/answer', {run: R.run, i, a: R.qs[i].m}).catch((e) => { if (!e.over) throw e; });
    await api('run/finish', {run: R.run}); if (!st.user) tmp.set('run', ''); if (R.kind === 'mashq') delete TC[slug(R.ref)]; if (st.user) await refresh(); go('natija-' + R.run); }
  catch (e) { R.fin = false; ask('Topshirilmadi', esc(e.message) + ' Javoblaringiz shu sahifada turibdi.', [['Qayta urinish', finish], ['Yopish', null, 'o']]); }
}
const ring = (p, ok) => { const C = 2 * Math.PI * 70, A = (.7 * 360 - 90) * Math.PI / 180; return `<svg class="ring" viewBox="0 0 172 172" role="img" aria-label="${p}%"><circle cx="86" cy="86" r="70" fill="none" stroke="var(--soft)" stroke-width="15"/><circle cx="86" cy="86" r="70" fill="none" stroke="${ok ? 'var(--ok)' : 'var(--gold)'}" stroke-width="15" stroke-linecap="round" stroke-dasharray="${C * p / 100} ${C}" transform="rotate(-90 86 86)"/><path d="M${86 + 58 * Math.cos(A)} ${86 + 58 * Math.sin(A)}L${86 + 82 * Math.cos(A)} ${86 + 82 * Math.sin(A)}" stroke="var(--ink)" stroke-width="4"/><text x="86" y="100" text-anchor="middle">${p}%</text></svg>`; };
const review = (qs) => qs.map((q, i) => `<details class="card" id="rv${i}" style="margin-top:12px;padding:0;scroll-margin-top:16px"><summary style="padding:16px 20px;cursor:pointer;min-height:56px"><span class="tag ${q.m === q.a ? 'k' : 'b'}">${q.m === q.a ? "To'g'ri" : q.m == null ? "Bo'sh" : 'Xato'}</span> ${i + 1}-savol${q.t ? '. ' + esc(q.t) : ''}</summary><div style="padding:0 20px 20px">${q.fig ? `<div class="fig" style="margin-bottom:14px">${q.fig}</div>` : ''}<p style="margin-bottom:14px">${mx(q.q)}</p>${optHtml(q, true)}${q.m === q.a ? '' : why(q)}</div></details>`).join('');
function weakOf(qs) { const m = {}; qs.forEach((q) => { if (q.m !== q.a) (m[q.t || meta(slug(q.c)).t] ||= {n: 0, c: q.c}).n++; }); return Object.entries(m).sort((a, b) => b[1].n - a[1].n); }
async function vRun(id, h) {
  const t = h === 'mashq' ? 'Uyga vazifa' : "O'zlashtirish testi"; if (!meta(id)[h === 'mashq' ? 'v' : 'x']) return empty(id, h, t); if (!need(`${id}-${h}`)) return '';
  return await runQ(h, codeOf(id), id, t) || empty(id, h, t);
}
let RES = null;
async function vResult(tok) {
  const r = await api('run/result', {run: tok}); RES = {run: tok, ref: r.ref || ''}; const w = weakOf(r.items).slice(0, 4), yech = `<div class="run" style="margin-top:40px"><h2>Savollar yechimi</h2>${review(r.items)}</div>`;
  const weak = (t) => w.length ? `<div class="card" style="text-align:left;margin-bottom:16px"><b>${t}</b><div style="margin-top:14px">${w.map(([x, v]) => `<div class="li"><div class="x"><b>${esc(x)}</b><small>${v.n} ta xato</small></div><a class="btn o sm" href="#${slug(v.c)}">Mavzuni ochish</a></div>`).join('')}</div></div>` : '';
  const topc = (t, s) => `<div class="run c">${ring(r.p, r.p >= 70)}<h1 style="font-size:36px;margin-top:20px">${t}</h1><p class="m" style="margin:8px auto 24px">${r.n} savoldan ${r.g} tasi to'g'ri.${s || ''}</p>`;
  const nums = `<p class="m s" style="margin:0 auto 10px">${r.g < r.n ? 'Xato javob raqamiga bosing, yechimi ochiladi.' : 'Hamma javob to\'g\'ri.'}</p><div class="map res">${r.items.map((q, i) => `<button class="${q.m === q.a ? 'k' : q.m == null ? '' : 'b'}" data-rev="${i}" aria-label="${i + 1}-savol yechimi">${i + 1}</button>`).join('')}</div>`;
  if (r.kind === 'mashq' && slug(r.ref) !== 'yol') { const id = slug(r.ref); return page(`${topc('Vazifa bajarildi')}${nums}${weak('Shu joylarda xato bor')}<div class="gr" style="margin:4px auto 0;gap:10px;max-width:420px">${passed(id) || !meta(id).x ? '' : btn(id + '-test', "O'zlashtirish testiga o'tish", '', 'play')}${passed(id) && +id.split('-')[1] < list(id.slice(0, 2)).length ? btn(`${id.slice(0, 2)}-${current(id.slice(0, 2))}`, 'Keyingi mavzu') : ''}${btn(id + '-mashq', 'Vazifani qayta ishlash', 'o')}${btn(id, 'Mavzuga qaytish', 'o')}</div></div>${yech}`); }
  if (r.kind === 'takror') return page(`${topc('Takrorlash tugadi')}${nums}${weak('Shularni ertaga yana takrorlaysiz')}<p class="m" style="margin:0 auto 18px">To'g'ri topilgan mavzular keyingi safar uzoqroq vaqtdan keyin chiqadi.</p>${btn(st.review?.topics ? 'takror' : 'kabinet', st.review?.topics ? 'Qolganini takrorlash' : 'Kabinetga qaytish')}</div>${yech}`);
  if (r.kind === 'test' && slug(r.ref) !== 'yol') { const id = slug(r.ref), [k, n0] = id.split('-'), n = +n0, l = list(k), ok = r.p >= 70, nx = n < l.length, ws = ok && waitSec(k), hw = ok && meta(id).v && pr(id)[2] < 1;
    return page(`${topc(ok ? `O'zlashtirish: ${r.p}%` : `Yana ${Math.ceil(r.n * .7) - r.g} ta to'g'ri javob kerak edi`, " O'tish chegarasi 70%.")}${ok && nx && !ws ? `<div class="card k" style="margin-bottom:16px"><b>${n + 1}-mavzu ochildi: ${esc(l[n])}</b></div>` : ''}${nums}${weak(ok ? 'Shu joylarda xato bor' : 'Avval shuni qaytaring')}
    <div class="gr" style="margin:4px auto 0;gap:10px;max-width:420px">${hw ? btn(id + '-mashq', "Uyga vazifaga o'tish", '', 'play') : ''}${ws ? btn(`${k}-nazorat-${ws}`, `${ws}-bo'lim nazoratiga o'tish`, hw ? 'o' : '', hw ? '' : 'play') : ok ? (nx ? btn(`${k}-${n + 1}`, "Keyingi mavzuga o'tish", hw ? 'o' : '') : btn(k, 'Xaritaga qaytish', hw ? 'o' : '')) : `${btn(id + '-test', 'Qayta test')}${nx ? `<button class="btn o" data-force="${k}-${n + 1}">Baribir keyingi mavzuni ochish</button>` : ''}`}</div><p class="note" style="margin:14px auto 0">Natija faqat o'zingizga ko'rinadi.</p></div>${yech}`); }
  if (r.kind === 'daraja' && slug(r.start || '') !== 'yol') { const id = slug(r.start), k = id.split('-')[0]; return page(`${topc('Sizga mos joy topildi')}<div class="card n"><span class="m">Shu mavzudan boshlang</span><h3 style="margin:6px 0 16px;font-size:26px">${id.split('-')[1]}. ${esc(meta(id).t)}</h3>${st.user ? `<button class="btn g" data-force="${id}">Mavzuni ochish</button>` : btn(k, "Yo'l xaritasini ko'rish", 'g')}</div></div>${yech}`); }
  if (r.kind === 'namuna') return page(`${topc('Namuna tugadi')}<div class="card n"><h3>Har mavzu shunday tushuntiriladi</h3><p class="m" style="margin:8px auto 16px">Kirsangiz, natijangiz saqlanadi.</p>${btn(st.user ? 'yol' : 'kirish', st.user ? "O'quv yo'li" : 'Kirish', 'g')}</div></div>${yech}`);
  const big = ['variant', 'imtihon', 'nazorat'].includes(r.kind), K = r.ref.slice(0, 2), parts = {};
  if (big) r.items.forEach((q) => { const id = slug(q.c), nm = r.kind === 'nazorat' ? (id === 'yol' ? q.t : meta(id).t) : id === 'yol' ? q.t || 'Boshqa' : place(id.slice(0, 2), +id.split('-')[1])?.name || q.t, o = parts[nm] ||= {n: 0, g: 0, id}; o.n++; if (q.m === q.a) o.g++; });
  const tab = Object.keys(parts).length > 1 ? `<div class="card" style="text-align:left;margin-bottom:16px"><b>${r.kind === 'nazorat' ? "Mavzular bo'yicha" : "Bo'limlar bo'yicha"}</b><div style="margin-top:14px">${Object.entries(parts).map(([x, o]) => `<div class="li"><div class="x"><div class="row sb" style="margin-bottom:8px;flex-wrap:nowrap"><span>${esc(x || 'Boshqa')}</span><b class="nw">${o.g} / ${o.n}</b></div>${bar(Math.round(100 * o.g / o.n))}</div></div>`).join('')}</div></div>` : '';
  if (r.kind === 'variant' || r.kind === 'imtihon') return page(`${topc(r.kind === 'variant' ? 'Variant yakunlandi' : 'Imtihon yakunlandi')}${nums}${tab}${weak("Ko'proq xato qilingan mavzular")}<div class="row" style="justify-content:center;margin-bottom:16px">${btn('variant', 'Boshqa imtihon', 'o')}</div><p class="note" style="margin:0 auto">Bu mashq natijasi, faqat o'zingizga ko'rinadi. Rasmiy ball va darajani faqat davlat imtihoni beradi.</p></div>${yech}`);
  if (r.kind === 'nazorat') return page(`${topc(r.p >= 70 ? "Bo'lim nazoratidan o'tdingiz" : "Bo'limni yana bir ko'rib chiqing", " O'tish chegarasi 70%.")}${nums}${tab}${weak('Avval shuni qaytaring')}<div class="row" style="justify-content:center">${r.p >= 70 && TRACKS[K] ? btn(`${K}-${current(K)}`, 'Keyingi mavzu', '', 'play') : ''}${btn(TRACKS[K] ? K : 'yol', 'Xaritaga qaytish', r.p >= 70 ? 'o' : '')}</div></div>${yech}`);
  const k = r.ref.slice(0, 2); return page(`${topc('Test tugadi')}${weak('Shu joylarda xato bor')}${btn(TRACKS[k] ? k : 'yol', 'Xaritaga qaytish')}</div>${yech}`);
}
async function vSec(k, si, run) {
  const s = TRACKS[k].sec[si - 1]; if (!s) return V.yol(); const l = s[1], first = TRACKS[k].sec.slice(0, si - 1).reduce((a, x) => a + x[1].length, 1), own = TRACKS[k].own[si - 1], has = own || TRACKS[k].nz[si - 1] > 0, h = `${k}-nazorat-${si}`, best = st.secs[`${k}:${TRACKS[k].secn[si - 1]}`];
  if (run && has) { if (!need(h + '-test')) return ''; const x = await runQ('nazorat', `${k}:${TRACKS[k].secn[si - 1]}`, h, "Bo'lim nazorati"); if (x) return x; }
  return page(`<div class="run">${crumb([[esc(TRACKS[k].name), k], ["Bo'lim nazorati"]])}<h1 style="margin:4px 0 12px">${si}-bo'lim nazorati: ${esc(s[0].replace(/^(Planimetriya|Stereometriya|\d-qism)\. /, ''))}</h1><p class="m">${own ? own.n : TRACKS[k].nz[si - 1] || 30} ta savol, bo'lim mavzularidan.${own?.min ? ` Vaqt: ${own.min} daqiqa.` : ' Vaqt cheklanmagan.'}${!own && TRACKS[k].nz[si - 1] && si > 1 ? " Bir qismi oldingi bo'limlardan." : ''} O'tish chegarasi 70%.${best != null ? ` Eng yaxshi natijangiz: ${best}%.` : ''}</p><div class="card" style="margin:22px 0">${l.map((t, i) => `<div class="li"><b class="x">${esc(t)}</b><span class="m">${pct(`${k}-${first + i}`)}%</span></div>`).join('')}</div>
  ${has ? btn(h + '-test', 'Nazoratni boshlash', '', 'play') : slot('flag', 'Savollar hali yetarli emas', "Mavzular to'ldirilgach, nazorat ulardan o'zi yig'iladi")}</div>`);
}
const wait = (t, d) => page(`<div class="run"><h1 style="margin-bottom:20px">${t}</h1>${slot('target', 'Savollar hali yuklanmagan', d)}</div>`);
V.takror = async () => need('takror') && (await runQ('takror', '', 'kabinet', 'Takrorlash') || page(`<div class="run"><h1 style="margin-bottom:20px">Takrorlash</h1>${slot('check', 'Bugun takrorlash yo\'q', st.review?.next ? `Keyingisi: ${st.review.next}` : "O'zlashtirish testidan o'tganingizdan keyin takrorlash shu yerda chiqadi")}<div style="margin-top:18px">${btn('yol', "O'quv yo'li")}</div></div>`));
V.namuna = async () => await runQ('namuna', '', 'bosh', 'Namuna savollar') || wait('Namuna savollar', 'Tez orada');
V.daraja = () => page(`<div class="run"><h1>Darajamni aniqlash</h1><p class="m" style="margin:10px 0 24px;font-size:18px">10 tagacha savol. Oxirida qaysi mavzudan boshlash kerakligini aytamiz.</p><div class="gr g2">${filled().map((k) => `<a class="card row sb" style="text-decoration:none" href="#daraja-${k}"><b>${esc(TRACKS[k].name)}</b>${TRACKS[k].level ? ic('arrow') : '<span class="tag">Tez orada</span>'}</a>`).join('')}</div></div>`);
const mixed = (k) => Math.min(45, TRACKS[k].secq.reduce((a, b) => a + b, 0));
V.variant = () => page(`<h1>Sinov imtihonlari</h1><p class="m" style="margin:10px 0 26px">Vaqtli test, haqiqiy imtihon sharoitida. Yechimlar oxirida ochiladi.</p><div class="gr">${filled().map((k) => { const t = TRACKS[k], n = mixed(k);
  const row = (h, nm, d, best) => `<div class="li"><div class="x"><b>${nm}</b><small>${d}</small></div>${best != null ? `<span class="tag ${best >= 70 ? 'k' : 'y'}">${best}%</span>` : ''}<a class="btn o sm" href="#${h}">Ochish</a></div>`;
  return `<section class="card"><h2 style="font-size:24px;margin-bottom:10px">${esc(t.name)}</h2>${t.exams.map((x) => row(`imtihon-${k}-${x.no}`, esc(x.t), `${x.n} savol, ${x.min} daqiqa`, st.exams[`${k}:${x.no}`])).join('')}${n >= 10 ? row(`variant-${k}`, 'Aralash variant', `${n} savol, har safar yangi`) : ''}${!t.exams.length && n < 10 ? '<p class="m">Tez orada</p>' : ''}</section>`; }).join('')}</div>`);
async function vExam(kind, k, no, run) {
  const x = kind === 'imtihon' ? TRACKS[k].exams.find((e) => e.no === no) : mixed(k) >= 10 && {t: 'Aralash variant', n: mixed(k), min: Math.round(mixed(k) * 150 / 45)}, h = kind === 'imtihon' ? `imtihon-${k}-${no}` : `variant-${k}`;
  if (!x) return wait('Sinov imtihoni', "Bu yo'lning savollari tez orada qo'shiladi");
  if (run) { if (!need(h + '-test')) return ''; const q = await runQ(kind, kind === 'imtihon' ? `${k}:${no}` : k, h, `${TRACKS[k].name}. ${x.t}`); if (q) return q; }
  const best = kind === 'imtihon' ? st.exams[`${k}:${no}`] : null;
  return page(`<div class="run">${crumb([['Sinov imtihonlari', 'variant'], [esc(TRACKS[k].name)]])}<h1 style="margin:4px 0 12px">${esc(x.t)}</h1>${x.note ? `<p style="white-space:pre-line;margin-bottom:6px">${esc(x.note)}</p>` : ''}<div class="card" style="margin:20px 0"><div class="big3"><div><b>${x.n}</b><span class="m">savol</span></div><div><b>${x.min}</b><span class="m">daqiqa</span></div>${best != null ? `<div><b>${best}%</b><span class="m">eng yaxshi natija</span></div>` : ''}</div></div>
  <ul style="margin:0 0 22px;padding-left:20px"><li>Boshlagach vaqt to'xtamaydi, sahifa yopilsa ham yuradi.</li><li>Savollarga istalgan tartibda javob berasiz, javobni o'zgartirsa bo'ladi.</li><li>Vaqt tugasa, test o'zi topshiriladi.</li></ul>${btn(h + '-test', 'Imtihonni boshlash', '', 'play')}</div>`);
}
function exHtml() {
  const {i, qs, flags} = Q, q = qs[i], n = qs.filter((x) => x.m != null).length, fl = flags.includes(i);
  return `<div class="exh"><div class="w tl"><b>${esc(Q.title)}</b><span class="clock" role="timer">${ic('clock')}<span id="clk"></span></span><button class="btn g sm" data-finish>Yakunlash</button></div></div>
  <div class="w pg side" style="padding-top:26px"><div><div class="row sb" style="margin-bottom:14px"><span class="m">${Q.kind === 'imtihon' ? `${i + 1} / ${qs.length}` : esc(q.t)}</span><button class="btn o sm" data-flag aria-pressed="${fl}">${ic('flag')}${fl ? 'Belgilangan' : 'Keyin qaytaman'}</button></div><p class="q"><b>${i + 1}.</b> ${mx(q.q)}</p>${q.fig ? `<div class="fig" style="margin-top:18px">${q.fig}</div>` : ''}</div>
  <aside><b>Javobingiz</b><div style="margin:12px 0 16px">${optHtml(q, false)}</div><div class="gr" style="grid-template-columns:1fr 1fr;gap:10px"><button class="btn o" data-ex="${i - 1}" ${i ? '' : 'disabled'}>Oldingi</button><button class="btn" data-ex="${i + 1}" ${i < qs.length - 1 ? '' : 'disabled'}>Keyingi</button></div>
  <div class="row sb" style="margin:22px 0 10px"><b>Savollar</b><span class="m s">${n} / ${qs.length} belgilandi</span></div><div class="map">${qs.map((x, j) => `<button data-ex="${j}" class="${flags.includes(j) ? 'z' : x.m != null ? 'y' : ''} ${j === i ? 'on' : ''}" aria-label="${j + 1}-savol">${j + 1}</button>`).join('')}</div></aside></div>`;
}
let tick = 0;
function clock() { const e = $('#clk'); if (!e || !Q) return; const s = Math.max(0, Math.round((Q.end - Date.now()) / 1000)); e.textContent = `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; if (!s) finish(); }

/* ---------- tahlil ---------- */
V.tahlil = () => { if (!need('tahlil')) return ''; const w = st.week, mxd = Math.max(...w.days, 1), k = filled().sort((a, b) => total(b) - total(a))[0];
  return page(`<h1>Haftalik tahlil</h1><p class="m" style="margin:8px 0 24px">Dushanbadan bugungacha.</p>${w.n ? `<div class="side"><div class="gr"><div class="card n"><div class="big3"><div><b>${w.topics}</b><span class="m">mavzu tugadi</span></div><div><b>${w.n}</b><span class="m">savol</span></div><div><b>${w.pct}%</b><span class="m">to'g'ri</span></div></div></div>
  <div class="card"><b>Kunlar bo'yicha savollar</b><div class="cols" style="margin-top:12px">${w.days.map((x, i) => `<div class="${x ? '' : 'z'}">${x || ''}<i style="height:${Math.round(120 * x / mxd)}px"></i>${DAYS[i]}</div>`).join('')}</div></div></div>
  <aside class="gr">${w.strong ? `<div class="card k"><b>Kuchli tomoningiz</b><p style="margin-top:6px">${esc(w.strong.t)}, ${w.strong.n} dan ${w.strong.ok}</p></div>` : ''}${w.weak ? `<div class="card y"><b>Qaytarish kerak</b><p style="margin:6px 0 14px">${esc(w.weak.t)}, ${w.weak.n} dan ${w.weak.ok}</p>${btn(slug(w.weak.c), 'Mavzuni ochish', 'o sm')}</div>` : ''}${todayCard(k)}</aside></div>` : `${slot('chart', "Bu hafta hali savol yechilmagan", "Vazifa yoki testdan keyin tahlil shu yerda chiqadi")}<div style="max-width:420px;margin-top:18px">${todayCard(k)}</div>`}`); };

/* ---------- imtihonlar ---------- */
V.imtihonlar = async () => { const I = await info(); return page(`<h1>Imtihonlar</h1><p class="m" style="margin:10px 0 24px">Vaqti belgilangan, haqiqiy sharoitdagi sinovlar.</p><div class="side"><div>${exams(I.exams)}</div><aside class="gr"><div class="card n"><h3>Kutmasdan sinab ko'ring</h3><p class="m" style="margin:8px 0 16px">Vaqtli sinov imtihoni, istalgan paytda.</p>${btn('variant', 'Sinov imtihonlari', 'g full')}</div>
  <div class="card"><b>Qanday yoziladi</b><p class="m s" style="margin-top:6px">Yozilish va imtihonning o'zi botda bo'ladi. Boshlanishidan 1 soat oldin bot eslatadi.</p></div></aside></div>`); };

/* ---------- markaz sahifalari ---------- */
V.kurslar = async () => { const I = await info(), l = I.site?.kurs?.length ? I.site.kurs : I.subjects.map((x) => ({nomi: x})); return page(`<h1>Kurslar</h1><p class="m" style="margin:10px 0 24px">Markazda guruhda o'qish uchun.</p>${l.length ? `<div class="gr g2">${l.map((c) => `<div class="card st0"><h3 style="font-size:25px">${esc(c.nomi)}</h3>${c.kimga ? `<p>${esc(c.kimga)}</p>` : ''}<p class="m">${esc([c.kunlar, c.narx].filter(Boolean).join(' · ')) || 'Kunlar, vaqt va narxni administrator aytadi.'}</p><a class="btn o" href="#ariza" data-fan="${esc(c.nomi)}">Shu kursga yozilish</a></div>`).join('')}</div>` : slot('book', "Kurslar ro'yxati tez orada", 'Hozircha ariza qoldirsangiz, administrator aytib beradi') + `<div style="margin-top:16px">${btn('ariza', 'Ariza qoldirish')}</div>`}`); };
let F = {fan: ''}, sent = false;
V.ariza = async () => { const I = await info(), l = [...new Set([...(I.site?.kurs?.length ? I.site.kurs.map((x) => x.nomi) : I.subjects), 'Boshqa fan'])]; return sent ? page(`<div class="run c"><div class="card k" style="padding:40px 24px"><h1 style="font-size:34px">Ariza qabul qilindi</h1><p style="margin:10px auto 0">Administrator siz qoldirgan raqamga qo'ng'iroq qiladi.</p></div><div style="margin-top:20px"><button class="btn o" data-newlead>Yana bitta ariza</button></div></div>`)
  : page(`<div class="run" style="max-width:560px"><h1>Kursga yozilish</h1><p class="m" style="margin:10px 0 24px">Administrator siz bilan bog'lanadi.</p><form id="lead" class="gr" novalidate><label class="fl">O'quvchining ism-familiyasi<input type="text" id="f-name" autocomplete="name" maxlength="60" value="${esc(F.name || '')}"></label><div><b style="font-size:15px">Fan</b><div class="row" style="gap:8px;margin-top:8px">${l.map((c) => `<button type="button" class="pill" data-pick="${esc(c)}" aria-pressed="${F.fan === c}">${esc(c)}</button>`).join('')}</div></div>
  <label class="fl">Telefon<input type="tel" id="f-tel" inputmode="tel" autocomplete="tel" maxlength="20" placeholder="+998" value="${esc(F.tel || '')}"></label><input id="f-web" type="text" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px;width:1px"><label class="ck"><input type="checkbox" id="f-ok" ${F.ok ? 'checked' : ''}><span>Ma'lumotim faqat ariza uchun ishlatilishiga roziman. <a href="#shartlar">Shartlar</a></span></label><div class="err" id="f-err" role="alert"></div><button class="btn g">Ariza yuborish</button></form></div>`); };
V.attestatsiya = () => page(`<div class="hero" style="border-radius:26px"><div class="w" style="grid-template-columns:minmax(0,1fr);padding-inline:clamp(22px,4vw,48px)"><div><h1>Attestatsiyaga tayyorgarlik</h1><p>O'qituvchilar uchun. Toifangizni tanlaysiz, sinovdan o'tasiz, qaysi mavzuda ball yo'qolayotganini ko'rasiz.</p><div class="row">${btn('imtihonlar', "Sinovlarni ko'rish", 'g')}${btn('kirish', 'Kabinetga kirish', 't')}</div></div></div></div>
  <div class="gr g3" style="margin-top:22px">${[['target', "Maqsad toifa", "Toifa tanlanadi, har natija shunga solishtiriladi."], ['file', 'Sinov imtihoni', "Vaqti va savollar soni haqiqiy imtihonga yaqin."], ['lock', 'Faqat sizga', "Reyting yo'q, natijani boshqa hech kim ko'rmaydi."]].map((x) => `<div class="card st0" style="--g:10px">${ic(x[0])}<h3>${x[1]}</h3><p class="m">${x[2]}</p></div>`).join('')}</div><h2 style="margin:44px 0 18px">Fanlar</h2>${slot('book', "Fanlar ro'yxati yuklanadi", "Qaysi fanlardan attestatsiya sinovi borligi shu yerda chiqadi")}`);
const tel = (x) => `<a href="tel:${esc(x.replace(/[^+\d]/g, ''))}">${esc(x)}</a>`;
V.markaz = async () => { const S = (await info()).site || {}, M = S.markaz || {}, tg = (M.telegram || '').replace(/^(https?:\/\/)?(t\.me\/|@)?/, '').replace(/[^\w+/]/g, '');
  const L = [['pin', 'Manzil', M.manzil && esc(M.manzil) + (M.xarita ? ` <a href="${esc(M.xarita)}" target="_blank" rel="noopener">Xaritada ochish</a>` : '')], ['phone', 'Telefon', M.telefon && M.telefon.split(/[,;\n]/).filter((x) => x.trim()).map((x) => tel(x.trim())).join('<br>')], ['clock', 'Ish vaqti', M.vaqt && esc(M.vaqt)], ['send', 'Telegram', tg && `<a href="https://t.me/${tg}" target="_blank" rel="noopener">@${tg}</a>`]].filter((x) => x[2]);
  return page(`<h1>Markaz haqida</h1><div class="side" style="margin-top:24px"><div class="gr">${M.haqida ? `<p style="font-size:18px;white-space:pre-line">${esc(M.haqida)}</p>` : slot('book', 'Markaz haqida', "Ma'lumot tez orada qo'shiladi")}
  ${S.ustoz?.length ? `<h2 style="margin-top:20px">Ustozlar</h2><div class="gr g2">${S.ustoz.map((u) => `<div class="card"><div class="row" style="flex-wrap:nowrap"><i class="av" style="font-style:normal">${esc(u.ism.split(' ').slice(0, 2).map((w) => w[0]).join(''))}</i><div><b>${esc(u.ism)}</b><div class="m s">${esc(u.fan)}</div></div></div>${u.matn ? `<p style="margin-top:12px">${esc(u.matn)}</p>` : ''}</div>`).join('')}</div>` : ''}</div>
  <aside class="gr"><div class="card"><h3 style="margin-bottom:16px">Aloqa</h3>${L.length ? L.map((x) => `<div class="li">${ic(x[0])}<div class="x"><b>${x[1]}</b><div>${x[2]}</div></div></div>`).join('') : '<p class="m">Ariza qoldiring, administrator o\'zi bog\'lanadi.</p>'}</div>${btn('ariza', 'Kursga yozilish', 'g full')}${btn('sertifikat', 'Sertifikatni tekshirish', 'o full')}</aside></div>`); };
let CE = null;
V.sertifikat = () => page(`<div class="run"><h1>Sertifikatni tekshirish</h1><p class="m" style="margin:10px 0 24px">Sertifikatdagi QR kod botda ochiladi. Kodni qo'lda ham tekshirsa bo'ladi.</p><form id="cert" class="row" style="align-items:end" novalidate><label class="fl" style="flex:1;min-width:200px">Sertifikat kodi<input type="text" id="c-code" autocomplete="off" maxlength="40" placeholder="masalan 12_a1b2c3d4" value="${esc(CE?.code || '')}"></label><button class="btn">Tekshirish</button></form><div class="err" id="c-err" role="alert" style="margin-top:10px"></div>
  ${CE ? (CE.found ? `<div class="card k row" style="margin-top:12px">${ic('shield')}<b>Haqiqiy sertifikat</b></div><div class="card" style="margin-top:14px">${[['Raqami', CE.no], ['Egasi', CE.name], ['Turi', CE.kind], ['Natija', CE.score], ["O'rin", CE.place], ['Sana', CE.date]].filter((x) => x[1]).map((x) => `<div class="li"><span class="m" style="width:96px">${x[0]}</span><b class="x">${esc(x[1])}</b></div>`).join('')}</div>${CE.moc ? '<p class="note" style="margin-top:12px">Bu markaz sinov imtihonining natijasi. Rasmiy Milliy sertifikatni faqat davlat beradi.</p>' : ''}` : `<div class="card y" style="margin-top:12px"><b>Bunday sertifikat topilmadi</b><p style="margin-top:4px">Kodni tekshirib, qaytadan yozing.</p></div>`) : ''}</div>`);
V.shartlar = async () => { const T = await terms(); return page(`<div class="run"><h1>Shartlar va shaxsiy ma'lumotlar</h1><p class="m s" style="margin:8px 0 26px">Yangilangan: ${esc(T.date)}</p>
  <h2 style="font-size:24px;margin-bottom:12px">Qanday ma'lumot olinadi va nima uchun</h2><div class="card">${T.data.map(([a, b]) => `<div class="li"><div class="x"><b>${esc(a)}</b><div class="m" style="margin-top:3px">${esc(b)}</div></div></div>`).join('')}</div>
  ${T.sections.map(([h, l]) => `<h2 style="font-size:24px;margin:30px 0 10px">${esc(h)}</h2><ul style="margin:0;padding-left:20px">${l.map((x) => `<li style="margin:7px 0">${esc(x)}</li>`).join('')}</ul>`).join('')}
  ${st.user && st.user.terms ? '' : `<div style="margin-top:30px">${btn(st.user ? 'rozilik' : 'kirish', 'Davom etish')}</div>`}</div>`); };
V.maxfiylik = V.shartlar;


/* ---------- kirish va kabinet ---------- */
let LG = null, pollT = 0, TERMS = null, INIT = ''; // INIT — Telegram ichida ochilgan, lekin hali rozilik bermagan odam
const RZ = {yosh: '', ok: false}, keep = {get() { try { return localStorage.getItem('elnur-rozi') || ''; } catch (e) { return ''; } }, set(v) { try { localStorage.setItem('elnur-rozi', v); } catch (e) {} }};
const terms = async () => TERMS || (TERMS = await api('terms'));
const kept = () => { const [v, y] = keep.get().split(':'); return TERMS && +v === TERMS.v && y ? y : ''; }; // shu brauzerda avval berilgan rozilik
const roziBody = () => ({v: TERMS.v, rozi: RZ.ok && RZ.yosh ? RZ.yosh : kept()});
const roziHtml = (b) => `<div style="text-align:left"><b style="font-size:15px">Yoshingiz</b><div class="row" style="gap:8px;margin:8px 0 18px">${[['katta', "18 yoshga to'lganman"], ['vasiy', '18 dan kichikman']].map(([k, x]) => `<button type="button" class="pill" data-yosh="${k}" aria-pressed="${RZ.yosh === k}">${x}</button>`).join('')}</div>
  <label class="ck"><input type="checkbox" id="rz-ok" ${RZ.ok ? 'checked' : ''}><span><a href="#shartlar">Shartlar</a>${RZ.yosh === 'vasiy' ? "ni ota-onam yoki vasiyim bilan o'qidik, ikkimiz ham rozimiz" : "ni o'qidim va roziman"}. Unda qanday ma'lumotim nima uchun olinishi yozilgan.</span></label></div><div style="margin-top:20px">${b}</div>`;
V.rozilik = async () => { if (!st.user) { location.replace('#kirish'); return ''; } if (st.user.terms) { location.replace('#kabinet'); return ''; } await terms();
  return page(`<div class="run" style="max-width:480px"><div class="card" style="padding:32px 26px"><h1 style="font-size:30px;margin-bottom:8px">Shartlar</h1><p class="m" style="margin-bottom:22px">Davom etishdan oldin bir marta rozilik kerak. Natijalaringiz joyida.</p>${roziHtml(`<button class="btn full" data-rozi ${RZ.ok && RZ.yosh ? '' : 'disabled'}>Davom etish</button><button class="lk" data-out style="margin-top:14px">Rozi emasman, chiqish</button>`)}</div></div>`); };
V.kirish = async () => { if (!st.user) await terms(); if (st.user) { if (st.user.goal) { location.replace('#kabinet'); return ''; }
    return page(`<div class="run" style="max-width:480px"><h1 style="font-size:32px">Maqsadingiz qaysi?</h1><p class="m" style="margin:8px 0 20px">Keyin profilda ko'rinadi.</p><div>${st.goals.map((x) => `<button class="op" data-goal="${esc(x)}"><span>${esc(x)}</span>${ic('arrow')}</button>`).join('')}</div></div>`); }
  return page(`<div class="run" style="max-width:480px"><div class="card c" style="padding:36px 26px">${!LG || LG.msg ? `<h1 style="font-size:32px">Kabinetga kirish</h1><p class="m" style="margin:10px auto 24px">${INIT ? "Davom etishdan oldin shartlar bilan tanishing." : 'Parol va SMS kerak emas. Botda bitta tugma bosasiz.'}</p>${LG ? `<p class="err" style="margin:0 auto 14px" role="alert">${LG.msg}</p>` : ''}${((b) => kept() ? b(1) + `<p class="note" style="margin:16px auto 0"><a href="#shartlar">Shartlar</a>ga rozilik bergansiz.</p>` : roziHtml(b(RZ.ok && RZ.yosh)))((on) => `<button class="btn full" ${INIT ? 'data-rozi' : 'data-login'} ${on ? '' : 'disabled'}>${INIT ? 'Davom etish' : ic('send') + 'Telegram orqali kirish'}</button>`)}`
    : `<h1 style="font-size:28px">Botda shu raqamni bosing</h1><div class="f" style="font-size:72px;margin:18px 0">${LG.num}</div><a class="btn full" href="${esc(LG.link)}" target="_blank" rel="noopener">${ic('send')}Botni ochish</a><p class="m s" style="margin:16px auto 0" role="status">Botda «Start» bosib, ${LG.num} raqamini tanlang. Keyin shu sahifaga qayting, u o'zi ochiladi.</p><button class="lk" data-login style="margin-top:12px">Yangi raqam olish</button>`}</div></div>`); };
async function login() { try { const b = roziBody(); LG = await api('login/start', b); keep.set(`${b.v}:${b.rozi}`); } catch (e) { LG = {msg: esc(e.message)}; } if (location.hash === '#kirish') { route(); poll(); } }
async function poll() {
  clearTimeout(pollT); if (!LG?.link || st.user || location.hash !== '#kirish') return;
  let r; try { r = await api('login/poll'); } catch (e) { r = {status: 'yangi'}; }
  if (r.status === 'ok') { LG = null; try { await refresh(); } catch (e) { return sorry(e); } return entered(); }
  if (r.status === 'rad') LG = {msg: 'Kirish botda bekor qilindi yoki boshqa raqam bosildi.'}; else if (r.status === 'eskirdi') LG = {msg: 'Kirish vaqti tugadi, qaytadan bosing.'};
  if (LG.msg) return route(); clearTimeout(pollT); pollT = setTimeout(poll, 2000);
}
function entered() { for (const k in TC) delete TC[k]; if (!st.user.goal) return go('kirish'); const b = tmp.get('back') || 'kabinet'; tmp.set('back', ''); location.replace('#' + b); }
document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
const TABS = [['kabinet', 'Asosiy'], ['natijalar', 'Natijalarim'], ['sertifikatlar', 'Sertifikatlar'], ['yozma', 'Yozma ish'], ['profil', 'Profil']];
const cab = (h, b) => need(h) ? page(`<nav class="tabs" aria-label="Kabinet">${TABS.map(([k, t]) => `<a class="pill" href="#${k}" ${k === h ? 'aria-current="page"' : ''}>${t}</a>`).join('')}</nav>${b()}`) : '';
V.kabinet = async () => { const e = (await info()).exams[0]; return cab('kabinet', () => { const ks = Object.keys(TRACKS).filter((k) => total(k)).sort((a, b) => total(b) - total(a)); return `<h1 style="margin:18px 0 22px">Salom, ${esc(st.user.name)}</h1><div class="side"><div class="gr">${ks.length ? todayCard(ks[0]) : `<div class="card n"><h3>Fan tanlab, birinchi mavzuni boshlang</h3><p class="m" style="margin:6px 0 16px">Natijangiz shu yerda yig'iladi.</p>${btn('yol', 'Fan tanlash', 'g', 'play')}</div>`}
  ${ks.length ? `<div class="card"><h3 style="margin-bottom:16px">Yo'llarim</h3>${ks.map((x) => `<div class="li"><div class="x"><div class="row sb" style="margin-bottom:8px"><b>${esc(TRACKS[x].name)}</b><span>${total(x)}%</span></div>${bar(total(x))}</div><a class="btn o sm" href="#${x}">Xarita</a></div>`).join('')}<div class="li"><span class="x m">Yana bir fan qo'shish</span><a class="lk" href="#yol">Tanlash</a></div></div>` : ''}</div>
  <aside class="gr">${revCard()}${weekCard()}${e ? `<div class="card"><b>Yaqin imtihon</b><p style="margin:8px 0 2px;font-weight:600">${esc(e.t)}</p><p class="m s" style="margin-bottom:14px">${e.when}</p>${btn('imtihonlar', "Ko'rish", 'o sm')}</div>` : ''}</aside></div>`; }); };
V.natijalar = () => cab('natijalar', () => `<h1 style="margin:18px 0 22px">Natijalarim</h1>${st.hist.length ? `<div class="card">${st.hist.map((x) => `<div class="li"><div class="x"><a href="#natija-${x.id}" style="font-weight:600">${esc(x.t)}</a><small>${x.k}, ${x.d}</small></div><div style="width:24%">${bar(x.p)}</div><b class="f" style="font-size:21px;width:58px;text-align:right">${x.p}%</b></div>`).join('')}</div>` : slot('chart', "Hali natija yo'q", 'Birinchi mashq yoki testdan keyin shu yerda chiqadi')}<div class="row" style="margin-top:16px">${btn('tahlil', 'Haftalik tahlil', 'o', 'chart')}</div>`);
V.sertifikatlar = () => cab('sertifikatlar', () => `<h1 style="margin:18px 0 22px">Sertifikatlar</h1>${st.certs.length ? `<div class="card">${st.certs.map((c) => `<div class="li">${ic('award')}<div class="x"><b>${esc(c.kind || c.no)}</b><small>${esc([c.score, c.date].filter(Boolean).join(', '))}</small></div><button class="btn o sm" data-cert="${esc(c.code)}">Ochish</button></div>`).join('')}</div><p class="note" style="margin-top:12px">PDF nusxasi botda yuborilgan.</p>` : slot('award', "Hali sertifikat yo'q", "Imtihonda daraja olsangiz, sertifikat shu yerda va botda chiqadi")}`);
V.yozma = () => cab('yozma', () => `<div class="row" style="margin:18px 0 6px"><h1>Yozma ish</h1><span class="tag y">Keyingi bosqich</span></div><p class="m" style="margin-bottom:22px">Yechimni yozasiz yoki daftarni rasmga olasiz, tekshiruv har qadamga ball beradi.</p><div class="gr g2"><div class="card"><p style="font-size:18px">Tenglamani yeching:</p><p class="f" style="font-size:23px;margin:6px 0 16px">log₂(x − 1) + log₂(x + 1) = 3</p><div class="f" style="font-size:20px;line-height:2;border-top:1px solid var(--line);padding-top:12px">log₂((x − 1)(x + 1)) = 3<br>x² − 1 = 8<br>x² = 9<br>Javob: −3 va 3</div></div>
  <div class="card"><div class="row sb"><b>Tekshiruv natijasi</b><span class="tag y">Taxminiy</span></div><div class="f" style="font-size:42px;margin:8px 0">3 <span class="m" style="font:500 16px Inter,sans-serif;letter-spacing:0">4 balldan</span></div>${[["Logarifmlarni qo'shish", 1], ['Tenglamani soddalashtirish', 1], ['Ildizlarni topish', 1], ['Aniqlanish sohasini tekshirish', 0]].map((x) => `<div class="li"><span style="color:var(--${x[1] ? 'ok' : 'bad'})">${ic(x[1] ? 'check' : 'x')}</span><span class="x">${x[0]}</span><b>${x[1]}/1</b></div>`).join('')}<div class="card y" style="margin-top:16px;padding:16px">Logarifm ostidagi ifoda musbat bo'lishi kerak: x > 1. Shuning uchun x = −3 yaramaydi. Javob: x = 3.</div></div></div>`);
V.profil = () => cab('profil', () => `<h1 style="margin:18px 0 22px">Profil</h1><div class="run" style="margin:0"><div class="card"><div class="li"><span class="m" style="width:100px">Ism</span><b class="x">${esc(st.user.name)}</b></div><div class="li"><span class="m" style="width:100px">Kirish</span><b class="x">Telegram orqali</b></div><label class="fl li" style="display:block">Maqsad<select id="p-goal">${st.user.goal ? '' : '<option value="">Tanlang</option>'}${st.goals.map((g) => `<option ${g === st.user.goal ? 'selected' : ''}>${esc(g)}</option>`).join('')}</select></label></div><div class="row" style="margin-top:18px"><button class="btn o" data-out>Chiqish</button><button class="lk" data-outall>Hamma qurilmadan chiqish</button></div><div style="margin-top:10px"><button class="lk" data-wipe style="color:var(--bad)">Ma'lumotlarimni o'chirish</button></div></div>`);

/* ---------- hamma sahifalar (sinov davrida) ---------- */
V.reja = () => { const all = Object.values(TRACKS).flatMap((t) => t.topics), full = all.filter((t) => t.lesson && t.x).length, g = (t, d, a) => `<section><h2 style="font-size:25px">${t}</h2><p class="m" style="margin:6px 0 14px">${d}</p><div class="card">${a.map(([h, n, w, k]) => `<div class="li"><div class="x"><a href="#${h}" style="font-weight:600">${n}</a><small>${w}</small></div><span class="tag ${k ? 'k' : 'y'}">${k ? 'Ishlaydi' : "To'ldiriladi"}</span></div>`).join('')}</div></section>`;
  const f = all.find((t) => t.lesson && t.x), id = f ? slug(f.c) : 'm1-1', k = id.split('-')[0];
  return page(`<h1>Hamma sahifalar</h1><p class="m" style="margin:10px 0 28px">${all.length} mavzudan ${full} tasi to'ldirilgan.</p><div class="gr g2" style="gap:32px 24px;align-items:start">
  ${g("O'quv yo'li", `${Object.keys(TRACKS).length} yo'l, ${all.length} mavzu`, [['yol', 'Fan tanlash va ish rejasi', "Tartib ustozlarning ish rejasiga qarab almashtiriladi", 1], ...Object.keys(TRACKS).map((x) => [x, `${esc(TRACKS[x].name)} xaritasi`, `${TRACKS[x].topics.filter((t) => t.lesson).length} / ${TRACKS[x].topics.length} mavzuda dars bor`, TRACKS[x].topics.length && TRACKS[x].topics.every((t) => t.lesson)])])}
  ${g('Bitta mavzu ichi', f ? `Namuna: ${esc(f.t)}` : 'Hali namuna yo\'q', [[id + '-dars', 'Video dars', 'Kerak: video, video ichidagi savollar, matn'], [id + '-test', "O'zlashtirish testi va natija", 'Kerak: 30 savol'], [id + '-mashq', 'Uyga vazifa', 'Kerak: 20 savol'], [`${k}-nazorat-2`, "Bo'lim nazorati", "Yuklanmagan bo'lsa, mavzu savollaridan yig'iladi", 1], ['daraja', 'Darajamni aniqlash', "Shu savollardan yig'iladi", 1], ['variant', 'Sinov imtihonlari', `${Object.values(TRACKS).reduce((a, x) => a + x.exams.length, 0)} ta tayyor imtihon yuklangan, aralash variant o'zi yig'iladi`, 1]])}
  ${g('Ochiq sahifalar', "Kirmasdan ko'rinadi", [['bosh', 'Bosh sahifa', '', 1], ['namuna', 'Namuna savollar', 'Namuna deb belgilangan savollar', st.sample], ['imtihonlar', 'Imtihonlar', "Botdagi e'lonlardan olinadi", 1], ['kurslar', 'Kurslar', 'Kerak: jadval va narx', INFO?.site?.kurs], ['ariza', 'Kursga yozilish', 'Botdagi arizalarga tushadi', 1], ['attestatsiya', 'Attestatsiya', "Kerak: fanlar ro'yxati"], ['markaz', 'Markaz haqida', 'Kerak: manzil, telefon, ustozlar', INFO?.site?.markaz], ['sertifikat', 'Sertifikatni tekshirish', 'Botdagi sertifikatlardan olinadi', 1], ['shartlar', 'Shartlar va maxfiylik', 'Kirishdan oldin rozilik olinadi', 1]])}
  ${g("O'quvchi kabineti", 'Kirgandan keyin', [['kirish', 'Kirish', 'Bot orqali tasdiqlash', 1], ['kabinet', 'Asosiy', '', 1], ['natijalar', 'Natijalarim', '', 1], ['tahlil', 'Haftalik tahlil', '', 1], ['sertifikatlar', 'Sertifikatlar', '', 1], ['yozma', 'Yozma ish tekshiruvi', 'Namuna, keyingi bosqich'], ['profil', 'Profil', '', 1]])}</div>`); };

/* ---------- yo'naltirish ---------- */
async function resolve(h) {
  let m;
  if (V[h]) return V[h]();
  if (TRACKS[h]) return vMap(h);
  if ((m = h.match(/^natija-([0-9a-f]{24})$/))) return vResult(m[1]);
  if ((m = h.match(/^daraja-(\w\w)$/)) && TRACKS[m[1]]) return await runQ('daraja', m[1], 'daraja', 'Darajamni aniqlash') || wait('Darajamni aniqlash', "Savollar yuklangach, test o'zi yig'iladi");
  if ((m = h.match(/^variant-(\w\w)(-test)?$/)) && TRACKS[m[1]]) return vExam('variant', m[1], 0, !!m[2]);
  if ((m = h.match(/^imtihon-(\w\w)-(\d+)(-test)?$/)) && TRACKS[m[1]]) return vExam('imtihon', m[1], +m[2], !!m[3]);
  if ((m = h.match(/^(\w\w)-nazorat-(\d+)(-test)?$/)) && TRACKS[m[1]]) return vSec(m[1], +m[2], !!m[3]);
  if ((m = h.match(/^(\w\w)-(\d+)(?:-(dars|misol|mashq|test|xato))?$/)) && TRACKS[m[1]] && +m[2] >= 1 && +m[2] <= list(m[1]).length) { const id = `${m[1]}-${m[2]}`;
    return !m[3] ? vTopic(m[1], +m[2]) : m[3] === 'dars' ? vLesson(id) : m[3] === 'misol' ? vRun(id, 'test') : m[3] === 'xato' ? vMist(id) : vRun(id, m[3]); }
  return page(`<div class="run c"><h1>Sahifa topilmadi</h1><div style="margin-top:20px">${btn('bosh', 'Bosh sahifa')}</div></div>`);
}
// mavzu ichidagi har sahifada: kamchilik yoki taklif yozish
const fbOf = (h) => /^\w\w-\d+(-(dars|misol|mashq|test|xato))?$/.test(h) && TRACKS[h.slice(0, 2)] ? h.split('-').slice(0, 2).join('-') : RES && h === 'natija-' + RES.run && /^\w\w-\d/.test(RES.ref) && slug(RES.ref) !== 'yol' ? slug(RES.ref) : '';
function fbar(h) { const b = $('#fb'), id = fbOf(h); b.hidden = !id || !meta(id).lesson; b.innerHTML = b.hidden ? '' : `<button class="lk" data-fb="${id}">Kamchilik yoki taklif yozish</button>`; }
function fbAsk(id, was = '') {
  if (!need(location.hash.slice(1))) return;
  const h = location.hash.slice(1).split('-'), nm = STEPS.find((x) => x[0] === h[2])?.[1] || (h[0] === 'natija' ? 'Natija sahifasi' : 'Mavzu sahifasi');
  const place = Q ? `${nm}, ${Q.i + 1}-savol: ${Q.qs[Q.i].q.slice(0, 120)}` : h[2] === 'dars' ? `${nm}, ${step + 1}-ekran` : nm;
  dlg.innerHTML = `<h3 id="dlgt">Kamchilik yoki taklif</h3><p class="m s" style="margin:8px 0 4px">${esc(place)}</p><textarea id="fbt" maxlength="1000" aria-labelledby="dlgt" placeholder="Nima tushunarsiz, xato yoki yetishmayapti?">${esc(was)}</textarea><div class="err" id="fbe" role="alert"></div><div class="gr" style="gap:10px;margin-top:14px"><button class="btn" id="fbs">Yuborish</button><button class="btn o" id="fbx">Yopish</button></div>`;
  $('#fbx').onclick = () => dlg.close();
  $('#fbs').onclick = async (e) => { e.target.disabled = true; try { await api('note', {code: codeOf(id), place, text: $('#fbt').value}); ask('Rahmat, yuborildi', "Yozganingizni ustoz o'qiydi.", [['Davom etish', null]]); } catch (x) { $('#fbe').textContent = x.message; e.target.disabled = false; } };
  dlg.showModal(); $('#fbt').focus();
}
let prev = null, turn = 0;
async function route() {
  const h = location.hash.slice(1) || 'bosh', me = ++turn; if (h !== prev) { step = 0; if (h !== 'ariza') sent = false; } if (Q?.moved && st.user) { Q = null; for (const k in TC) delete TC[k]; await refresh().catch(() => {}); if (me !== turn) return; } Q = null; clearInterval(tick);
  if (st.user && !st.user.terms && !['bosh', 'shartlar', 'maxfiylik', 'rozilik'].includes(h)) { if (h !== 'kirish') tmp.set('back', h); return location.replace('#rozilik'); }
  let html; try { html = await resolve(h); } catch (e) { html = page(`<div class="run c"><h1 style="font-size:30px">Ochilmadi</h1><p class="m" style="margin:10px auto 20px">${esc(e.message)}</p><button class="btn" data-again>Qayta urinish</button></div>`); if (e.login) return need(h); }
  if (me !== turn || !html) return; const same = h === prev; prev = h; shell(h.split('-')[0]); view.innerHTML = html;
  drawMaps(); fbar(h); if ($('#vp')) { const id = h.replace(/-dars$/, ''); mountVideo(id, TC[id]); } if ($('#clk')) { clock(); tick = setInterval(clock, 1000); }
  if (!same) { scrollTo(0, 0); view.focus({preventScroll: true}); }
}
const redo = () => { const y = scrollY; route().then(() => scrollTo(0, y)); };
const put = () => { const y = scrollY; view.innerHTML = runHtml(); clock(); scrollTo(0, y); };
async function force(id) { if (!st.user) return need(id); try { await api('open', {code: codeOf(id)}); await refresh(); go(id); } catch (e) { sorry(e); } }
document.addEventListener('click', async (e) => {
  const t = e.target.closest('button,a'); if (!t) return; const d = t.dataset;
  if (d.topic) { const [k, n] = d.topic.split('-'); if (!isOpen(k, +n)) { e.preventDefault(); const ws = waitSec(k), c = current(k); if (ws) return ask(`Avval ${ws}-bo'lim nazorati`, "Nazoratdan 70% olsangiz, keyingi bo'lim ochiladi.", [["Nazoratga o'tish", () => go(`${k}-nazorat-${ws}`)], ['Baribir shu mavzuni ochish', () => force(d.topic), 'o']]); return ask(`Avval ${c}-mavzu`, `«${esc(list(k)[c - 1])}» testidan 70% olsangiz, navbatdagi mavzu ochiladi.`, [[`${c}-mavzuga o'tish`, () => go(`${k}-${c}`)], ['Baribir shu mavzuni ochish', () => force(d.topic), 'o']]); } return; }
  if (d.go) return go(d.go);
  if (d.fb) return fbAsk(d.fb);
  if (d.rev) { const x = $('#rv' + d.rev); x.open = true; return x.scrollIntoView({behavior: 'smooth', block: 'start'}); }
  if (d.fan) { F.fan = d.fan; return; }
  if (d.force) return force(d.force);
  if (d.step) { const n = step + +d.step; if (n >= +d.of) { const [id, kind, nx] = d.end.split('|'); if (st.user) { t.disabled = true; try { await api('step', {code: codeOf(id), kind}); await refresh(); } catch (x) { t.disabled = false; return sorry(x); } } return go(`${id}-${nx}`); } step = Math.max(0, n); await route(); return scrollTo(0, 0); }
  if (d.op != null && Q) return answer(+d.op);
  if (d.q && Q) { const n = Q.i + +d.q; if (n >= Q.qs.length) { t.disabled = true; return finish(); } Q.i = n; view.innerHTML = qHtml(); return scrollTo(0, 0); }
  if (d.ex != null && Q) { Q.i = +d.ex; return put(); }
  if ('flag' in d && Q) { const i = Q.i; Q.flags = Q.flags.includes(i) ? Q.flags.filter((x) => x !== i) : [...Q.flags, i]; put(); return api('run/answer', {run: Q.run, flags: Q.flags}).catch(() => {}); }
  if ('finish' in d) { const n = Q.qs.filter((x) => x.m == null).length; return ask('Yakunlaysizmi?', n ? `${n} ta savol belgilanmagan.` : 'Hamma savol belgilangan.', [['Yakunlash', finish], ['Davom etish', null, 'o']]); }
  if (d.yosh) { RZ.yosh = d.yosh; RZ.ok = false; return redo(); }
  if ('rozi' in d) { t.disabled = true; try { const b = roziBody(); if (INIT) { await api('login/init', {init: INIT, ...b}); INIT = ''; } else await api('terms', b); keep.set(`${b.v}:${b.rozi}`); await refresh(); return entered(); } catch (x) { t.disabled = false; return sorry(x); } }
  if ('login' in d) { t.disabled = true; return login(); }
  if (d.goal) { t.disabled = true; try { await api('goal', {goal: d.goal}); st.user.goal = d.goal; entered(); } catch (x) { t.disabled = false; sorry(x); } return; }
  if (d.pick) { grab(); F.fan = d.pick; return redo(); }
  if (d.cert) { try { CE = {...await api('cert', {code: d.cert}), code: d.cert}; go('sertifikat'); } catch (x) { sorry(x); } return; }
  if ('newlead' in d) { sent = false; return route(); }
  if ('again' in d) { t.disabled = true; if (!Object.keys(TRACKS).length) return boot(); return route(); }
  if ('out' in d || 'outall' in d) { try { await api('logout', {all: 'outall' in d}); for (const k in TC) delete TC[k]; await refresh(); go('bosh'); } catch (x) { sorry(x); } return; }
  if ('wipe' in d) return ask("Ma'lumotlaringiz o'chirilsinmi?", "Profil, maqsad, rasm, o'quv yo'lidagi natijalar, Nur va kurs arizasidagi ism-raqam o'chadi. Buni qaytarib bo'lmaydi. Rasmiy imtihon natijalari, sertifikat va to'lov yozuvlari markazda qoladi.", [["O'chirish", async () => { try { await api('erase'); await refresh(); go('bosh'); } catch (x) { sorry(x); } }], ['Bekor qilish', null, 'o']]);
});
function grab() { F.name = $('#f-name')?.value; F.tel = $('#f-tel')?.value; F.ok = $('#f-ok')?.checked; }
document.addEventListener('submit', async (e) => { e.preventDefault(); const b = e.target.querySelector('.btn');
  if (e.target.id === 'cert') { const code = $('#c-code').value.trim(); if (!code) { $('#c-err').textContent = 'Kodni yozing.'; return; } b.disabled = true; try { CE = {...await api('cert', {code}), code}; route(); } catch (x) { $('#c-err').textContent = x.message; b.disabled = false; } return; }
  grab(); if (!F.fan) { $('#f-err').textContent = 'Fanni tanlang.'; return; } b.disabled = true;
  try { await api('lead', {name: F.name, tel: F.tel, ok: F.ok, fan: F.fan, web: $('#f-web').value}); F = {fan: ''}; sent = true; await route(); scrollTo(0, 0); } catch (x) { $('#f-err').textContent = x.message; b.disabled = false; } });
document.addEventListener('change', async (e) => { if (e.target.id === 'rz-ok') { RZ.ok = e.target.checked; const b = $('[data-login],[data-rozi]'); if (RZ.ok && !RZ.yosh) { e.target.checked = RZ.ok = false; return ask('Yoshingizni tanlang', "Avval «Yoshingiz» qatoridan bittasini bosing.", [['Yaxshi', null]]); } b.disabled = !RZ.ok; return; } if (e.target.id === 'p-goal' && e.target.value) { try { await api('goal', {goal: e.target.value}); st.user.goal = e.target.value; } catch (x) { sorry(x); } } });
addEventListener('hashchange', route);
let rw = 0; addEventListener('resize', () => { if ($('#maps') && innerWidth !== rw) { rw = innerWidth; drawMaps(); } });
async function boot() {
  let init = ''; const back = (new URLSearchParams(location.search).get('p') || '').replace(/[^\w-]/g, ''); if (location.hash.includes('tgWebAppData=')) { init = new URLSearchParams(location.hash.slice(1)).get('tgWebAppData') || ''; history.replaceState(null, '', location.pathname + '#' + (back || 'yol')); }
  try { if (init) { const r = await api('login/init', {init}).catch(() => ({})); if (r.status === 'terms') INIT = init; } await refresh(); if (init && (INIT || (st.user && !st.user.goal))) history.replaceState(null, '', '#kirish'), tmp.set('back', back || 'yol'); await route(); }
  catch (e) { view.innerHTML = page(`<div class="run c"><h1 style="font-size:30px">Sayt ochilmadi</h1><p class="m" style="margin:10px auto 20px">${esc(e.message)}</p><button class="btn" data-again>Qayta urinish</button></div>`); }
}
boot();
