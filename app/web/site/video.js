/* Video dars: belgilangan joyda to'xtaydi, savol beradi, javobdan keyin davom etadi. YouTube (rasmiy IFrame API) yoki .mp4. */
const VQ = {}; // kod → javob berilgan savollar (sahifa yangilansa ham saqlanadi)
const vqDone = (code) => VQ[code] ||= new Set((tmp.get('vq-' + code) || '').split(',').filter(Boolean).map(Number));
let ytReady = null;
const loadYT = () => ytReady ||= new Promise((ok, no) => { if (window.YT?.Player) return ok(); window.onYouTubeIframeAPIReady = ok; const s = document.createElement('script'); s.src = 'https://www.youtube.com/iframe_api'; s.onerror = () => { ytReady = null; no(new Error('yt')); }; document.head.append(s); });
const isYT = (v) => /^[\w-]{11}$/.test(v), mmss = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;

function videoHtml(C, vi, code) {
  const V0 = C.videos[vi], v = V0?.v;
  if (!v) return C.tgv ? `<a class="slot v" style="text-decoration:none" href="${esc(C.tgv)}" target="_blank" rel="noopener">${ic('play')}<div><b>Video darsni ko'rish</b><span class="s">Telegram botda ochiladi</span></div></a>` : slot('video', 'Video dars', 'Tez orada', 'v');
  const plain = isYT(v) ? `<iframe src="https://www.youtube-nocookie.com/embed/${v}" title="Video dars" allowfullscreen loading="lazy"></iframe>` : `<video src="${esc(v)}" controls playsinline preload="metadata"></video>`;
  if (!V0.quiz.length) return `<div class="vp"><div class="vb">${plain}</div></div>`;
  return `<div class="vp" id="vp" data-code="${code}" data-v="${vi}"><div class="vb">${isYT(v) ? '<div id="yt"></div>' : plain}</div><div class="vq" aria-live="polite"></div></div><div class="vl row sb"><span class="m s" id="vqn"></span><button class="btn o sm" id="vfs" hidden>To'liq ekran</button></div>`;
}

async function mountVideo(id, C) {
  const box = $('#vp'); if (!box) return;
  const code = box.dataset.code, vi = +box.dataset.v, {v: src, quiz: Z} = C.videos[vi], key = `${code}-${vi}`, done = vqDone(key), panel = box.querySelector('.vq'), seen = pr(id)[0] >= 1, live = () => box.isConnected;
  let P = null, cur = -1, timer = 0;
  const left = () => Z.map((_, i) => i).filter((i) => !done.has(i));
  const bar = () => { const n = left().length, b = $('#vnext'); $('#vqn').textContent = n ? `Videoda ${Z.length} ta savol bor, ${Z.length - n} tasiga javob berildi` : 'Videodagi hamma savolga javob berdingiz'; if (b && !seen) { b.disabled = n > 0; b.textContent = n ? `Avval videodagi ${n} ta savolga javob bering` : b.dataset.t; } };
  const close = () => { cur = -1; box.classList.remove('ask'); panel.innerHTML = ''; };
  function ask1(i) { // savol oynasi video o'rnida chiqadi
    if (cur === i) return; cur = i; P?.pause(); const q = Z[i], bad = new Set(); let res = null, busy = false; box.classList.add('ask');
    const draw = () => { panel.innerHTML = `<p class="m s">${ic('clock')} ${mmss(q.t)}, ${i + 1}-savol</p><p class="q" style="margin:8px 0 16px">${mx(q.q)}</p>${q.o.map((t, j) => { const c = res && j === res.a ? 'k' : bad.has(j) ? 'b' : ''; return `<button class="op ${c}" data-vq="${j}" ${res || bad.has(j) ? 'disabled' : ''}><i>${L4[j]}</i><span>${mx(t)}</span>${c === 'k' ? ic('check') : c ? ic('x') : ''}</button>`; }).join('')}
      ${res ? `<div class="card ${res.right ? 'k' : 'y'}" style="margin:14px 0" role="status"><b>${res.right ? "To'g'ri" : "To'g'ri javobni ko'ring"}</b>${res.s ? `<div class="sol" style="margin-top:6px">${solHtml(res.s)}</div>` : ''}</div><button class="btn" data-vgo>${P ? 'Videoni davom ettirish' : left().length ? 'Keyingi savol' : 'Davom etish'}</button>`
        : bad.size ? `<div class="row sb" style="margin-top:14px"><b role="status">Bu emas. Yana bir o'ylab ko'ring.</b>${P ? '<button class="btn o sm" data-vback>Shu joyini qayta ko\'rish</button>' : ''}</div>` : ''}`; };
    draw();
    panel.onclick = async (e) => { const b = e.target.closest('button'); if (!b) return; e.stopPropagation(); const d = b.dataset;
      if (d.vq != null && !res && !busy) { busy = true; const j = +d.vq; try { const r = await api('quiz', {code, v: vi, i, a: j, n: bad.size + 1}); if (!r.right) bad.add(j); if (r.a != null) { res = r; done.add(i); tmp.set('vq-' + key, [...done].join()); bar(); } } catch (x) { sorry(x); } busy = false; if (live()) draw(); }
      if ('vback' in d) { close(); P.seek(i ? Z[i - 1].t + 1 : Math.max(0, q.t - 40)); P.play(); }
      if ('vgo' in d) { close(); if (P) P.play(); else if (left().length) ask1(left()[0]); } };
  }
  const look = () => { if (!live()) { clearInterval(timer); return P?.stop?.(); } if (seen || cur >= 0) return; const t = P.time(), i = left().find((x) => Z[x].t <= t); if (i != null) { if (t > Z[i].t + 1.5) P.seek(Z[i].t); ask1(i); } };
  const fail = () => { if (!live() || P) return; const n = left()[0]; $('#vqn').textContent = "Video ochilmadi. Internetni tekshiring yoki savollarga shu yerda javob bering."; if (n != null && !seen) { const b = $('#vfs'); b.hidden = false; b.textContent = 'Savollarni ochish'; b.onclick = () => { b.hidden = true; ask1(left()[0]); }; } };
  bar();
  const full = () => { const b = $('#vfs'); if (b && box.requestFullscreen) { b.hidden = false; b.textContent = "To'liq ekran"; b.onclick = () => document.fullscreenElement ? document.exitFullscreen() : box.requestFullscreen().catch(() => {}); } };
  if (!isYT(src)) {
    const v = box.querySelector('video'); v.controlsList?.add('nofullscreen');
    P = {time: () => v.currentTime, pause: () => v.pause(), play: () => v.play().catch(() => {}), seek: (t) => { v.currentTime = t; }};
    v.addEventListener('timeupdate', look); v.addEventListener('ended', () => { const i = left()[0]; if (i != null && !seen) ask1(i); }); v.addEventListener('error', () => { P = null; fail(); }); return full();
  }
  const late = setTimeout(fail, 9000);
  try {
    await loadYT(); if (!live()) return clearTimeout(late);
    const y = new YT.Player('yt', {host: 'https://www.youtube-nocookie.com', videoId: src, width: '100%', height: '100%', playerVars: {playsinline: 1, rel: 0, fs: 0, origin: location.origin}, events: {
      onReady: () => { clearTimeout(late); if (!live()) return; close(); P = {time: () => y.getCurrentTime() || 0, pause: () => y.pauseVideo(), play: () => y.playVideo(), seek: (t) => y.seekTo(t, true)}; bar(); full(); timer = setInterval(look, 300); },
      onStateChange: (e) => { if (e.data === 0 && !seen && left().length && P) ask1(left()[0]); }, onError: () => { clearTimeout(late); clearInterval(timer); P = null; fail(); }}});
  } catch (e) { clearTimeout(late); fail(); }
}
