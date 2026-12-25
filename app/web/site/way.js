/* Kirish yo'li: fan → nima uchun kerak → daraja → qayerdan boshlash → bitta tavsiya. Keyingi kirishda «Bugun» sahifasi davom ettiradi.
   Fan va maqsadlar serverdan keladi (app/logic/way.py): platformada bor narsagina chiqadi. site.js dan keyin yuklanadi. */

/* ---------- Telegram ichida: imtihon kabineti (/o/c) ham shu imzo bilan ochiladi ---------- */
const TG = () => tmp.get('tg');
const cabUrl = (tab) => TG() ? `/o/c?tab=${tab}${INFO?.bot ? '&b=' + encodeURIComponent(INFO.bot.split('/').pop()) : ''}#${TG()}` : '';
const botUrl = (p) => INFO?.bot ? `${INFO.bot}?start=${p}` : '';

/* ---------- yo'l ---------- */
const FAN = {Matematika: ['chart', 'Algebra va geometriya'], Fizika: ['bulb', 'Qonunlar va masalalar'], Biologiya: ['book', 'Mavzular va testlar']};
const WHYS = {noldan: ['flag', "Noldan o'rganish", 'Mavzularni boshidan, tartib bilan'], milliy: ['award', 'Milliy sertifikat', 'Imtihonga tayyorlanaman'], attest: ['shield', 'Attestatsiya', "O'qituvchilar uchun"],
  prezident: ['target', 'Prezident maktabi', 'Kirish imtihoniga tayyorlanaman'], sinov: ['file', "O'zimni sinab ko'rish", 'Sinov imtihoni va natija tahlili']};
const PATHN = {m2: ['chart', 'Algebra', 'Sonlar, tenglamalar, funksiyalar'], gm: ['target', 'Geometriya', 'Shakllar, yuza va hajm'], m1: ['flag', 'Matematika 1', 'Kichik sinflar uchun'], mix: ['list', 'Ikkalasi navbat bilan', "To'liq tayyorgarlik"]};
const KIM = {kichik: ['user', "5–8-sinf o'quvchisi", 'Mavzularni mustahkamlash', 'noldan'], katta: ['user', "9–11-sinf o'quvchisi", 'Sertifikatga tayyorlov', 'milliy'], bitirgan: ['target', 'Maktabni bitirganman', 'Imtihonga tayyorlanyapman', 'milliy'],
  ustoz: ['shield', "O'qituvchiman", 'Attestatsiyaga tayyorlov', 'attest'], bola: ['users', 'Farzandim uchun', "Unga mos yo'lni topamiz", 'noldan']};
const readyN = (k) => (TRACKS[k]?.topics || []).filter((t) => t.lesson || t.x).length;
const offer = (f) => st.ways.find((x) => x.f === f);
const mixOf = (f) => offer(f).k.filter((k) => k !== 'm1');
// hozir qaysi yo'l: «navbat bilan» tanlansa, kamroq mavzusi o'tilgani
const doneN = (k) => list(k).filter((_, i) => passed(`${k}-${i + 1}`)).length;
const wayTrack = (w) => !w ? '' : w.k !== 'mix' ? w.k : mixOf(w.f).sort((a, b) => doneN(a) - doneN(b))[0] || '';
const bigTest = (k) => k && (TRACKS[k].exams.length || TRACKS[k].topics.filter((t) => t.q).length >= 5);
// darajasi bor odam tayyor mavzuda avval testdan boshlaydi: bilsa, vaqt yo'qotmaydi
function wayStep(id, w) { const p = pr(id), m = meta(id); return ['asos', 'yaxshi'].includes(w?.lvl) && m.x && !p[3] && !p[0] ? STEPS[1] : nextStep(id); }
const DO = {dars: 'Darsni boshlash', test: 'Testni boshlash', mashq: 'Vazifani boshlash'};

/* ---------- savollar ---------- */
let W = null;
const wStart = () => { const w = st.user.way; return {i: 0, end: false, ...(w ? {f: w.f, why: w.why, lvl: w.lvl, k: w.k} : {})}; };
function wSteps() {
  const s = ['f', 'why'], o = W.f && offer(W.f), ks = o?.k.filter((k) => W.why === 'prezident' ? k === 'm1' : k !== 'm1') || [];
  if (W.help) s.push('kim'); if (!W.why || ['milliy', 'attest', 'prezident'].includes(W.why)) s.push('lvl');
  if (W.why !== 'sinov' && (!o || ks.length > 1)) s.push('k'); return s;
}
const wOp = (key, val, i, t, d, o = {}) => `<button class="wo ${W[key] === val ? 'on' : ''} ${o.soft ? 'soft' : ''}" data-w="${key}" data-v="${esc(val)}" aria-pressed="${W[key] === val}"><span class="oi">${ic(i)}</span><span class="x"><b>${esc(t)}</b><small>${esc(d)}</small></span>${o.tag ? `<em>${o.tag}</em>` : W[key] === val ? `<span class="ck">${ic('check')}</span>` : ''}</button>`;
function wTop(n, all) { return `<div class="wt"><button class="x44" data-wback aria-label="Orqaga">${ic(n || st.user.way ? 'back' : 'x')}</button><div class="segs" style="flex:1" aria-hidden="true">${Array.from({length: all}, (_, i) => `<i class="${i <= n ? 'y' : ''}"></i>`).join('')}</div><span class="m s">${n + 1}/${all}</span></div>`; }
const ASK = {
  f: () => [`Qaysi fan kerak?`, 'Bittasini tanlang. Keyin o\'zgartirsa bo\'ladi.', st.ways.map((x) => wOp('f', x.f, FAN[x.f]?.[0] || 'book', x.f, FAN[x.f]?.[1] || 'Sinov imtihonlari')).join('') + (st.nofan.length ? `<p class="m" style="margin:16px 4px 0">Boshqa fan kerakmi? <a href="#boshqafan">Yozib qoldiring</a>, qo'shilganda xabar beramiz.</p>` : '')],
  why: () => [`${esc(W.f)} sizga nima uchun kerak?`, "Shunga qarab yo'l tuzamiz.", offer(W.f).why.map((w) => wOp('why', w, ...WHYS[w])).join('') + (offer(W.f).why.length > 1 ? wOp('help', '1', 'bulb', 'Bilmayman, yordam bering', 'Yana bitta savol bilan topamiz', {soft: 1}) : '')],
  kim: () => ['Qaysi biri sizga mos?', "Shunga qarab yo'lni o'zimiz taklif qilamiz.", Object.entries(KIM).filter(([k]) => k !== 'ustoz' || offer(W.f).why.includes('attest')).map(([k, x]) => wOp('kim', k, x[0], x[1], x[2])).join('')],
  lvl: () => ['Hozir darajangiz qanday?', 'Rostini ayting: shunga qarab boshlaymiz.', wOp('lvl', '0', 'flag', '0 dan boshlayman', "Ko'p narsani bilmayman yoki unutganman") + wOp('lvl', 'asos', 'list', 'Asosini bilaman', 'Oddiy misollarni yechaman') + wOp('lvl', 'yaxshi', 'chart', 'Yaxshi bilaman', 'Qiyin savollarda adashaman')
    + (offer(W.f).k.some((k) => TRACKS[k].level) ? wOp('lvl', 'test', 'target', 'Aniq bilmayman', '10 ta savol bilan aniqlaymiz', {soft: 1}) : '')],
  k: () => { const ks = mixOf(W.f); return ['Nimadan boshlaymiz?', "Birinchisini tavsiya qilamiz.", ks.map((k, i) => wOp('k', k, PATHN[k][0], PATHN[k][1], `${PATHN[k][2]}. ${readyN(k)} ta mavzu tayyor`, i ? {} : {tag: 'Tavsiya'})).join('') + (ks.length > 1 ? wOp('k', 'mix', ...PATHN.mix) : '')]; }};
V.boshla = () => { if (!need('boshla')) return '';
  if (!st.ways.length) return page(`<div class="wz">${slot('clock', 'Darslar tayyorlanmoqda', "Tayyor bo'lishi bilan shu yerda chiqadi")}<div style="margin-top:16px">${btn('men', 'Markaz va kurslar', 'o full')}</div></div>`);
  W ||= wStart(); if (W.f && !offer(W.f)) W = {i: 0}; if (W.end) return wResult();
  const s = wSteps(); W.i = Math.min(W.i, s.length - 1); const [t, d, ops] = ASK[s[W.i]]();
  return page(`<div class="wz">${wTop(W.i, s.length)}<h1>${t}</h1><p class="m">${d}</p><div class="wos">${ops}</div></div>`); };
async function wPick(key, v) {
  if (key === 'f' && W.f !== v) W = {i: 0, f: v};
  if (key === 'help') { W.help = 1; W.why = ''; W.kim = ''; }
  else if (key === 'why') { W.help = 0; W.why = v; if (!['milliy', 'attest', 'prezident'].includes(v)) W.lvl = ''; }
  else if (key === 'kim') { const o = offer(W.f).why; W.kim = v; W.why = o.includes(KIM[v][3]) ? KIM[v][3] : o[0]; if (W.why === 'noldan') W.lvl = ''; }
  else W[key] = v;
  const s = wSteps(); if (W.i < s.length - 1) { W.i++; await route(); return scrollTo(0, 0); }
  const ks = offer(W.f).k; if (W.why === 'sinov') W.k = ''; else if (!s.includes('k')) W.k = W.why === 'prezident' ? 'm1' : ks.filter((k) => k !== 'm1')[0] || ks[0] || '';
  try { const r = await api('way', {f: W.f, why: W.why, lvl: W.lvl || '', k: W.k}); st.user.way = r.way; } catch (e) { return sorry(e); }
  W.end = true; await route(); scrollTo(0, 0);
}
/* ---------- tavsiya ---------- */
const lvlName = {0: '0 dan', asos: 'asosdan', yaxshi: 'yuqori daraja', test: 'darajani aniqlash'};
const wayName = (w) => w.k && w.f === 'Matematika' ? (w.k === 'mix' ? 'Algebra va geometriya' : PATHN[w.k][1]) : '';
function wResult() {
  const w = st.user.way, k = wayTrack(w), n = k && current(k), id = `${k}-${n}`, m = k && meta(id), has = m && (m.lesson || m.x), nm = (x) => esc(x.replace(/ \(\d+-qism\).*/, (y) => y));
  let head = w.lvl === '0' ? `${esc(w.f)}, 0 dan` : esc(w.f), href, cta, rows, why;
  if (w.why === 'sinov') { const t = mixOf(w.f).find((x) => bigTest(x)); href = t ? 'variant' : 'imtihonlar'; cta = "Imtihonlarni ko'rish";
    rows = [['Imtihonni tanlaysiz', 'Vaqti belgilangan yoki istalgan paytda'], ['Savollarni yechasiz', 'Yechimlar oxirida ochiladi'], ["Natijani ko'rasiz", "Qaysi mavzuda xato borligi ko'rinadi"]]; why = "Siz bilimingizni sinab ko'rmoqchisiz. Natijadan keyin qaysi mavzuni o'rganish kerakligi ko'rinadi."; }
  else if (w.lvl === 'test' && (TRACKS[k].level || mixOf(w.f).some((x) => TRACKS[x].level))) { href = 'daraja-' + (TRACKS[k].level ? k : mixOf(w.f).find((x) => TRACKS[x].level)); cta = 'Darajamni aniqlash';
    rows = [['10 ta savol', 'Osondan qiyinga'], ['Mos mavzu topiladi', "Qayerdan boshlash kerakligi chiqadi"], ['Darsdan boshlaysiz', "Dars, test va vazifa"]]; why = 'Darajangizni aniq bilmaysiz, shuning uchun avval qisqa test.'; }
  else if (!has) { href = 'yolim'; cta = "Yo'lni ko'rish"; rows = [['Yangi mavzu', "Tayyor bo'lganda «Bugun» sahifasida chiqadi"]]; why = "Tayyor mavzularni o'tib bo'lgansiz. Yangilari tez orada qo'shiladi."; }
  else { const s = wayStep(id, w), nx = TRACKS[k].topics[n], sec = place(k, n).si, big = w.lvl === 'yaxshi' && bigTest(k);
    href = big ? `variant-${k}` : `${id}-${s[0]}`; cta = big ? 'Sinov imtihonidan boshlash' : s[0] === 'dars' ? (doneN(k) || n > 1 ? 'Darsni boshlash' : 'Birinchi darsni boshlash') : DO[s[0]];
    rows = [big && ['Sinov imtihoni', "Zaif mavzularingiz ko'rinadi"], [nm(m.t), [m.lesson && 'Dars', m.x && `${m.x} savollik test`, m.v && 'vazifa'].filter(Boolean).join(', ')], nx && [nm(nx.t), nx.lesson || nx.x ? 'Testdan 70% olsangiz ochiladi' : 'Tez orada'], !big && [`Bo'lim nazorati`, TRACKS[k].nz[sec] ? `${TRACKS[k].nz[sec]} savol: qayerda xato borligi ko'rinadi` : "Bo'lim mavzulari tugagach ochiladi"]].filter(Boolean).slice(0, 3);
    why = big ? "Siz yaxshi bilasiz: sinov imtihoni qaysi mavzuni qaytarish kerakligini ko'rsatadi." : s[0] === 'test' && !pr(id)[3] ? 'Siz asosini bilasiz: avval testni ishlang. 70% olsangiz, darsni kutmasdan keyingi mavzuga o\'tasiz.' : pr(id)[0] || doneN(k) ? "Shu yerda to'xtagansiz, davom etamiz." : 'Siz boshidan boshlaysiz, shuning uchun birinchi tayyor mavzu tanlandi.'; }
  return page(`<div class="wz"><section class="wh"><small>Sizga mos yo'l</small><h1>${head}</h1><p>${[WHYS[w.why][1], wayName(w)].filter(Boolean).map(esc).join(' · ')}</p></section><h3>Birinchi ${rows.length > 1 ? rows.length + ' ' : ''}qadam</h3><div class="wr">${rows.map((x, i) => `<div><i class="${i ? '' : 'on'}">${i + 1}</i><span class="x"><b>${x[0]}</b><small>${x[1]}</small></span>${i ? '' : '<em>Hozir</em>'}</div>`).join('')}</div>
  <div class="wy">${ic('bulb')}<span><b>Nega shu:</b> ${why}</span></div>${w.why === 'attest' ? `<p class="m s" style="margin-top:14px">Toifa va kerakli ball hisobi «Imtihon» bo'limida.</p>` : ''}<div class="wf">${btn(href, cta, 'full')}<button class="lk" data-wagain>Boshqa yo'l tanlash</button></div></div>`);
}

/* ---------- hali yo'q fan ---------- */
let WISH = null;
V.boshqafan = () => { if (!need('boshqafan')) return ''; WISH ||= [...st.user.wish]; return page(`<div class="wz"><div class="wt"><a class="x44" href="#boshla" aria-label="Orqaga">${ic('back')}</a></div><div class="c"><span class="wb">${ic('clock')}</span><h1>Qaysi fanni kutyapsiz?</h1><p class="m" style="margin:8px auto 22px">Bu fanlar hali tayyor emas. Tanlaganingiz qo'shilsa, botda xabar beramiz.</p></div>
  <div class="row" style="justify-content:center;gap:10px">${st.nofan.map((f) => `<button class="pill" data-wish="${esc(f)}" aria-pressed="${WISH.includes(f)}">${esc(f)}</button>`).join('')}</div><button class="btn full" style="margin-top:24px" data-wishok ${WISH.length || st.user.wish.length ? '' : 'disabled'}>Tayyor bo'lsa, xabar bering</button>${st.ways.length ? `<h3 style="margin:34px 0 12px">Hozir boshlasa bo'ladi</h3>${st.ways.map((x) => `<button class="wo" data-wfan="${esc(x.f)}"><span class="oi">${ic(FAN[x.f]?.[0] || 'book')}</span><span class="x"><b>${esc(x.f)}</b><small>${esc(FAN[x.f]?.[1] || 'Sinov imtihonlari')}</small></span>${ic('arrow')}</button>`).join('')}` : ''}</div>`); };

/* ---------- bugun ---------- */
const salom = () => { const h = new Date().getHours(); return h < 5 || h >= 22 ? 'Assalomu alaykum' : h < 11 ? 'Xayrli tong' : h < 18 ? 'Xayrli kun' : 'Xayrli kech'; };
function nowCard(w) {
  const k = wayTrack(w), card = (t, h, chips, b) => `<section class="wn"><small>${t}</small><h1>${h}</h1>${chips}${b}</section>`;
  if (w.why === 'sinov' || !k) return card('Sinov', "Bilimingizni sinab ko'ring", '<p>Imtihonni tanlang, natija va tahlil shu yerda yig\'iladi.</p>', btn('imtihonlar', "Imtihonlarni ko'rish", 'g full'));
  const lk = TRACKS[k].level ? k : ''; if (w.lvl === 'test' && lk && !st.hist.some((x) => x.k === 'Darajamni aniqlash')) return card('Birinchi qadam', 'Darajangizni aniqlaymiz', '<p>10 ta savol, keyin mos mavzudan boshlaysiz.</p>', btn('daraja-' + lk, 'Boshlash', 'g full'));
  const ws = waitSec(k); if (ws) return card('Hozir', `${ws}-bo'lim nazorati`, "<p>Bo'lim mavzulari tugadi. 70% olsangiz, keyingi bo'lim ochiladi.</p>", btn(`${k}-nazorat-${ws}`, "Nazoratga o'tish", 'g full'));
  const id = `${k}-${current(k)}`, m = meta(id), p = pr(id);
  if (!m.lesson && !m.x || passed(id)) return card('Hammasi bajarildi', "Tayyor mavzularni o'tib bo'ldingiz", "<p>Yangi mavzu qo'shilganda shu yerda chiqadi.</p>", offer(w.f)?.k.length > 1 ? `<button class="btn g full" data-wagain>Boshqa bo'limni tanlash</button>` : btn('imtihonlar', "Imtihonlarni ko'rish", 'g full'));
  const s = wayStep(id, w), full = {dars: p[0] >= 1, test: p[3] >= 70, mashq: p[2] >= 1}, nm = {dars: 'Dars', test: 'Test', mashq: 'Vazifa'}, on = {dars: m.lesson, test: m.x, mashq: m.v};
  return card(p.some((x) => x) || doneN(k) ? 'Davom etasiz' : 'Shundan boshlaysiz', esc(m.t), `<div class="wp">${STEPS.map(([h]) => `<a href="#${on[h] ? `${id}-${h}` : id}" class="${full[h] ? 'k' : h === s[0] ? 'n' : ''}">${full[h] ? ic('check') : ''}${nm[h]}</a>`).join('')}</div>`, btn(`${id}-${s[0]}`, p[3] && s[0] === 'test' ? 'Testni qayta ishlash' : DO[s[0]], 'g full'));
}
V.bugun = async () => { if (!need('bugun')) return ''; if (!st.user.way) { W = null; location.replace('#boshla'); return ''; }
  const w = st.user.way, k = wayTrack(w), e = (await info()).exams[0], hw = k ? homeworks(k)[0] : '', R = st.review, li = (i, t, d, h) => `<a class="wl" href="#${h}"><span class="oi">${ic(i)}</span><span class="x"><b>${t}</b><small>${d}</small></span>${ic('arrow')}</a>`;
  const next = [R?.topics ? li('clock', 'Takrorlash', `Bugun, ${R.n} ta savol`, 'takror') : R?.next ? `<div class="wl"><span class="oi">${ic('clock')}</span><span class="x"><b>Takrorlash</b><small>${R.next} kuni</small></span></div>` : '', hw && !(current(k) && `${k}-${current(k)}` === hw) ? li('target', 'Uyga vazifa', esc(meta(hw).t), hw + '-mashq') : '',
    e ? li('file', esc(e.t), e.when, 'imtihonlar') : bigTest(k) ? li('file', 'Sinov imtihoni', "Istalgan paytda, vaqtli test", 'variant') : ''].filter(Boolean).join('');
  return page(`<div class="wd"><div class="wg"><div><small class="m">${salom()}</small><b>${esc(st.user.name)}</b></div><button class="wgl" data-wagain aria-label="Maqsadni o'zgartirish">${ic(WHYS[w.why][0])}${esc(WHYS[w.why][1])}</button></div>
  <div class="side"><div>${nowCard(w)}${next ? `<h3 style="margin:26px 0 8px">Keyin</h3>${next}` : ''}</div><aside class="gr">${k ? `<a class="card" href="#yolim" style="text-decoration:none"><div class="row sb"><b>Yo'lingiz</b><span class="m s">${esc(wayName(w) || w.f)}</span></div><div style="margin:12px 0 8px">${bar(total(k))}</div><span class="m s">${list(k).length} mavzudan ${doneN(k)} tasi tugadi</span></a>` : ''}${weekCard()}</aside></div></div>`); };
V.kabinet = () => { location.replace('#bugun'); return ''; };
V.yolim = () => { if (!need('yolim')) return ''; const k = wayTrack(st.user.way); return k ? vMap(k) : V.yol(); };

/* ---------- men ---------- */
V.men = async () => { if (!need('men')) return ''; await info(); const w = st.user.way, c = cabUrl('nur'), li = (i, t, h, ext) => `<a class="wl" href="${h}" ${ext ? 'target="_blank" rel="noopener"' : ''}><span class="oi">${ic(i)}</span><b class="x">${t}</b>${ic('arrow')}</a>`;
  return page(`<div class="wd" style="max-width:620px"><div class="wg"><div><small class="m">Profil</small><b>${esc(st.user.name)}</b></div><i class="av" style="font-style:normal;width:46px;height:46px">${esc(st.user.ini)}</i></div>
  <div class="card"><div class="row sb"><span class="m s">Maqsadim</span><button class="lk" data-wagain>O'zgartirish</button></div>${w ? `<b class="f" style="font-size:21px;display:block">${esc(WHYS[w.why][1])}, ${esc(w.f)}</b><span class="m s">${[wayName(w), lvlName[w.lvl]].filter(Boolean).map(esc).join(' · ')}</span>` : '<b>Hali tanlanmagan</b>'}</div>
  <div class="card wc">${li('chart', 'Natijalarim', '#natijalar')}${li('award', 'Sertifikatlarim', '#sertifikatlar')}${c ? li('users', "Do'stni taklif qilish", c) : ''}${li('pin', 'Markaz haqida', '#markaz')}${li('book', 'Kursga yozilish', '#ariza')}${botUrl('savol') ? li('send', 'Savol berish', botUrl('savol'), 1) : ''}${li('user', "Ma'lumotlarim", '#profil')}${li('file', 'Shartlar', '#shartlar')}</div></div>`); };

/* ---------- pastki menyu va qobiq ---------- */
const APP = [['bugun', 'Bugun', 'play'], ['yolim', "Yo'lim", 'list'], ['imtihonlar', 'Imtihon', 'file'], ['men', 'Men', 'user']];
const appOf = (r) => TRACKS[r] || ['yol', 'yolim', 'daraja'].includes(r) ? 'yolim' : ['imtihonlar', 'variant', 'imtihon', 'attestatsiya'].includes(r) ? 'imtihonlar' : ['bugun', 'takror', 'tahlil'].includes(r) ? 'bugun' : ['bosh', 'boshla', 'boshqafan', 'natija'].includes(r) ? '' : 'men';
function appNav(r) { const n = $('#nav'), on = !!st.user?.terms && !view.querySelector('.segs,.exh,.wz'); document.body.classList.toggle('app', on); n.hidden = !on; n.innerHTML = on ? APP.map(([h, t, i]) => `<a href="#${h}" ${appOf(r) === h ? 'aria-current="page"' : ''}>${ic(i)}<span>${t}</span></a>`).join('') : ''; }

document.addEventListener('click', async (e) => {
  const t = e.target.closest('button'); if (!t) return; const d = t.dataset;
  if (d.w) return wPick(d.w, d.v);
  if ('wback' in d) { if (W?.i) { W.i--; await route(); return scrollTo(0, 0); } W = null; return go(st.user.way ? 'bugun' : 'bosh'); }
  if ('wagain' in d) { W = {...wStart(), help: 0}; return go('boshla'); }
  if (d.wfan) { W = {i: 1, f: d.wfan}; return go('boshla'); }
  if (d.wish) { WISH = WISH.includes(d.wish) ? WISH.filter((x) => x !== d.wish) : [...WISH, d.wish]; return redo(); }
  if ('wishok' in d) { t.disabled = true; try { await api('wish', {list: WISH}); st.user.wish = [...WISH]; ask('Yozib qo\'ydik', WISH.length ? `${WISH.map(esc).join(', ')} qo'shilganda botda xabar beramiz.` : "Endi xabar yuborilmaydi.", [['Yaxshi', () => go('boshla')]]); } catch (x) { sorry(x); } t.disabled = false; }
});
boot();
