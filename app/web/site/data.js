/* Sayt ma'lumotlari. Hozir NAMUNA: ko'rsatuv uchun. Serverga ulanganda shu tuzilma API javobidan to'ladi.
   Savol yozuvi bot test fayli bilan bir xil: kasr [[a|b]], ildiz √(..), sistema {{a; b}}. */
const TRACKS = {
  m1: {name: "Matematika 1", sub: "Prezident va ixtisoslashtirilgan maktablar", color: "#E9A23B", alt: "#F0BC6C", dark: true, sec: [
    ["Sonlar", ["Natural sonlar", "EKUB va EKUK", "Oddiy kasrlar", "O'nli kasrlar", "Foizlar"]],
    ["Algebra", ["Nisbat va proporsiya", "Algebraik ifodalar", "Tenglama tuzish", "Harakat masalalari"]],
    ["Geometriya", ["Perimetr, yuza, hajm", "Burchak va shakllar"]],
    ["Ma'lumot va mantiq", ["Ehtimollik", "Mantiqiy masalalar"]]]},
  m2: {name: "Matematika 2", sub: "9–11-sinf va Milliy sertifikat", color: "#0E2A47", alt: "#34506E", sec: [
    ["Ifodalar", ["Sonlar va amallar", "Ko'phad va kasrlar", "Daraja va ildiz", "Logarifm", "Trigonometriya"]],
    ["Tenglamalar", ["Tenglama va sistemalar", "Tengsizliklar"]],
    ["Funksiya", ["Funksiya va grafiklar", "Progressiyalar", "Hosila", "Integral"]],
    ["Geometriya", ["Uchburchaklar", "Ko'pburchaklar", "Aylana va doira", "Vektorlar", "Fazoviy jismlar"]],
    ["Ehtimol", ["Kombinatorika va ehtimollik"]]]},
  fz: {name: "Fizika", sub: "Mavzulashgan, Milliy sertifikat", color: "#1F5080", alt: "#3A6E9F", sec: [
    ["Mexanika", ["Kinematika", "Dinamika", "Statika", "Impuls va energiya", "Suyuqlik va gazlar", "Tebranish va to'lqin"]],
    ["Molekulyar fizika", ["Molekulyar nazariya", "Gaz qonunlari", "Termodinamika"]],
    ["Elektr", ["Elektrostatika", "O'zgarmas tok", "Magnit maydon", "Induksiya", "O'zgaruvchan tok"]],
    ["Optika va atom", ["Geometrik optika", "To'lqin optikasi", "Atom va yadro"]]]},
  bi: {name: "Biologiya", sub: "Mavzulashgan, Milliy sertifikat", color: "#1F6045", alt: "#3F7C62", sec: [
    ["Tirik organizmlar", ["Sistematika", "Bakteriya, virus, zamburug'", "O'simliklar", "Hayvonlar"]],
    ["Hujayra", ["Kimyoviy tarkib", "Hujayra tuzilishi", "Moddalar almashinuvi", "Ko'payish"]],
    ["Genetika", ["Molekulyar irsiyat", "Genetika masalalari", "Seleksiya"]],
    ["Odam", ["Harakat, qon, nafas", "Hazm, ayirish, nerv"]],
    ["Tur va muhit", ["Tur va evolyutsiya", "Ekosistema"]]]}
};

/* q: savol, o: javoblar, a: to'g'ri javob o'rni, s: yechim, t: kichik mavzu */
const PRACTICE = [
  {t: "Viyet teoremasi", q: "x² − 5x + 6 = 0 tenglama ildizlarining yig'indisini toping.", o: ["2", "3", "5", "6"], a: 2, s: "Viyet teoremasi: x₁ + x₂ = −b = 5. Tekshiruv: ildizlar 2 va 3."},
  {t: "Diskriminant", q: "2x² − 7x + 3 = 0 tenglamaning diskriminantini toping.", o: ["1", "25", "49", "73"], a: 1, s: "D = b² − 4ac = 49 − 4 · 2 · 3 = 25."},
  {t: "Diskriminant", q: "x² + 4x − 12 = 0 tenglamaning katta ildizini toping.", o: ["−6", "−2", "2", "6"], a: 2, s: "D = 16 + 48 = 64. x = (−4 ± 8) : 2, ildizlar 2 va −6. Kattasi 2."},
  {t: "Sistema", q: "{{x + y = 10; x − y = 4}} bo'lsa, x · y ni toping.", o: ["14", "21", "24", "40"], a: 1, s: "Qo'shamiz: 2x = 14, x = 7, y = 3. Ko'paytma 21."},
  {t: "Diskriminant", q: "c ning qaysi qiymatida x² − 6x + c = 0 tenglama bitta ildizga ega?", o: ["3", "6", "9", "36"], a: 2, s: "D = 36 − 4c = 0, bundan c = 9."},
  {t: "Ratsional tenglama", q: "[[6|x − 1]] = 2 tenglamani yeching.", o: ["2", "3", "4", "7"], a: 2, s: "6 = 2(x − 1), x − 1 = 3, x = 4. Maxraj nolga teng emas."},
  {t: "Sistema", q: "x + y = 7 va xy = 12 bo'lsa, x² + y² ning qiymatini toping.", o: ["25", "37", "49", "73"], a: 0, s: "x² + y² = (x + y)² − 2xy = 49 − 24 = 25. 37 chiqqan bo'lsa, xy bir marta ayirilgan."},
  {t: "Diskriminant", q: "3x² = 27 tenglamaning nechta haqiqiy ildizi bor?", o: ["0", "1", "2", "3"], a: 2, s: "x² = 9, x = 3 va x = −3. Ikkita ildiz."},
  {t: "Diskriminant", q: "x² + 2x + 5 = 0 tenglamaning nechta haqiqiy ildizi bor?", o: ["0", "1", "2", "4"], a: 0, s: "D = 4 − 20 = −16 < 0, haqiqiy ildizi yo'q."},
  {t: "Sistema", q: "{{2x + y = 11; x − y = 1}} sistemani yeching.", o: ["(3; 4)", "(4; 3)", "(5; 1)", "(2; 7)"], a: 1, s: "Qo'shamiz: 3x = 12, x = 4, y = 3."}
];
const TEST = [
  {t: "Viyet teoremasi", q: "x² − 8x + 15 = 0 tenglama ildizlarining ko'paytmasini toping.", o: ["8", "15", "−8", "−15"], a: 1, s: "Viyet teoremasi: x₁ · x₂ = c = 15."},
  {t: "Diskriminant", q: "x² + x − 20 = 0 tenglamaning kichik ildizini toping.", o: ["−5", "−4", "4", "5"], a: 0, s: "D = 1 + 80 = 81. x = (−1 ± 9) : 2, ildizlar 4 va −5."},
  {t: "Diskriminant", q: "3x² − 5x + 2 = 0 tenglamaning diskriminantini toping.", o: ["−1", "1", "19", "49"], a: 1, s: "D = 25 − 4 · 3 · 2 = 1."},
  {t: "Viyet teoremasi", q: "Ildizlari 2 va −3 bo'lgan tenglamani toping.", o: ["x² + x − 6 = 0", "x² − x − 6 = 0", "x² + x + 6 = 0", "x² − 5x + 6 = 0"], a: 0, s: "Yig'indi −1, ko'paytma −6. Tenglama: x² + x − 6 = 0."},
  {t: "Ratsional tenglama", q: "[[x² − 9|x − 3]] = 0 tenglamani yeching.", o: ["−3 va 3", "3", "−3", "ildizi yo'q"], a: 2, s: "Surat nol: x = 3 yoki x = −3. x = 3 da maxraj nol, u yaramaydi. Javob −3."},
  {t: "Sistema", q: "{{x + y = 5; x² − y² = 15}} bo'lsa, x ni toping.", o: ["1", "3", "4", "5"], a: 2, s: "(x − y)(x + y) = 15, x − y = 3. 2x = 8, x = 4."},
  {t: "Diskriminant", q: "x² − 4x + k = 0 tenglama ikkita turli haqiqiy ildizga ega. k ning barcha qiymatlarini toping.", o: ["k < 4", "k > 4", "k = 4", "k ≤ 4"], a: 0, s: "D = 16 − 4k > 0, bundan k < 4."},
  {t: "Diskriminant", q: "x⁴ − 5x² + 4 = 0 tenglamaning nechta haqiqiy ildizi bor?", o: ["1", "2", "3", "4"], a: 3, s: "y = x²: y² − 5y + 4 = 0, y = 1 yoki 4. x = ±1 va x = ±2, jami 4 ta."},
  {t: "Sistema", q: "x + y = 6 va xy = 8 bo'lsa, |x − y| ni toping.", o: ["1", "2", "4", "14"], a: 1, s: "(x − y)² = 36 − 32 = 4, |x − y| = 2."},
  {t: "Viyet teoremasi", q: "Ikki sonning yig'indisi 15, ko'paytmasi 56. Kattasini toping.", o: ["7", "8", "9", "14"], a: 1, s: "x² − 15x + 56 = 0, ildizlar 7 va 8. Kattasi 8."}
];
const LEVEL = [
  {t: "Sonlar va amallar", q: "2³ · 2⁴ : 2⁵ ni hisoblang.", o: ["2", "4", "8", "16"], a: 1, s: "Darajalar: 3 + 4 − 5 = 2. 2² = 4."},
  {t: "Ko'phad va kasrlar", q: "(x − 3)² ni yoying.", o: ["x² − 9", "x² − 6x + 9", "x² + 6x + 9", "x² − 3x + 9"], a: 1, s: "(a − b)² = a² − 2ab + b²."},
  {t: "Daraja va ildiz", q: "√(50) − √(18) ni soddalashtiring.", o: ["√(32)", "2√(2)", "8√(2)", "2"], a: 1, s: "5√(2) − 3√(2) = 2√(2)."},
  {t: "Logarifm", q: "log₂ 32 ni toping.", o: ["4", "5", "6", "16"], a: 1, s: "2⁵ = 32, javob 5."},
  {t: "Trigonometriya", q: "sin 30° + cos 60° ni hisoblang.", o: ["0", "[[1|2]]", "1", "√(3)"], a: 2, s: "[[1|2]] + [[1|2]] = 1."},
  {t: "Tenglama va sistemalar", q: "x² = 49 tenglamani yeching.", o: ["7", "−7", "±7", "24,5"], a: 2, s: "x = 7 va x = −7."},
  {t: "Tengsizliklar", q: "3x − 5 > 7 tengsizlikni yeching.", o: ["x > 4", "x < 4", "x > 12", "x > [[2|3]]"], a: 0, s: "3x > 12, x > 4."},
  {t: "Progressiyalar", q: "3, 7, 11, ... arifmetik progressiyaning 10-hadini toping.", o: ["36", "39", "40", "43"], a: 1, s: "a₁₀ = 3 + 9 · 4 = 39."}
];
const TRI = '<svg viewBox="0 0 420 250" role="img" aria-label="To\'g\'ri burchakli uchburchak"><path d="M50 210V50L370 210Z" fill="#E9A23B2e" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/><path d="M50 192h18v18" fill="none" stroke="currentColor" stroke-width="2"/><path d="M50 210L114 82" stroke="#E9A23B" stroke-width="4"/><text x="32" y="44">A</text><text x="28" y="228">C</text><text x="378" y="224">B</text><text x="118" y="74">H</text><text x="26" y="136">6</text><text x="205" y="234">8</text></svg>';
const EXAM = [{t: "Planimetriya", fig: TRI, q: "ABC uchburchakda ∠C = 90°, AC = 6, BC = 8. C uchidan gipotenuzaga tushirilgan CH balandlikni toping.", o: ["4,2", "4,8", "5", "5,2"], a: 1, s: "AB = √(36 + 64) = 10. Yuza 6 · 8 : 2 = 24. CH = 2 · 24 : 10 = 4,8."},
  ...LEVEL, {...TEST[5]}];

const LESSON = [
  {h: "Kvadrat tenglama", p: "ax² + bx + c = 0 tenglamaning ildizlari parabola x o'qini kesgan joylarda turadi.",
   fig: '<svg viewBox="0 0 420 230" role="img" aria-label="y = x² − 4x + 3 parabolasi"><path d="M40 150H390M130 12V218" stroke="currentColor" opacity=".45" stroke-width="2"/><path d="M130 30Q230 350 330 30" fill="none" stroke="#2A6FA8" stroke-width="4"/><circle cx="180" cy="150" r="7" fill="#E9A23B"/><circle cx="280" cy="150" r="7" fill="#E9A23B"/><text x="162" y="174">1</text><text x="290" y="174">3</text><text x="150" y="24">y = x² − 4x + 3</text></svg>',
   f: ["D = b² − 4ac", "x = [[−b ± √(D)|2a]]"], n: "D < 0 bo'lsa haqiqiy ildiz yo'q. D = 0 bo'lsa bitta ildiz bor."},
  {h: "Viyet teoremasi", p: "Ildizlarni topmasdan ham ularning yig'indisi va ko'paytmasini bilish mumkin.", f: ["x² + px + q = 0", "x₁ + x₂ = −p", "x₁ · x₂ = q"], n: "Misol: x² − 5x + 6 = 0 da yig'indi 5, ko'paytma 6. Demak ildizlar 2 va 3."},
  {h: "Ratsional tenglama", p: "Kasr nolga teng bo'lishi uchun surati nol, maxraji esa noldan farqli bo'lishi kerak.", f: ["[[A|B]] = 0", "A = 0 va B ≠ 0"], n: "Topilgan ildizni har doim maxrajga qo'yib tekshiring."},
  {h: "Ikki noma'lumli sistema", p: "Bir noma'lumni yo'qotamiz: tenglamalarni qo'shamiz yoki birini ikkinchisiga qo'yamiz.", f: ["{{x + y = 10; x − y = 4}}", "2x = 14, x = 7, y = 3"], n: "Yig'indi va ko'paytma berilsa: x² + y² = (x + y)² − 2xy."}
];
const EXAMPLES = [
  {q: "2x² − 7x + 3 = 0", d: "Tenglamani yeching", st: [["Koeffitsiyentlar", "a = 2, b = −7, c = 3"], ["Diskriminant", "D = 49 − 24 = 25"], ["Ildizlar", "x = (7 ± 5) : 4"], ["Javob", "x = 3 va x = 0,5"]], c: "2 · 9 − 7 · 3 + 3 = 0"},
  {q: "[[x² − 4|x + 2]] = 3", d: "Tenglamani yeching", st: [["Shart", "x ≠ −2"], ["Suratni ajratamiz", "(x − 2)(x + 2) : (x + 2) = x − 2"], ["Tenglama", "x − 2 = 3"], ["Javob", "x = 5"]], c: "(25 − 4) : 7 = 3"},
  {q: "{{x + y = 7; xy = 12}}", d: "x² + y² ni toping", st: [["Yig'indining kvadrati", "(x + y)² = x² + 2xy + y²"], ["Qo'yamiz", "49 = x² + y² + 24"], ["Javob", "x² + y² = 25"]], c: "x = 3, y = 4: 9 + 16 = 25"}
];
/* Qaysi mavzuda to'liq kontent bor. Qolganlari «yuklanadi» deb ko'rinadi. */
const CONTENT = {"m2-6": {lesson: LESSON, examples: EXAMPLES, practice: PRACTICE, test: TEST, goals: ["Kvadrat tenglama va diskriminant", "Viyet teoremasi", "Ratsional tenglamalar", "Ikki noma'lumli sistema"]}};

const EXAMS = [
  {id: 1, name: "Milliy sertifikat, matematika", when: "10-yanvar, 10:00", n: 45, min: 150, price: "30 000 so'm"},
  {id: 2, name: "Attestatsiyaga tayyorlov", when: "17-yanvar, 10:00", n: 40, min: 120, price: "Bepul"},
  {id: 3, name: "Matematika olimpiadasi, 5–8-sinf", when: "24-yanvar, 10:00", n: 30, min: 90, price: "Bepul"}];

/* Namuna o'quvchi holati: d dars, m misol, p mashq (0..1), b eng yaxshi test natijasi (%) */
const START = {user: null, back: "", opened: {}, run: {"m2-6-mashq": {i: 6, ans: [2, 0, 2, 1, 3, 2]}}, hist: [],
  prog: {"m2-1": [1,1,1,90], "m2-2": [1,1,1,80], "m2-3": [1,1,1,70], "m2-4": [1,1,1,90], "m2-5": [1,1,1,80], "m2-6": [1,1,.6,0], "fz-1": [1,1,1,80], "fz-2": [1,1,1,70], "fz-3": [1,.2,0,0]},
  secs: {"m2-1": 85}};
