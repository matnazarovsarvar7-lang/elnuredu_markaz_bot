/* ELNUR EDU Design v2 — mavzu va umumiy ko'rinish yordamchilari. window.ELNUR_SEASON server tomonidan qo'yiladi. */
(function () {
  try {  // Fraunces (sarlavha) + Inter (matn): sahifani to'smaydi, yuklanmasa tizim shrifti ishlaydi
    var l = document.createElement('link'); l.rel = 'stylesheet'; l.media = 'print'; l.onload = function () { l.media = 'all'; };
    l.href = 'https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600;9..144,700&family=Inter:wght@400;500;600;700&display=swap';
    document.head.appendChild(l);
  } catch (e) {}
  var tg = window.Telegram && window.Telegram.WebApp, root = document.documentElement;
  function isDark() {
    if (tg && tg.colorScheme) return tg.colorScheme === 'dark';
    return !!(window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches);
  }
  function apply() {
    var dark = isDark(); root.setAttribute('data-theme', dark ? 'dark' : 'light'); root.setAttribute('data-v', 'b');  // «Premium» ko'rinish
    var bg = dark ? '#0B1622' : '#F6F1E7';
    try { tg.setHeaderColor(bg); } catch (e) {}
    try { tg.setBackgroundColor(bg); } catch (e) {}
    try { tg.setBottomBarColor(bg); } catch (e) {}
  }
  apply();
  if (tg && tg.onEvent) tg.onEvent('themeChanged', apply);
  if (window.matchMedia) { try { matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () { if (!(tg && tg.colorScheme)) apply(); }); } catch (e) {} }
  if (window.ELNUR_SEASON) root.classList.add('e-season');

  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]; }); };
  window.ELNUR = {
    esc: esc,
    /* Yangi yilgacha necha kun (bezak yoqilgan bo'lsa belgi uchun) */
    daysToNewYear: function () { var n = new Date(), y = n.getMonth() === 0 ? n.getFullYear() : n.getFullYear() + 1; return Math.max(0, Math.ceil((new Date(y, 0, 1) - n) / 864e5)); },
    nyBadge: function () { if (!window.ELNUR_SEASON) return ''; var d = this.daysToNewYear(); return d > 0 && d <= 45 ? '<span class="e-ny">🎄 Yangi yilgacha ' + d + ' kun</span>' : ''; },
    /* Yuklanish skeleti: n ta karta */
    skel: function (n) { var h = ''; for (var i = 0; i < (n || 3); i++) h += '<div class="e-skel card"></div>'; return h; },
    empty: function (title, msg, icon) { return '<div class="e-empty"><div class="ic">' + (icon || '📭') + '</div><b>' + esc(title) + '</b><span>' + esc(msg || '') + '</span></div>'; },
    err: function (title, msg, retry) { return '<div class="e-err"><b>' + esc(title) + '</b><span>' + esc(msg || '') + '</span>' + (retry ? '<button class="e-btn" onclick="' + retry + '">Qayta urinish</button>' : '') + '</div>'; },
    haptic: function (k) { try { tg.HapticFeedback.impactOccurred(k || 'light'); } catch (e) {} }
  };
})();
