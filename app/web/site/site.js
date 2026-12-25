/* ELNUR EDU sayti: sahifalar va o'quv yo'li. Manzil # orqali (masalan #m2-6-test). */
const ICON = {check: '<path d="M20 6 9 17l-5-5"/>', x: '<path d="M18 6 6 18M6 6l12 12"/>', arrow: '<path d="M5 12h14M12 5l7 7-7 7"/>', back: '<path d="m15 18-6-6 6-6"/>', play: '<path d="M6 4l14 8-14 8z"/>',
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

/* ---------- holat (ko'rsatuvda shu brauzerda; keyin serverda) ---------- */
const KEY = 'elnur-sayt-1';
let st = load();
function load() { try { const v = JSON.parse(localStorage.getItem(KEY)); if (v && v.prog) return {...structuredClone(START), ...v}; } catch (e) {} return structuredClone(START); }
function save() { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} }

/* ---------- o'quv yo'li hisobi ---------- */
const list = (k) => TRACKS[k].sec.flatMap((s) => s[1]);
const pr = (id) => (st.user && st.prog[id]) || [0, 0, 0, 0];
const pct = (id) => { const p = pr(id); return Math.round(20 * p[0] + 20 * p[1] + 20 * p[2] + .4 * p[3]); };
const passed = (id) => pr(id)[3] >= 70;
const isOpen = (k, n) => n === 1 || passed(`${k}-${n - 1}`) || !!st.opened[`${k}-${n}`] || pct(`${k}-${n}`) > 0;
const total = (k) => { const l = list(k); return Math.round(l.reduce((a, _, i) => a + pct(`${k}-${i + 1}`), 0) / l.length); };
function current(k) { const n = list(k).length; for (let i = 1; i <= n; i++) if (!passed(`${k}-${i}`) && isOpen(k, i)) return i; for (let i = 1; i <= n; i++) if (!passed(`${k}-${i}`)) return i; return n; }
function place(k, n) { let a = 0; for (let i = 0; i < TRACKS[k].sec.length; i++) { const l = TRACKS[k].sec[i][1].length; if (n <= a + l) return {si: i, first: a + 1, name: TRACKS[k].sec[i][0]}; a += l; } }
function setP(id, i, v) { const p = [...pr(id)]; p[i] = Math.max(p[i], v); st.prog[id] = p; save(); }
const nextStep = (id) => { const p = pr(id); return p[0] < 1 ? ['dars', 'Tushuntirish'] : p[1] < 1 ? ['misol', 'Yechilgan misollar'] : p[2] < 1 ? ['mashq', 'Mashq'] : ['test', 'Mavzu testi']; };

/* ---------- umumiy qismlar ---------- */
const btn = (h, t, c = '', i = '') => `<a class="btn ${c}" href="#${h}">${i ? ic(i) : ''}${t}</a>`;
const bar = (p) => `<div class="bar" role="img" aria-label="${p}%"><i style="width:${p}%"></i></div>`;
const slot = (i, t, d, c = '') => `<div class="slot ${c}">${ic(i)}<div><b>${t}</b><span class="s">${d}</span></div></div>`;
const crumb = (a) => `<nav class="crumb" aria-label="Yo'l">${a.map((x) => x[1] ? `<a href="#${x[1]}">${x[0]}</a>` : `<span>${x[0]}</span>`).join('<span aria-hidden="true">›</span>')}</nav>`;
const page = (h) => `<div class="w pg">${h}</div>`;
const MENU = [['yol', "O'quv yo'li"], ['imtihonlar', 'Imtihonlar'], ['kurslar', 'Kurslar'], ['attestatsiya', 'Attestatsiya'], ['markaz', 'Markaz haqida']];
function shell(r) {
  $('#top').innerHTML = `<div class="demo"><div class="w"><span>Ko'rsatuv: ichidagi ma'lumotlar namuna</span><a href="#reja">Hamma sahifalar</a></div></div>
  <div class="hd"><div class="w"><a class="logo" href="#bosh"><i>E</i>ELNUR EDU</a>
  <nav aria-label="Asosiy menyu">${MENU.map(([h, t]) => `<a href="#${h}" ${r === h || (h === 'yol' && TRACKS[r]) ? 'aria-current="page"' : ''}>${t}</a>`).join('')}</nav>
  <div class="r">${st.user ? `<a class="me" href="#kabinet"><i class="av" style="font-style:normal">${esc(st.user.ini)}</i><span>${esc(st.user.name)}</span></a>` : btn('kirish', 'Kirish', 'sm', 'user')}
  <button id="burger" aria-label="Menyu" aria-expanded="false">${ic('menu')}</button></div></div></div>`;
  $('#burger').onclick = (e) => { const o = $('.hd').classList.toggle('open'); e.currentTarget.setAttribute('aria-expanded', o); };
  $('#foot').innerHTML = `<div class="w"><div><a class="logo" href="#bosh" style="color:#fff"><i>E</i>ELNUR EDU</a><p>O'quv markazi va onlayn tayyorgarlik.</p></div>
  <div><b>O'rganish</b>${Object.keys(TRACKS).map((k) => `<a href="#${k}">${TRACKS[k].name}</a>`).join('')}</div>
  <div><b>Markaz</b><a href="#kurslar">Kurslar</a><a href="#ariza">Kursga yozilish</a><a href="#markaz">Manzil va aloqa</a><a href="#sertifikat">Sertifikatni tekshirish</a></div>
  <div><b>Muhim</b><a href="#namuna">5 ta namuna savol</a><a href="#maxfiylik">Maxfiylik</a><a href="#reja">Hamma sahifalar</a></div></div>`;
}
function ask(t, d, acts) {
  dlg.innerHTML = `<h3 id="dlgt">${t}</h3><p style="margin:10px 0 20px">${d}</p><div class="gr" style="gap:10px">${acts.map((a, i) => `<button class="btn ${a[2] || ''}" data-i="${i}">${a[0]}</button>`).join('')}</div>`;
  dlg.querySelectorAll('button').forEach((b) => b.onclick = () => { dlg.close(); acts[+b.dataset.i][1]?.(); });
  dlg.showModal();
}
const go = (h) => { if (location.hash === '#' + h) route(); else location.hash = h; };
function need(h) { if (st.user) return true; st.back = h; save(); location.replace('#kirish'); return false; }

/* ---------- bosh sahifa ---------- */
const HERO = (() => {
  const P = [[70, 392], [168, 352], [262, 372], [350, 296], [430, 226], [520, 118]], L = ['Dars', 'Misol', 'Mashq', 'Test'];
  let g = ''; for (let x = 0; x <= 600; x += 40) g += `M${x} 0V470`; for (let y = 30; y <= 470; y += 40) g += `M0 ${y}H600`;
  const curve = 'M70 392C105 372 130 352 168 352S225 384 262 372S320 330 350 296S395 252 430 226S500 170 520 118';
  return `<svg class="art" viewBox="0 0 600 470" role="img" aria-label="Grafik bo'ylab ko'tarilgan o'quv yo'li">
  <path d="${g}" stroke="#ffffff14" stroke-width="1.5"/><path d="M34 0V436H600" fill="none" stroke="#ffffff66" stroke-width="3"/>
  <path d="${curve}V436H70Z" fill="#E9A23B" opacity=".13"/><path class="ln" pathLength="1" d="${curve}" fill="none" stroke="#E9A23B" stroke-width="9" stroke-linecap="round"/>
  ${P.slice(0, 5).map(([x, y], i) => `<g><path d="M${x} ${y + 34}V436" stroke="#ffffff3d" stroke-width="2" stroke-dasharray="3 7"/><circle cx="${x}" cy="${y}" r="${i === 4 ? 35 : 28}" fill="${i < 3 ? '#F8F4EA' : i === 4 ? '#E9A23B' : '#F8F4EA'}" stroke="#0E2A47" stroke-width="7"/><text x="${x}" y="${y + (i === 4 ? 10 : 8)}" text-anchor="middle" style="font:700 ${i === 4 ? 29 : 23}px Fraunces,Georgia,serif" fill="#0E2A47">${i + 1}</text></g>`).join('')}
  <g transform="translate(520 118)"><path d="M0 0V-92" stroke="#F8F4EA" stroke-width="7" stroke-linecap="round"/><path d="M4 -90H74L56 -66L74 -42H4Z" fill="#E9A23B"/><circle r="9" fill="#F8F4EA"/></g>
  <g transform="translate(52 40)"><rect width="236" height="190" rx="22" fill="#FFFDF8"/><text x="24" y="42" style="font:600 18px Fraunces,Georgia,serif" fill="#0E2A47">Har mavzuda 4 qadam</text>
  ${L.map((t, i) => `<g transform="translate(24 ${72 + i * 29})"><circle cx="9" cy="-5" r="10" fill="${i < 2 ? '#1F6B4A' : i === 2 ? '#E9A23B' : '#EDE5D6'}"/>${i < 2 ? '<path d="M4.500 -5l3.500 3.500 6-7" fill="none" stroke="#fff" stroke-width="2.500" stroke-linecap="round" stroke-linejoin="round"/>' : ''}<text x="32" y="1" style="font:600 17px Inter,sans-serif" fill="#0E2A47">${t}</text><text x="188" y="1" text-anchor="end" style="font:500 16px Inter,sans-serif" fill="#55657A">${i === 3 ? 40 : 20}%</text></g>`).join('')}</g></svg>`;
})();
const subCard = (k) => { const t = TRACKS[k], p = st.user ? total(k) : 0;
  return `<a class="sub ${k}" href="#${k}">${MOTIF[k]}<h3>${t.name}</h3><p>${t.sub}</p><span class="big">${p ? p + '%' : list(k).length + ' mavzu'}</span><span class="btn sm">${p ? 'Davom etish' : "Yo'lni ko'rish"}${ic('arrow')}</span></a>`; };
const examRow = (e) => `<div class="li" style="flex-wrap:wrap"><div class="x" style="min-width:210px"><b>${e.name}</b><small>${e.when} · ${e.n} savol, ${e.min} daqiqa</small></div><b class="nw">${e.price}</b>${st.exam === e.id ? '<span class="tag k">Yozilgansiz</span>' : `<button class="btn o sm" data-exam="${e.id}">Yozilish</button>`}</div>`;
const V = {};
V.bosh = () => `<section class="hero"><div class="w"><div><h1>Imtihonga qadam-qadam tayyorlaning</h1><p>Matematika, fizika va biologiya mavzulari tartib bilan. Bir mavzuni tushunasiz, keyin keyingisi ochiladi.</p>
  <div class="row">${btn('yol', "Yo'lni boshlash", 'g', 'play')}${btn('namuna', "5 ta savolni sinab ko'rish", 't')}</div></div>${HERO}</div></section>
  <section class="w band"><div class="row sb" style="margin-bottom:22px"><h2>Yo'lingizni tanlang</h2><button class="lk" data-go="daraja">Darajamni aniqlash</button></div><div class="gr g2">${Object.keys(TRACKS).map(subCard).join('')}</div></section>
  <section style="background:var(--soft)"><div class="w band"><h2 style="margin-bottom:30px">Bir mavzu qanday o'tadi</h2><div class="steps">${[['book', 'Dars', "Qisqa tushuntirish, video va PDF."], ['list', 'Yechilgan misol', "Har qadami alohida yozilgan."], ['target', 'Mashq', "10 savol. Xato bo'lsa, sababi darrov chiqadi."], ['file', 'Mavzu testi', "10 savol. 70% dan o'tsangiz, keyingi mavzu ochiladi."]].map((x) => `<div><div class="ic">${ic(x[0])}</div><h3>${x[1]}</h3><p class="m" style="margin-top:6px">${x[2]}</p></div>`).join('')}</div></div></section>
  <section class="w band side"><div><div class="row sb" style="margin-bottom:16px"><h2>Yaqin imtihonlar</h2><a class="lk" href="#imtihonlar">Hammasi</a></div><div class="card">${EXAMS.map(examRow).join('')}</div></div>
  <div class="card n st0"><h3>Markazda o'qimoqchimisiz?</h3><p class="m">Ariza qoldiring, administrator o'zi bog'lanadi.</p>${btn('ariza', 'Kursga yozilish', 'g full')}</div></section>`;

/* ---------- yo'l ---------- */
V.yol = () => page(`<h1>Qaysi yo'ldan boshlaysiz?</h1><p class="m" style="margin:10px 0 26px">Har fan oddiydan murakkabga qarab boradi.</p><div class="gr g2">${Object.keys(TRACKS).map(subCard).join('')}</div>
  <div class="card row" style="margin-top:18px">${ic('target')}<div style="flex:1;min-width:220px"><b>Qayerdan boshlashni bilmaysizmi?</b><div class="m s">8 ta savol sizga mos mavzuni ko'rsatadi</div></div>${btn('daraja', 'Darajamni aniqlash', 'o')}</div>
  <h2 style="margin:clamp(40px,5vw,64px) 0 8px">Ish rejasi</h2><p class="m" style="margin-bottom:22px">Haftasiga bitta mavzu, uch kun 30 daqiqadan. Kenglik haftalar sonini bildiradi. Tezroq o'tgan kutmaydi.</p>
  <div class="gantt">${Object.entries(TRACKS).map(([k, t]) => { let a = 1; return `<div><h3>${t.name}</h3><span class="m s">${list(k).length} hafta</span></div><div class="t">${t.sec.map(([n, l], i) => { const h = `<a href="#${k}" style="grid-column:${a}/span ${l.length};background:${i % 2 ? t.alt : t.color};${t.dark ? 'color:#0E2A47' : ''}">${n}<small>${l.length > 1 ? l.length + ' mavzu' : '1'}</small></a>`; a += l.length; return h; }).join('')}</div>`; }).join('')}</div>`);

function todayCard(k) { const n = current(k), id = `${k}-${n}`, s = nextStep(id), l = list(k), p = pr(id);
  return `<div class="card n"><span class="m s">Bugungi qadam</span><h3 style="margin:6px 0">${esc(l[n - 1])}</h3><p class="m" style="margin-bottom:16px">${s[0] === 'mashq' && p[2] ? `Mashqda ${Math.round(10 - p[2] * 10)} ta savol qoldi, keyin mavzu testi.` : 'Keyingi ish: ' + s[1].toLowerCase() + '.'}</p>${btn(id, st.user && total(k) ? 'Davom etish' : 'Boshlash', 'g full', 'play')}</div>`; }
const WEEK = [10, 0, 20, 0, 10, 10, 0], DAYS = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya'];
const weekCard = () => `<div class="card"><div class="row sb"><b>Bu hafta</b><a class="lk s" href="#tahlil">Tahlil</a></div><div style="display:grid;grid-template-columns:repeat(7,1fr);gap:6px;text-align:center" class="s">${WEEK.map((x, i) => `<div><div style="height:34px;border-radius:9px;display:grid;place-items:center;background:${x ? 'var(--ok)' : 'var(--soft)'};color:var(--card)">${x ? ic('check') : ''}</div>${DAYS[i]}</div>`).join('')}</div></div>`;
function vMap(k) {
  const t = TRACKS[k], p = total(k), weak = list(k).map((x, i) => [x, `${k}-${i + 1}`]).filter(([, id]) => passed(id) && pr(id)[3] <= 80).slice(0, 2);
  return page(`${crumb([["O'quv yo'li", 'yol'], [t.name]])}<div class="row sb" style="margin:6px 0 20px"><div><h1 style="font-size:clamp(29px,3.6vw,42px)">${t.name}</h1><p class="m">${t.sub}</p></div><div class="row" style="flex:0 1 260px"><div style="flex:1">${bar(p)}</div><b class="f" style="font-size:27px">${p}%</b></div></div>
  <div class="side"><div id="maps" data-k="${k}"></div><aside class="gr">${todayCard(k)}${st.user ? weekCard() : `<div class="card"><b>Natija saqlansin desangiz</b><p class="m s" style="margin:6px 0 14px">Telegram orqali kiring. Parol kerak emas.</p>${btn('kirish', 'Kirish', 'o full')}</div>`}
  ${weak.length ? `<div class="card"><b>Qaytarish kerak</b><div style="margin-top:14px">${weak.map(([x, id]) => `<div class="li"><div class="x"><b>${esc(x)}</b><small>testda ${pr(id)[3]}%</small></div><a class="btn o sm" href="#${id}-mashq">Mashq</a></div>`).join('')}</div></div>` : ''}</aside></div>`);
}
function drawMaps() {
  const box = $('#maps'); if (!box) return; const k = box.dataset.k, W = box.clientWidth - 2; let first = 1;
  box.innerHTML = TRACKS[k].sec.map(([name, l], si) => {
    const cur = current(k), state = l.map((_, i) => { const n = first + i, id = `${k}-${n}`; return {pct: pct(id), cls: passed(id) ? 'd' : n === cur ? 'a' : ''}; });
    state.sec = st.user ? st.secs[`${k}-${si + 1}`] : null;
    const all = state.every((s) => s.cls === 'd'), h = `<section class="sec"><header><h3>${si + 1}. ${name}</h3><span>${all ? 'tugadi' : state.some((s) => s.cls === 'a') ? 'hozir shu yerdasiz' : l.length + ' mavzu'}</span></header>${drawSection(k, si, first, l, W, state)}</section>`;
    first += l.length; return h; }).join('');
}

/* ---------- mavzu ---------- */
function vTopic(k, n) {
  const id = `${k}-${n}`, l = list(k), pl = place(k, n), p = pr(id), C = CONTENT[id], nx = nextStep(id);
  const rows = [['dars', 'Tushuntirish', C ? `${C.lesson.length} ekran, video va PDF` : 'Matn, video va PDF', 'book', p[0]], ['misol', 'Yechilgan misollar', C ? `${C.examples.length} misol, har qadami bilan` : 'Qadamlari yozilgan misollar', 'list', p[1]],
    ['mashq', 'Mashq', p[2] && p[2] < 1 ? `10 savoldan ${Math.round(p[2] * 10)} tasi bajarildi` : '10 savol, izohi darrov chiqadi', 'target', p[2]], ['test', 'Mavzu testi', p[3] ? `Eng yaxshi natija ${p[3]}%` : "10 savol, o'tish chegarasi 70%", 'file', p[3] >= 70 ? 1 : p[3] / 100]];
  return page(`${crumb([[TRACKS[k].name, k], [`${pl.si + 1}-bo'lim, ${pl.name}`, k]])}<div class="row sb" style="margin:4px 0 24px"><h1 style="font-size:clamp(28px,3.6vw,42px)">${n}. ${esc(l[n - 1])}</h1><div class="row"><span class="m s">Mavzu bajarildi</span><b class="f" style="font-size:30px">${pct(id)}%</b></div></div>
  <div class="side"><div>${rows.map(([h, t, d, i, v]) => { const a = nx[0] === h && v < 1; return `<div class="stp ${v >= 1 ? 'd' : a ? 'a' : ''}"><div class="o">${ic(v >= 1 ? 'check' : i)}</div><a class="card ${a ? 'n' : ''}" href="#${id}-${h}"><div><h3>${t}</h3><p class="m s">${d}</p>${a && v ? `<div style="margin-top:10px">${bar(Math.round(v * 100))}</div>` : ''}</div>${a ? `<span class="btn g sm">${v ? 'Davom etish' : 'Boshlash'}</span>` : v >= 1 ? `<b>${h === 'test' ? p[3] + '%' : '100%'}</b>` : ic('arrow')}</a></div>`; }).join('')}
  <div class="row sb" style="margin-top:22px">${n > 1 ? `<a class="lk" href="#${k}-${n - 1}">${ic('back')}Oldingi mavzu</a>` : '<span></span>'}${n < l.length ? `<a class="lk" href="#${k}-${n + 1}" data-topic="${k}-${n + 1}">Keyingi mavzu${ic('arrow')}</a>` : ''}</div></div>
  <aside class="gr">${C ? `<div class="card"><b>Shu mavzuda o'rganasiz</b><ul style="margin:10px 0 0;padding-left:20px">${C.goals.map((x) => `<li style="margin:5px 0">${x}</li>`).join('')}</ul></div>` : slot('book', 'Mavzu rejasi', "O'rganiladigan qoidalar ro'yxati shu yerda turadi")}
  ${mistakes(id) ? `<div class="card y"><b>Mashqdagi xatolaringiz</b><p class="s" style="margin:6px 0 14px">${mistakes(id)} ta savolda xato bor. Testdan oldin qaytaring.</p><a class="btn o sm" href="#${id}-xato">Xatolarni ko'rish</a></div>` : ''}
  <div class="card s"><b>Foiz qanday chiqadi</b><div class="row sb" style="margin-top:8px"><span class="m">Dars, misol, mashq</span><b>20% dan</b></div><div class="row sb"><span class="m">Mavzu testi</span><b>40%</b></div></div></aside></div>`);
}
const mistakes = (id) => { const r = st.user && st.run[id + '-mashq'], C = CONTENT[id]; return r && C ? r.ans.filter((a, i) => a != null && a !== C.practice[i].a).length : 0; };

const runTop = (back, t, i, n) => `<div class="row" style="flex-wrap:nowrap;margin-bottom:12px"><a class="x44" href="#${back}" aria-label="Yopish">${ic('x')}</a><b style="flex:1">${t}</b><span class="m nw">${i} / ${n}</span></div><div class="segs" style="margin-bottom:26px" aria-hidden="true">${Array.from({length: n}, (_, j) => `<i class="${j < i ? 'y' : ''}"></i>`).join('')}</div>`;
const empty = (id, h, t) => { const [k, n] = id.split('-'); return page(`<div class="run">${crumb([[TRACKS[k].name, k], [esc(list(k)[n - 1]), id], [t]])}<h1 style="font-size:clamp(28px,3.4vw,40px);margin:4px 0 20px">${t}</h1><div class="gr">
  ${h === 'dars' ? slot('video', "Video dars o'rni", 'Ustoz videosi shu oynada ochiladi', 'v') + slot('book', "Dars matni o'rni", 'Qoida, chizma va formula, har ekranda bitta fikr') + slot('pdf', "PDF konspekt o'rni", "Ochish va yuklab olish tugmasi bilan")
    : h === 'misol' ? [1, 2, 3].map((i) => slot('list', `${i}-misol o'rni`, 'Shart, qadamlar, javob va tekshiruv')).join('') : slot(h === 'mashq' ? 'target' : 'file', 'Savollar hali yuklanmagan', "Har mavzuga 30 ta savol: 15 oson, 9 o'rta, 6 qiyin")}
  <div class="card y"><b>To'ldirilgani qanday ko'rinadi?</b><p style="margin:6px 0 14px">«Tenglama va sistemalar» mavzusi namuna uchun to'ldirilgan.</p>${btn('m2-6-' + h, "Namunani ko'rish")}</div></div></div>`); };
let step = 0;
function vLesson(id) {
  const C = CONTENT[id]; if (!C) return empty(id, 'dars', 'Tushuntirish'); const n = C.lesson.length; step = Math.min(step, n - 1); const s = C.lesson[step];
  return page(`<div class="run">${runTop(id, 'Tushuntirish', step + 1, n)}<div class="gr"><div><h1 style="font-size:clamp(28px,3.6vw,40px)">${s.h}</h1><p style="margin-top:10px;font-size:18px">${s.p}</p></div>${step === 0 ? slot('video', "Video dars o'rni", 'Ustoz videosi shu oynada ochiladi', 'v') : ''}${s.fig ? `<div class="fig">${s.fig}</div>` : ''}<div class="form">${s.f.map((x) => `<div>${mx(x)}</div>`).join('')}</div><p>${mx(s.n)}</p>${step === n - 1 ? slot('pdf', "PDF konspekt o'rni", 'Mavzu qisqacha, chop etish uchun') : ''}
  <div class="row sb">${step ? '<button class="btn o" data-step="-1">Orqaga</button>' : '<span></span>'}<button class="btn" data-step="1" data-of="${n}" data-end="${id}|0|misol">${step === n - 1 ? 'Tushundim, misollarga' : 'Tushundim, keyingisi'}</button></div></div></div>`);
}
function vExample(id) {
  const C = CONTENT[id]; if (!C) return empty(id, 'misol', 'Yechilgan misollar'); const n = C.examples.length; step = Math.min(step, n - 1); const s = C.examples[step];
  return page(`<div class="run">${runTop(id, 'Yechilgan misol', step + 1, n)}<p class="m">${s.d}</p><p class="f" style="font-size:31px;margin:6px 0 22px;line-height:1.4">${mx(s.q)}</p>${s.st.map((x, i) => `<div class="card ${i === s.st.length - 1 ? 'k' : ''}" style="display:flex;gap:16px;align-items:center;margin-top:12px;padding:16px 18px"><i class="av" style="font-style:normal;${i === s.st.length - 1 ? 'background:var(--ok);color:var(--card)' : 'background:var(--warnb);color:var(--warn)'}">${i + 1}</i><div><span class="m s">${x[0]}</span><div class="f" style="font-size:20px;line-height:1.4">${mx(x[1])}</div></div></div>`).join('')}<p style="margin:18px 0 24px"><b>Tekshiruv:</b> ${mx(s.c)}</p>
  <div class="row sb">${step ? '<button class="btn o" data-step="-1">Orqaga</button>' : '<span></span>'}<button class="btn" data-step="1" data-of="${n}" data-end="${id}|1|mashq">${step === n - 1 ? "O'zim yechib ko'raman" : 'Keyingi misol'}</button></div></div>`);
}

/* ---------- savollar: mashq, test, nazorat, daraja, namuna, imtihon ---------- */
const L4 = 'ABCDE';
let Q = null;
function runQ(o) { // o: key, qs, back, title, live (javob darrov ochiladi), done(ans)
  Q = o; Q.r = st.run[o.key] || {i: 0, ans: []}; if (Q.r.i >= o.qs.length) Q.r = {i: 0, ans: []}; return qHtml();
}
const optHtml = (q, a, open, i) => q.o.map((t, j) => { const c = open ? (j === q.a ? 'k' : j === a ? 'b' : '') : ''; return `<button class="op ${c}" data-op="${j}" aria-pressed="${!open && a === j}" ${open ? 'disabled' : ''}><i>${L4[j]}</i><span>${mx(t)}</span>${open && j === q.a ? ic('check') : open && j === a ? ic('x') : ''}</button>`; }).join('');
const why = (q, a) => `<div class="card ${a === q.a ? 'k' : 'y'}" style="margin-top:16px" role="status"><b>${a === q.a ? "To'g'ri" : "Xato qayerda?"}</b><p style="margin-top:6px">${mx(q.s)}</p></div>`;
function qHtml() {
  const {qs, r, live} = Q, i = r.i, q = qs[i], a = r.ans[i], open = live && a != null, last = i === qs.length - 1;
  return page(`<div class="run">${runTop(Q.back, Q.title, i + 1, qs.length)}${q.fig ? `<div class="fig" style="margin-bottom:18px">${q.fig}</div>` : ''}<p class="q" style="margin-bottom:20px">${mx(q.q)}</p>${optHtml(q, a, open)}${open ? why(q, a) : ''}
  <div class="row sb" style="margin-top:22px">${!live && i ? '<button class="btn o" data-q="-1">Oldingi</button>' : `<span class="m s">${live ? 'Javob tanlang, izohi darrov chiqadi' : 'Yechimlar test oxirida ochiladi'}</span>`}<button class="btn" data-q="1" ${a == null ? 'disabled' : ''}>${last ? (live ? 'Tugatish' : 'Testni topshirish') : 'Keyingi savol'}</button></div></div>`);
}
function keep() { if (Q.nosave) return; st.run[Q.key] = Q.r; save(); }
const score = (qs, ans) => qs.filter((q, i) => ans[i] === q.a).length;
function weakOf(qs, ans) { const m = {}; qs.forEach((q, i) => { if (ans[i] !== q.a) m[q.t] = (m[q.t] || 0) + 1; }); return Object.entries(m).sort((a, b) => b[1] - a[1]); }
const ring = (p, ok) => { const C = 2 * Math.PI * 70, A = (.7 * 360 - 90) * Math.PI / 180; return `<svg class="ring" viewBox="0 0 172 172" role="img" aria-label="${p}%"><circle cx="86" cy="86" r="70" fill="none" stroke="var(--soft)" stroke-width="15"/><circle cx="86" cy="86" r="70" fill="none" stroke="${ok ? 'var(--ok)' : 'var(--gold)'}" stroke-width="15" stroke-linecap="round" stroke-dasharray="${C * p / 100} ${C}" transform="rotate(-90 86 86)"/><path d="M${86 + 58 * Math.cos(A)} ${86 + 58 * Math.sin(A)}L${86 + 82 * Math.cos(A)} ${86 + 82 * Math.sin(A)}" stroke="var(--ink)" stroke-width="4"/><text x="86" y="100" text-anchor="middle">${p}%</text></svg>`; };
const review = (qs, ans) => qs.map((q, i) => `<details class="card" style="margin-top:12px;padding:0"><summary style="padding:16px 20px;cursor:pointer;min-height:56px"><span class="tag ${ans[i] === q.a ? 'k' : 'b'}">${ans[i] === q.a ? "To'g'ri" : 'Xato'}</span> ${i + 1}-savol. ${q.t}</summary><div style="padding:0 20px 20px">${q.fig ? `<div class="fig" style="margin-bottom:14px">${q.fig}</div>` : ''}<p style="margin-bottom:14px">${mx(q.q)}</p>${optHtml(q, ans[i], true)}${why(q, ans[i])}</div></details>`).join('');

function vRun(id, h) {
  const C = CONTENT[id]; if (!C) return empty(id, h, h === 'mashq' ? 'Mashq' : 'Mavzu testi'); if (!need(`${id}-${h}`)) return '';
  return runQ(h === 'mashq' ? {key: id + '-mashq', qs: C.practice, back: id, title: 'Mashq', live: true, each: (r) => setP(id, 2, r.ans.filter((x) => x != null).length / 10), done: () => go(id)}
    : {key: id + '-test', qs: C.test, back: id, title: 'Mavzu testi', done: (r) => { const p = score(C.test, r.ans) * 10; setP(id, 3, p); st.last = {id, p, ans: r.ans}; st.hist.unshift({t: list(id.split('-')[0])[id.split('-')[1] - 1], k: 'Mavzu testi', p}); delete st.run[id + '-test']; save(); go(id + '-natija'); }});
}
function vResult(id) {
  const C = CONTENT[id], r = st.last; if (!C || !r || r.id !== id) { location.replace('#' + id); return ''; }
  const [k, n0] = id.split('-'), n = +n0, l = list(k), ok = r.p >= 70, w = weakOf(C.test, r.ans), g = r.p / 10, nx = n < l.length;
  return page(`<div class="run c">${ring(r.p, ok)}<h1 style="font-size:36px;margin-top:20px">${ok ? 'Mavzu tugadi' : `Yana ${7 - g} ta savol kerak edi`}</h1><p class="m" style="margin:8px auto 24px">10 savoldan ${g} tasi to'g'ri. O'tish chegarasi 70%.</p>
  ${ok && nx ? `<div class="card k" style="margin-bottom:16px"><b>${n + 1}-mavzu ochildi: ${esc(l[n])}</b></div>` : ''}${w.length ? `<div class="card" style="text-align:left"><b>${ok ? 'Shu joylarda xato bor' : 'Avval shuni qaytaring'}</b><div style="margin-top:14px">${w.map(([t, c]) => `<div class="li"><div class="x"><b>${t}</b><small>${c} ta xato</small></div><a class="btn o sm" href="#${id}-dars">Qaytarish</a></div>`).join('')}</div></div>` : ''}
  <div class="gr" style="margin:20px auto 0;gap:10px;max-width:420px">${ok ? (nx ? `<a class="btn" href="#${k}-${n + 1}">Keyingi mavzuga o'tish</a>` : btn(k, 'Xaritaga qaytish')) : `<a class="btn" href="#${id}-test">Yangi savollar bilan qayta test</a>${nx ? `<button class="btn o" data-force="${k}-${n + 1}">Baribir keyingi mavzuni ochish</button>` : ''}`}</div><p class="note" style="margin:14px auto 0">Natija faqat o'zingizga ko'rinadi.${ok ? '' : " Namunada qayta testda ham shu savollar chiqadi."}</p></div>
  <div class="run" style="margin-top:40px"><h2>Savollar yechimi</h2>${review(C.test, r.ans)}</div>`);
}
function vMist(id) { const C = CONTENT[id], r = st.run[id + '-mashq']; if (!C || !r) { location.replace('#' + id); return ''; } const b = C.practice.map((q, i) => [q, r.ans[i]]).filter(([q, a]) => a != null && a !== q.a);
  return page(`<div class="run">${crumb([[TRACKS[id.split('-')[0]].name, id.split('-')[0]], ['Mavzu', id], ['Xatolar']])}<h1 style="margin:4px 0 8px">Mashqdagi xatolar</h1>${review(b.map((x) => x[0]), b.map((x) => x[1]))}<div style="margin-top:20px">${btn(id + '-mashq', 'Mashqni davom ettirish')}</div></div>`); }
const place0 = (k, si) => TRACKS[k].sec.slice(0, si - 1).reduce((a, x) => a + x[1].length, 1);
function vSec(k, si) {
  const [name, l] = TRACKS[k].sec[si - 1] || []; if (!name) return V.yol(); const has = k === 'm2' && si === 2, qs = [...PRACTICE, ...TEST];
  return page(`<div class="run">${crumb([[TRACKS[k].name, k], ["Bo'lim nazorati"]])}<h1 style="margin:4px 0 12px">${si}-bo'lim nazorati: ${name}</h1><p class="m">20 ta aralash savol, bo'limning hamma mavzusidan.</p><div class="card" style="margin:22px 0">${l.map((t, i) => `<div class="li"><b class="x">${esc(t)}</b><span class="m">${pct(`${k}-${place0(k, si) + i}`)}%</span></div>`).join('')}</div>
  ${has ? `<div class="row">${btn(`${k}-nazorat-${si}-test`, 'Nazoratni boshlash', '', 'play')}</div><p class="note" style="margin-top:12px">Namunada savollar «Tenglama va sistemalar» mavzusidan olingan.</p>` : slot('flag', 'Savollar hali yuklanmagan', "Mavzular to'ldirilgach, nazorat ulardan o'zi yig'iladi") + `<div style="margin-top:16px">${btn('m2-nazorat-2', "Namunani ko'rish", 'o')}</div>`}</div>`);
}
const simple = (key, qs, back, title, live, fin) => runQ({key, qs, back, title, live, done: (r) => { st.last = {id: key, ans: r.ans}; delete st.run[key]; save(); fin(r); go(key + '-natija'); }});
function vDone(key, qs, title, extra) { const r = st.last; if (!r || r.id !== key) { location.replace('#' + key); return ''; } const g = score(qs, r.ans), p = Math.round(100 * g / qs.length);
  return page(`<div class="run c">${ring(p, p >= 70)}<h1 style="font-size:36px;margin:20px 0 6px">${title}</h1><p class="m" style="margin:0 auto 22px">${qs.length} savoldan ${g} tasi to'g'ri.</p>${extra(r, p)}</div><div class="run" style="margin-top:36px"><h2>Savollar yechimi</h2>${review(qs, r.ans)}</div>`); }
const SAMPLE = [PRACTICE[0], LEVEL[2], PRACTICE[3], LEVEL[7], EXAM[0]];
V.namuna = () => runQ({key: 'namuna', qs: SAMPLE, back: 'bosh', title: '5 ta namuna savol', live: true, done: (r) => { st.last = {id: 'namuna', ans: r.ans}; delete st.run.namuna; save(); go('namuna-natija'); }});
V['namuna-natija'] = () => vDone('namuna', SAMPLE, 'Namuna tugadi', () => `<div class="card n"><h3>To'liq yo'lda har mavzu shunday tushuntiriladi</h3><p class="m" style="margin:8px auto 16px">Kirsangiz, natijangiz saqlanadi.</p>${btn('daraja', 'Darajamni aniqlash', 'g')}</div>`);
V.daraja = () => page(`<div class="run"><h1>Darajamni aniqlash</h1><p class="m" style="margin:10px 0 24px;font-size:18px">8 ta savol. Oxirida qaysi mavzudan boshlash kerakligini aytamiz.</p><div class="gr g2">${Object.keys(TRACKS).map((k) => `<a class="card row sb" style="text-decoration:none" href="#${k === 'm2' ? 'daraja-m2' : 'daraja-' + k}"><b>${TRACKS[k].name}</b>${k === 'm2' ? ic('arrow') : '<span class="tag">Savollar yuklanadi</span>'}</a>`).join('')}</div></div>`);
V['daraja-m1'] = V['daraja-fz'] = V['daraja-bi'] = () => page(`<div class="run"><h1 style="margin-bottom:20px">Darajamni aniqlash</h1>${slot('target', 'Savollar hali yuklanmagan', "Bu fan savollari yuklangach, test o'zi yig'iladi")}<div style="margin-top:16px">${btn('daraja-m2', 'Matematika 2 namunasi', 'o')}</div></div>`);
V['daraja-m2'] = () => simple('daraja-m2', LEVEL, 'daraja', 'Darajamni aniqlash: Matematika 2', false, () => {});
V['daraja-m2-natija'] = () => vDone('daraja-m2', LEVEL, 'Sizga mos joy topildi', (r) => { const l = list('m2'), i = LEVEL.findIndex((q, j) => r.ans[j] !== q.a), t = i < 0 ? null : LEVEL[i].t, n = i < 0 ? 9 : l.indexOf(t) + 1;
  return `<div class="card n"><span class="m">Shu mavzudan boshlang</span><h3 style="margin:6px 0 16px;font-size:26px">${n}. ${esc(l[n - 1])}</h3><button class="btn g" data-force="m2-${n}">Mavzuni ochish</button></div>`; });

/* ---------- tahlil ---------- */
V.tahlil = () => need('tahlil') ? page(`<h1>Haftalik tahlil</h1><p class="m" style="margin:8px 0 24px">Har yakshanba shu tahlil botda ham keladi.</p><div class="side"><div class="gr"><div class="card n"><div class="big3"><div><b>1</b><span class="m">mavzu</span></div><div><b>50</b><span class="m">savol</span></div><div><b>78%</b><span class="m">to'g'ri</span></div></div></div>
  <div class="card"><b>Kunlar bo'yicha savollar</b><div class="cols" style="margin-top:12px">${WEEK.map((x, i) => `<div class="${x ? '' : 'z'}">${x || ''}<i style="height:${x * 6}px"></i>${DAYS[i]}</div>`).join('')}</div></div></div>
  <aside class="gr"><div class="card k"><b>Kuchli tomoningiz</b><p style="margin-top:6px">Kvadrat tenglama, 10 dan 9</p></div><div class="card y"><b>Qaytarish kerak</b><p style="margin:6px 0 14px">Ikki noma'lumli sistema, 10 dan 6</p>${btn('m2-6-mashq', 'Mashq', 'o sm')}</div><div class="card"><b>Kelasi hafta</b><p class="m" style="margin-top:6px">7-mavzu, Tengsizliklar va 2-bo'lim nazorati</p></div></aside></div>`) : '';

/* ---------- imtihonlar ---------- */
V.imtihonlar = () => page(`<h1>Imtihonlar</h1><p class="m" style="margin:10px 0 24px">Vaqti belgilangan, haqiqiy sharoitdagi sinovlar.</p><div class="side"><div class="card">${EXAMS.map(examRow).join('')}</div><aside class="gr"><div class="card n"><h3>Kutmasdan test ishlang</h3><p class="m" style="margin:8px 0 16px">Mashq arxivi va to'liq variant.</p>${btn('imtihon-test', 'Test ekranini ochish', 'g full')}</div>
  <div class="card"><b>Imtihon kuni</b><p class="m s" style="margin-top:6px">1 soat oldin va boshlanganda bot eslatadi. Telefonda boshlab, kompyuterda davom ettirsa bo'ladi.</p></div></aside></div><p class="note" style="margin-top:14px">Sana va narxlar namuna. Haqiqiylari botdagi e'lon qilingan imtihonlardan olinadi.</p>`);
let tick = 0;
function vExam() {
  if (!need('imtihon-test')) return '';
  const r = st.run.exam || (st.run.exam = {i: 0, ans: [], fl: {}, end: Date.now() + 150 * 6e4}); save(); Q = {key: 'exam', qs: EXAM, r, exam: true}; const q = EXAM[r.i], a = r.ans[r.i], n = r.ans.filter((x) => x != null).length;
  return `<div class="exh"><div class="w tl"><b>Matematika, namuna variant</b><span class="clock" role="timer">${ic('clock')}<span id="clk"></span></span><button class="btn g sm" data-finish>Yakunlash</button></div></div>
  <div class="w pg side" style="padding-top:26px"><div><div class="row sb" style="margin-bottom:14px"><span class="m">${q.t}</span><button class="btn o sm" data-flag aria-pressed="${!!r.fl[r.i]}">${ic('flag')}${r.fl[r.i] ? 'Belgilangan' : 'Keyin qaytaman'}</button></div><p class="q"><b>${r.i + 1}.</b> ${mx(q.q)}</p>${q.fig ? `<div class="fig" style="margin-top:18px">${q.fig}</div>` : ''}</div>
  <aside><b>Javobingiz</b><div style="margin:12px 0 16px">${optHtml(q, a, false)}</div><div class="gr" style="grid-template-columns:1fr 1fr;gap:10px"><button class="btn o" data-ex="${r.i - 1}" ${r.i ? '' : 'disabled'}>Oldingi</button><button class="btn" data-ex="${r.i + 1}" ${r.i < EXAM.length - 1 ? '' : 'disabled'}>Keyingi</button></div>
  <div class="row sb" style="margin:22px 0 10px"><b>Savollar</b><span class="m s">${n} / ${EXAM.length} belgilandi</span></div><div class="map">${EXAM.map((_, i) => `<button data-ex="${i}" class="${r.fl[i] ? 'z' : r.ans[i] != null ? 'y' : ''} ${i === r.i ? 'on' : ''}" aria-label="${i + 1}-savol">${i + 1}</button>`).join('')}</div><p class="note" style="margin-top:12px">Namunada 10 savol. Haqiqiy variantda 45 ta.</p></aside></div>`;
}
function clock() { const e = $('#clk'), r = st.run.exam; if (!e || !r) return; const s = Math.max(0, Math.round((r.end - Date.now()) / 1000)); e.textContent = `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; if (!s) endExam(); }
function endExam() { const r = st.run.exam; st.last = {id: 'imtihon-test', ans: r.ans}; st.hist.unshift({t: 'Matematika, namuna variant', k: 'Imtihon', p: Math.round(100 * score(EXAM, r.ans) / EXAM.length)}); delete st.run.exam; save(); go('imtihon-natija'); }
V['imtihon-test'] = vExam;
V['imtihon-natija'] = () => vDone('imtihon-test', EXAM, 'Imtihon yakunlandi', (r) => { const w = weakOf(EXAM, r.ans).slice(0, 3); return `<div class="map" style="margin-bottom:18px">${EXAM.map((q, i) => `<button class="${r.ans[i] === q.a ? 'k' : r.ans[i] == null ? '' : 'b'}" disabled aria-label="${i + 1}-savol">${i + 1}</button>`).join('')}</div><div class="card" style="text-align:left"><b>Ball va daraja</b><p class="m" style="margin-top:6px">To'liq 45 savolli variantda taxminiy ball va daraja shu yerda chiqadi. Rasmiy natijani faqat davlat imtihoni beradi.</p>${w.length ? `<div style="margin-top:16px">${w.map(([t, c]) => `<div class="li"><div class="x"><b>${esc(t)}</b><small>${c} ta xato</small></div><a class="btn o sm" href="#m2">Yo'lda o'rganish</a></div>`).join('')}</div>` : ''}</div>`; });

/* ---------- markaz sahifalari ---------- */
const COURSES = ['Matematika', 'Fizika', 'Biologiya', 'Ingliz tili'];
V.kurslar = () => page(`<h1>Kurslar</h1><p class="m" style="margin:10px 0 24px">Markazda guruhda o'qish uchun. Darajangiz avval sinov bilan aniqlanadi.</p><div class="gr g2">${COURSES.map((c) => `<div class="card st0"><h3 style="font-size:25px">${c}</h3><div class="slot s" style="padding:14px 16px">Kimga, dars kunlari va narxi shu yerda</div><a class="btn o" href="#ariza" data-fan="${c}">Shu kursga yozilish</a></div>`).join('')}</div>`);
let F = {fan: ''};
V.ariza = () => st.lead ? page(`<div class="run c"><div class="card k" style="padding:40px 24px"><h1 style="font-size:34px">Ariza to'ldirildi</h1><p style="margin:10px auto 0">Ko'rsatuvda ariza hech qayerga ketmaydi. Sayt ulanganda u botdagi «Arizalar» ro'yxatiga tushadi va administratorga xabar boradi.</p></div><div style="margin-top:20px"><button class="btn o" data-newlead>Yana bitta ariza</button></div></div>`)
  : page(`<div class="run" style="max-width:560px"><h1>Kursga yozilish</h1><p class="m" style="margin:10px 0 24px">Administrator siz bilan bog'lanadi.</p><form id="lead" class="gr" novalidate><label class="fl">O'quvchining ism-familiyasi<input type="text" id="f-name" autocomplete="name" value="${esc(F.name || '')}"></label><div><b style="font-size:15px">Fan</b><div class="row" style="gap:8px;margin-top:8px">${COURSES.map((c) => `<button type="button" class="pill" data-pick="${c}" aria-pressed="${F.fan === c}">${c}</button>`).join('')}</div></div>
  <label class="fl">Telefon<input type="tel" id="f-tel" inputmode="tel" autocomplete="tel" placeholder="+998" value="${esc(F.tel || '')}"></label><label class="ck"><input type="checkbox" id="f-ok" ${F.ok ? 'checked' : ''}><span>Ma'lumotim faqat ariza uchun ishlatilishiga roziman. <a href="#maxfiylik">Maxfiylik</a></span></label><div class="err" id="f-err" role="alert"></div><button class="btn g">Ariza yuborish</button></form></div>`);
V.attestatsiya = () => page(`<div class="hero" style="border-radius:26px"><div class="w" style="grid-template-columns:minmax(0,1fr);padding-inline:clamp(22px,4vw,48px)"><div><h1>Attestatsiyaga tayyorgarlik</h1><p>O'qituvchilar uchun. Toifangizni tanlaysiz, sinovdan o'tasiz, qaysi mavzuda ball yo'qolayotganini ko'rasiz.</p><div class="row">${btn('imtihonlar', "Sinovlarni ko'rish", 'g')}${btn('kirish', 'Kabinetga kirish', 't')}</div></div></div></div>
  <div class="gr g3" style="margin-top:22px">${[['target', "Maqsad toifa", "Toifa tanlanadi, har natija shunga solishtiriladi."], ['file', 'Sinov imtihoni', "Vaqti va savollar soni haqiqiy imtihonga yaqin."], ['lock', 'Faqat sizga', "Reyting yo'q, natijani boshqa hech kim ko'rmaydi."]].map((x) => `<div class="card st0" style="--g:10px">${ic(x[0])}<h3>${x[1]}</h3><p class="m">${x[2]}</p></div>`).join('')}</div><h2 style="margin:44px 0 18px">Fanlar</h2>${slot('book', "Fanlar ro'yxati yuklanadi", "Qaysi fanlardan attestatsiya sinovi borligi shu yerda chiqadi")}`);
V.markaz = () => page(`<h1>Markaz haqida</h1><div class="side" style="margin-top:24px"><div class="gr">${slot('camera', "Markaz rasmi o'rni", 'Bino yoki dars jarayoni', 'v')}${slot('book', 'Markaz haqida matn', "2-3 gap: kimlar uchun, nima bilan farq qiladi")}<h2 style="margin-top:20px">Ustozlar</h2><div class="gr g3">${[1, 2, 3].map(() => slot('user', 'Ustoz', 'Rasm, ism, fan')).join('')}</div></div><aside class="gr"><div class="card"><h3 style="margin-bottom:16px">Aloqa</h3>${[['pin', 'Manzil va xarita'], ['phone', 'Telefon'], ['clock', 'Ish vaqti'], ['send', 'Telegram kanal']].map((x) => `<div class="li">${ic(x[0])}<div class="x"><b>${x[1]}</b><small>kiritiladi</small></div></div>`).join('')}</div>${btn('ariza', 'Kursga yozilish', 'g full')}${btn('sertifikat', 'Sertifikatni tekshirish', 'o full')}</aside></div>`);
V.sertifikat = () => page(`<h1>Sertifikatni tekshirish</h1><p class="m" style="margin:10px 0 24px">QR kod skanerlansa, shu sahifa o'zi ochiladi. Kirish talab qilinmaydi.</p><div class="gr g2" style="align-items:center;gap:28px"><div class="cert"><b>ELNUR EDU</b><h3 style="margin:14px 0">Sertifikat</h3><div class="f">Jasmina Tosheva</div><p style="margin:10px auto 0">Matematika, B daraja</p><p class="s" style="margin:18px auto 0">Namuna</p></div>
  <div><div class="card k row"><span>${ic('shield')}</span><b>Sertifikat haqiqiy</b></div><div style="margin:18px 0">${[['Egasi', 'Jasmina Tosheva'], ['Imtihon', 'Matematika, 10-yanvar 2027'], ['Daraja', 'B'], ['Bergan', 'ELNUR EDU']].map((x) => `<div class="li"><span class="m" style="width:96px">${x[0]}</span><b>${x[1]}</b></div>`).join('')}</div><p class="note">Bu markaz sinov imtihonining sertifikati, davlat sertifikati emas.</p></div></div>
  <div class="card n row sb" style="margin-top:28px"><div><h3>Siz ham darajangizni bilib oling</h3><p class="m">5 ta savol, ro'yxatdan o'tmasdan</p></div>${btn('namuna', "Sinab ko'rish", 'g')}</div>`);
V.maxfiylik = () => page(`<div class="run"><h1>Maxfiylik</h1><div class="st0" style="margin-top:22px;--g:22px">${[["Nima saqlanadi", "Ism, telefon raqam, maqsad va test natijalari. Boshqa hech narsa so'ralmaydi."], ["Kim ko'radi", "Natijangizni faqat o'zingiz ko'rasiz. Kimgadir yuborish faqat sizning tugmangiz bilan bo'ladi."], ["Kirish", "Parol yo'q. Kirishni Telegramdagi botda o'zingiz tasdiqlaysiz."], ["O'chirish", "Profil sahifasida yoki botda /ochir buyrug'i bilan ma'lumotingizni o'chirasiz."]].map((x) => `<div><h3>${x[0]}</h3><p style="margin-top:6px">${x[1]}</p></div>`).join('')}</div><p class="note" style="margin-top:26px">Bu qisqa bayon. Ochilishdan oldin rasmiy matn tekshirib qo'yiladi.</p></div>`);

/* ---------- kirish va kabinet ---------- */
let lg = 0;
V.kirish = () => { if (st.user) { location.replace('#kabinet'); return ''; }
  return page(`<div class="run" style="max-width:480px">${lg === 0 ? `<div class="card c" style="padding:36px 26px"><h1 style="font-size:32px">Kabinetga kirish</h1><p class="m" style="margin:10px auto 24px">Parol va SMS kerak emas. Botda bitta tugma bosasiz.</p><button class="btn full" data-lg="1">${ic('send')}Telegram orqali kirish</button><p class="note" style="margin:16px auto 0">Kirish bilan <a href="#maxfiylik">maxfiylik</a> shartlariga rozilik bildirasiz.</p></div>`
    : lg === 1 ? `<div class="card c" style="padding:36px 26px"><h1 style="font-size:28px">Botda shu raqamni tanlang</h1><div class="f" style="font-size:72px;margin:18px 0">47</div><p class="m" style="margin:0 auto 22px">Raqam mos kelsa, kirgan odam o'zingiz ekaningiz aniq bo'ladi.</p><div class="card" style="text-align:left;background:var(--soft)"><b>ELNUR EDU bot</b><p class="s" style="margin:4px 0 12px">Saytdagi raqam qaysi?</p><div class="gr" style="grid-template-columns:repeat(3,1fr);gap:8px">${[12, 47, 83].map((x) => `<button class="btn o sm" data-num="${x}">${x}</button>`).join('')}</div><div class="err" id="lge" role="alert"></div></div></div>`
    : `<h1 style="font-size:32px">Maqsadingiz qaysi?</h1><p class="m" style="margin:8px 0 20px">Har natija shu maqsadga solishtiriladi.</p><div>${['Prezident va ixtisoslashtirilgan maktab', 'Milliy sertifikat', 'Attestatsiya (o\'qituvchi)', "Shunchaki o'rganaman"].map((x, i) => `<button class="op" data-goal="${i}"><span>${x}</span>${ic('arrow')}</button>`).join('')}</div>`}</div>`); };
const TABS = [['kabinet', 'Asosiy'], ['natijalar', 'Natijalarim'], ['sertifikatlar', 'Sertifikatlar'], ['yozma', 'Yozma ish'], ['profil', 'Profil']];
const cab = (h, b) => need(h) ? page(`<nav class="tabs" aria-label="Kabinet">${TABS.map(([k, t]) => `<a class="pill" href="#${k}" ${k === h ? 'aria-current="page"' : ''}>${t}</a>`).join('')}</nav>${b()}`) : '';
V.kabinet = () => cab('kabinet', () => { const ks = Object.keys(TRACKS).filter((k) => total(k)), k = ks.sort((a, b) => total(b) - total(a))[0] || 'm2'; return `<h1 style="margin:18px 0 22px">Salom, ${esc(st.user.name.split(' ')[0])}</h1><div class="side"><div class="gr">${todayCard(k)}
  <div class="card"><h3 style="margin-bottom:16px">Yo'llarim</h3>${(ks.length ? ks : [k]).map((x) => `<div class="li"><div class="x"><div class="row sb" style="margin-bottom:8px"><b>${TRACKS[x].name}</b><span>${total(x)}%</span></div>${bar(total(x))}</div><a class="btn o sm" href="#${x}">Xarita</a></div>`).join('')}<div class="li"><span class="x m">Yana bir fan qo'shish</span><a class="lk" href="#yol">Tanlash</a></div></div></div>
  <aside class="gr">${weekCard()}<div class="card"><b>Yaqin imtihon</b><p style="margin:8px 0 2px;font-weight:600">${(EXAMS.find((e) => e.id === st.exam) || EXAMS[0]).name}</p><p class="m s" style="margin-bottom:14px">${(EXAMS.find((e) => e.id === st.exam) || EXAMS[0]).when}</p>${st.exam ? '<span class="tag k">Yozilgansiz</span>' : btn('imtihonlar', 'Yozilish', 'o sm')}</div></aside></div>`; });
V.natijalar = () => cab('natijalar', () => `<h1 style="margin:18px 0 22px">Natijalarim</h1><div class="card">${[...st.hist, {t: 'Trigonometriya', k: 'Mavzu testi', p: 80}, {t: '1. Ifodalar', k: "Bo'lim nazorati", p: 85}, {t: 'Logarifm', k: 'Mavzu testi', p: 90}].map((x) => `<div class="li"><div class="x"><b>${esc(x.t)}</b><small>${x.k}</small></div><div style="width:28%">${bar(x.p)}</div><b class="f" style="font-size:21px;width:58px;text-align:right">${x.p}%</b></div>`).join('')}</div><div class="row" style="margin-top:16px">${btn('tahlil', 'Haftalik tahlil', 'o', 'chart')}</div>`);
V.sertifikatlar = () => cab('sertifikatlar', () => `<h1 style="margin:18px 0 22px">Sertifikatlar</h1>${slot('award', "Hali sertifikat yo'q", "Imtihonda daraja olsangiz, sertifikat shu yerda va botda chiqadi")}<div style="margin-top:16px">${btn('sertifikat', "Sertifikat namunasini ko'rish", 'o')}</div>`);
V.yozma = () => cab('yozma', () => `<div class="row" style="margin:18px 0 6px"><h1>Yozma ish</h1><span class="tag y">Keyingi bosqich</span></div><p class="m" style="margin-bottom:22px">Yechimni yozasiz yoki daftarni rasmga olasiz, tekshiruv har qadamga ball beradi.</p><div class="gr g2"><div class="card"><p style="font-size:18px">Tenglamani yeching:</p><p class="f" style="font-size:23px;margin:6px 0 16px">log₂(x − 1) + log₂(x + 1) = 3</p><div class="f" style="font-size:20px;line-height:2;border-top:1px solid var(--line);padding-top:12px">log₂((x − 1)(x + 1)) = 3<br>x² − 1 = 8<br>x² = 9<br>Javob: −3 va 3</div></div>
  <div class="card"><div class="row sb"><b>Tekshiruv natijasi</b><span class="tag y">Taxminiy</span></div><div class="f" style="font-size:42px;margin:8px 0">3 <span class="m" style="font:500 16px Inter,sans-serif;letter-spacing:0">4 balldan</span></div>${[["Logarifmlarni qo'shish", 1], ['Tenglamani soddalashtirish', 1], ['Ildizlarni topish', 1], ['Aniqlanish sohasini tekshirish', 0]].map((x) => `<div class="li"><span style="color:var(--${x[1] ? 'ok' : 'bad'})">${ic(x[1] ? 'check' : 'x')}</span><span class="x">${x[0]}</span><b>${x[1]}/1</b></div>`).join('')}<div class="card y" style="margin-top:16px;padding:16px">Logarifm ostidagi ifoda musbat bo'lishi kerak: x > 1. Shuning uchun x = −3 yaramaydi. Javob: x = 3.</div></div></div>`);
V.profil = () => cab('profil', () => `<h1 style="margin:18px 0 22px">Profil</h1><div class="run" style="margin:0"><div class="card">${[['Ism', st.user.name], ['Maqsad', st.user.goal], ['Kirish', 'Telegram orqali']].map((x) => `<div class="li"><span class="m" style="width:100px">${x[0]}</span><b class="x">${esc(x[1])}</b></div>`).join('')}<label class="li ck" style="align-items:center"><span class="x">Haftalik tahlil botda kelsin</span><input type="checkbox" id="p-week" ${st.noweek ? '' : 'checked'}></label></div><div class="row" style="margin-top:18px"><button class="btn o" data-out>Chiqish</button><button class="lk" data-wipe style="color:var(--bad)">Ma'lumotlarimni o'chirish</button></div></div>`);

/* ---------- hamma sahifalar (faqat ko'rsatuvda) ---------- */
V.reja = () => { const g = (t, d, a) => `<section><h2 style="font-size:25px">${t}</h2><p class="m" style="margin:6px 0 14px">${d}</p><div class="card">${a.map(([h, n, w]) => `<div class="li"><div class="x"><a href="#${h}" style="font-weight:600">${n}</a><small>${w}</small></div>${ic('arrow')}</div>`).join('')}</div></section>`;
  return page(`<h1>Hamma sahifalar</h1><p class="m" style="margin:10px 0 28px">Har biri ochiladi. Ostida keyin nima bilan to'ldirilishi yozilgan.</p><div class="gr g2" style="gap:32px 24px;align-items:start">
  ${g("O'quv yo'li", '4 yo\'l, 62 mavzu', [['yol', "Fan tanlash va ish rejasi", "Kerak: ustozlarning ish rejasi"], ['m1', 'Matematika 1 xaritasi', '13 mavzu'], ['m2', 'Matematika 2 xaritasi', '17 mavzu'], ['fz', 'Fizika xaritasi', '17 mavzu'], ['bi', 'Biologiya xaritasi', '15 mavzu'], ['m2-6', "To'ldirilgan mavzu", 'Tenglama va sistemalar'], ['m2-7', "Hali bo'sh mavzu", 'Yuklashdan oldingi ko\'rinish']])}
  ${g('Bitta mavzu ichi', "Boshidan oxirigacha yurib ko'ring", [['m2-6-dars', 'Tushuntirish', 'Kerak: matn, video, PDF'], ['m2-6-misol', 'Yechilgan misollar', 'Kerak: har mavzuga 3-5 misol'], ['m2-6-mashq', 'Mashq', "Kerak: savollar banki, mavzuga 30 ta"], ['m2-6-test', 'Mavzu testi va natija', "Shu bankdan o'zi yig'iladi"], ['m2-nazorat-2', "Bo'lim nazorati", "Shu bankdan o'zi yig'iladi"], ['daraja', 'Darajamni aniqlash', "Shu bankdan o'zi yig'iladi"]])}
  ${g('Ochiq sahifalar', 'Kirmasdan ko\'rinadi', [['bosh', 'Bosh sahifa', 'Kerak: logotip'], ['namuna', '5 ta namuna savol', 'Bankdan tanlanadi'], ['imtihonlar', 'Imtihonlar', "Botdagi e'lonlardan olinadi"], ['kurslar', 'Kurslar', 'Kerak: jadval, narx'], ['ariza', 'Kursga yozilish', 'Botdagi arizalarga tushadi'], ['attestatsiya', 'Attestatsiya', "Kerak: fanlar ro'yxati"], ['markaz', 'Markaz haqida', 'Kerak: manzil, telefon, rasm, ustozlar'], ['sertifikat', 'Sertifikatni tekshirish', 'Botdagi sertifikatlardan olinadi'], ['maxfiylik', 'Maxfiylik', 'Kerak: rasmiy matn']])}
  ${g("O'quvchi kabineti", 'Kirgandan keyin', [['kirish', 'Kirish', 'Bot orqali tasdiqlash'], ['kabinet', 'Asosiy', "O'zi to'ladi"], ['imtihon-test', 'Imtihon ekrani', 'Taymer va savollar xaritasi'], ['natijalar', 'Natijalarim', "O'zi to'ladi"], ['tahlil', 'Haftalik tahlil', "O'zi to'ladi"], ['sertifikatlar', 'Sertifikatlar', "O'zi to'ladi"], ['yozma', 'Yozma ish tekshiruvi', 'Keyingi bosqich'], ['profil', 'Profil', "O'zi to'ladi"]])}</div><div style="margin-top:26px"><button class="btn o" data-reset>Ko'rsatuvni boshidan boshlash</button></div>`); };

/* ---------- yo'naltirish ---------- */
function resolve(h) {
  let m;
  if (V[h]) return V[h]();
  if (TRACKS[h]) return vMap(h);
  if ((m = h.match(/^(m1|m2|fz|bi)-nazorat-(\d)(-test|-test-natija)?$/))) { const [, k, s, t] = m, key = `${k}-nazorat-${s}-test`, qs = [...PRACTICE, ...TEST];
    if (!t || k !== 'm2' || s !== '2') return vSec(k, +s); if (t === '-test') return need(h) ? simple(key, qs, `${k}-nazorat-${s}`, "Bo'lim nazorati", false, (r) => { st.secs[`${k}-${s}`] = score(qs, r.ans) * 5; st.hist.unshift({t: '2. Tenglamalar', k: "Bo'lim nazorati", p: score(qs, r.ans) * 5}); save(); }) : '';
    return vDone(key, qs, "Bo'lim nazorati tugadi", () => btn(k, 'Xaritaga qaytish')); }
  if ((m = h.match(/^(m1|m2|fz|bi)-(\d+)(?:-(dars|misol|mashq|test|natija|xato))?$/)) && +m[2] >= 1 && +m[2] <= list(m[1]).length) { const id = `${m[1]}-${m[2]}`;
    return !m[3] ? vTopic(m[1], +m[2]) : m[3] === 'dars' ? vLesson(id) : m[3] === 'misol' ? vExample(id) : m[3] === 'natija' ? vResult(id) : m[3] === 'xato' ? vMist(id) : vRun(id, m[3]); }
  return page(`<div class="run c"><h1>Sahifa topilmadi</h1><div style="margin-top:20px">${btn('bosh', 'Bosh sahifa')}</div></div>`);
}
let prev = null;
function route() {
  const h = location.hash.slice(1) || 'bosh'; if (h !== prev) step = 0; Q = null; clearInterval(tick);
  const html = resolve(h); if (!html) return; const same = h === prev; prev = h; shell(h.split('-')[0]); view.innerHTML = html;
  drawMaps(); if ($('#clk')) { clock(); tick = setInterval(clock, 1000); }
  if (!same) { scrollTo(0, 0); view.focus({preventScroll: true}); }
}
const redo = () => { const y = scrollY; route(); scrollTo(0, y); };
document.addEventListener('click', (e) => {
  const t = e.target.closest('button,a'); if (!t) return; const d = t.dataset;
  if (d.topic) { const [k, n] = d.topic.split('-'); if (!isOpen(k, +n)) { e.preventDefault(); const c = current(k); return ask(`Avval ${c}-mavzu`, `«${esc(list(k)[c - 1])}» testidan 70% olsangiz, navbatdagi mavzular ochiladi.`, [[`${c}-mavzuga o'tish`, () => go(`${k}-${c}`)], ['Baribir shu mavzuni ochish', () => { st.opened[d.topic] = 1; save(); go(d.topic); }, 'o']]); } return; }
  if (d.go) return go(d.go);
  if (d.fan) { F.fan = d.fan; return; }
  if (d.force) { st.opened[d.force] = 1; save(); return go(d.force); }
  if (d.step) { const n = step + +d.step; if (n >= +d.of) { const [id, i, nx] = d.end.split('|'); if (st.user) setP(id, +i, 1); return go(`${id}-${nx}`); } step = Math.max(0, n); route(); return scrollTo(0, 0); }
  if (d.op != null && Q) { const j = +d.op; Q.r.ans[Q.r.i] = j; keep(); if (Q.live) Q.each?.(Q.r); if (Q.exam) return redo(); const y = scrollY; view.innerHTML = qHtml(); scrollTo(0, y); view.querySelector('[data-q="1"]')?.focus({preventScroll: true}); return; }
  if (d.q && Q) { const n = Q.r.i + +d.q; if (n >= Q.qs.length) { const f = Q; f.r.i = n; keep(); return f.done(f.r); } Q.r.i = n; keep(); view.innerHTML = qHtml(); return scrollTo(0, 0); }
  if (d.ex != null && Q) { Q.r.i = +d.ex; keep(); return redo(); }
  if ('flag' in d && Q) { Q.r.fl[Q.r.i] = !Q.r.fl[Q.r.i]; keep(); return redo(); }
  if ('finish' in d) { const n = EXAM.length - Q.r.ans.filter((x) => x != null).length; return ask('Yakunlaysizmi?', n ? `${n} ta savol belgilanmagan.` : 'Hamma savol belgilangan.', [['Yakunlash', endExam], ['Davom etish', null, 'o']]); }
  if (d.exam) { if (!need('imtihonlar')) return; const x = EXAMS.find((y) => y.id === +d.exam); return ask(x.name, `${x.when}. ${x.n} savol, ${x.min} daqiqa. Narxi: ${x.price}.`, [['Yozilish', () => { st.exam = x.id; save(); redo(); }], ['Bekor qilish', null, 'o']]); }
  if (d.lg) { lg = +d.lg; return route(); }
  if (d.num) { if (d.num === '47') { lg = 2; return route(); } $('#lge').textContent = "Raqam mos kelmadi, saytdagi raqamni tanlang."; return; }
  if (d.goal) { st.user = {name: 'Jasmina T.', ini: 'JT', goal: t.textContent.trim()}; const b = st.back || 'kabinet'; st.back = ''; lg = 0; save(); return location.replace('#' + b); }
  if (d.pick) { grab(); F.fan = d.pick; return redo(); }
  if ('newlead' in d) { st.lead = 0; F = {fan: ''}; save(); return route(); }
  if ('out' in d) { st.user = null; save(); return go('bosh'); }
  if ('wipe' in d || 'reset' in d) return ask("O'chirilsinmi?", "Shu brauzerdagi namuna natijalar o'chadi.", [["O'chirish", () => { st = structuredClone(START); save(); go('bosh'); }], ['Bekor qilish', null, 'o']]);
});
function grab() { F.name = $('#f-name')?.value; F.tel = $('#f-tel')?.value; F.ok = $('#f-ok')?.checked; }
document.addEventListener('submit', (e) => { e.preventDefault(); grab(); const tel = (F.tel || '').replace(/\D/g, '');
  const er = (F.name || '').trim().split(/\s+/).length < 2 ? "Ism va familiyani to'liq yozing." : !F.fan ? 'Fanni tanlang.' : !/^(998)?\d{9}$/.test(tel) ? "Telefonni +998 90 123 45 67 ko'rinishida yozing." : !F.ok ? 'Rozilik belgisini qo\'ying.' : '';
  if (er) { $('#f-err').textContent = er; return; } F = {fan: ''}; st.lead = 1; save(); route(); scrollTo(0, 0); });
document.addEventListener('change', (e) => { if (e.target.id === 'p-week') { st.noweek = !e.target.checked; save(); } });
addEventListener('hashchange', route);
let rw = 0; addEventListener('resize', () => { if ($('#maps') && innerWidth !== rw) { rw = innerWidth; drawMaps(); } });
route();
