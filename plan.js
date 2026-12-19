'use strict';

/* Builder for «خطة المتراكم» — deterministic, no network.
   Rules (from Ahmed, Dec 19 2026):
   - The student sets how many lectures per subject and the date he wants to finish.
   - One lecture after another, subject order preserved, lecture order inside a subject forced.
   - No daily cap: the plan compresses to hit his date, however many lectures that day.
   - Every day shows its total in hours.
   - If his date is impossible, give the nearest possible date instead of refusing. */

const WEEKDAY_AR = ['الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت'];
const MONTH_AR = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'];

const MONTH_NAMES = {
  'يناير': 1, 'فبراير': 2, 'مارس': 3, 'أبريل': 4, 'ابريل': 4, 'مايو': 5, 'يونيو': 6,
  'يوليو': 7, 'أغسطس': 8, 'اغسطس': 8, 'سبتمبر': 9, 'أكتوبر': 10, 'اكتوبر': 10,
  'نوفمبر': 11, 'ديسمبر': 12,
  'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6,
  'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december': 12
};

function mkUTC(y, m, d) {
  if (!y || !m || !d) return null;
  const dt = new Date(Date.UTC(y, m - 1, d));
  return isNaN(dt.getTime()) ? null : dt;
}

// Accepts 2026-12-31, 2026-12-31T00:00:00Z, 31/12/2026, and Arabic like "31 ديسمبر 2026" or "31 ديسمبر".
function toUTC(input, fallbackYear) {
  const raw = String(input == null ? '' : input).trim();
  if (!raw) return null;
  const y0 = fallbackYear || Number(new Date().toISOString().slice(0, 4));

  let m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(raw);
  if (m) return mkUTC(+m[1], +m[2], +m[3]);

  m = /^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})/.exec(raw);
  if (m) return mkUTC(+m[3], +m[2], +m[1]);

  m = /(\d{1,2})\s*([^\d\s]+)\s*(\d{4})?/.exec(raw);
  if (m) {
    const mon = MONTH_NAMES[m[2].toLowerCase()] || MONTH_NAMES[m[2]];
    if (mon) return mkUTC(m[3] ? +m[3] : y0, mon, +m[1]);
  }

  m = /([^\d\s]+)\s*(\d{1,2})\s*(\d{4})?/.exec(raw);
  if (m) {
    const mon = MONTH_NAMES[m[1].toLowerCase()] || MONTH_NAMES[m[1]];
    if (mon) return mkUTC(m[3] ? +m[3] : y0, mon, +m[2]);
  }
  return null;
}

function isoOf(d) { return d.toISOString().slice(0, 10); }
function addDays(d, n) { return new Date(d.getTime() + n * 86400000); }

function todayISO() {
  // Cairo is UTC+2 year round (Egypt reinstated DST in 2023 but dropped it again in 2024/2025;
  // using +2 keeps "today" correct outside the few DST weeks, which is enough for a study plan).
  return new Date(Date.now() + 2 * 3600000).toISOString().slice(0, 10);
}

function dayLabel(d) { return d.getUTCDate() + ' ' + MONTH_AR[d.getUTCMonth()]; }

function buildPlan(input, today) {
  today = today || todayISO();
  const src = input && typeof input === 'object' ? input : {};

  const subjects = (Array.isArray(src.subjects) ? src.subjects : [])
    .map(function (s) {
      return {
        name: String((s && s.name) || '').trim().slice(0, 40),
        count: Math.max(0, Math.min(80, Math.round(Number(s && s.count) || 0))),
        minutes: Math.max(20, Math.min(240, Math.round(Number(s && s.minutes) || 90)))
      };
    })
    .filter(function (s) { return s.name && s.count > 0; });

  if (!subjects.length) return { ok: false, error: 'no_subjects' };

  const queue = [];
  subjects.forEach(function (s) {
    for (let i = 1; i <= s.count; i++) queue.push({ subject: s.name, lecture: i, minutes: s.minutes });
  });
  const totalLectures = queue.length;

  const start = toUTC(src.startDate, Number(today.slice(0, 4))) || toUTC(today);
  let end = toUTC(src.endDate, Number(today.slice(0, 4)));
  let notes = [];
  let nearest = null;

  if (!end || end < start) {
    end = start;
    nearest = isoOf(start);
    notes.push('التاريخ اللي طلبته فات أو مش صالح، فأقرب خطة ممكنة تبدأ ' + isoOf(start) + ' وتخلص نفس اليوم لو ضغطنا كل المحاضرات فيه.');
  }

  const wanted = (Array.isArray(src.weekdays) ? src.weekdays : [])
    .map(Number)
    .filter(function (n) { return Number.isInteger(n) && n >= 0 && n <= 6; });

  function daysBetween(from, to) {
    const out = [];
    for (let d = from; d <= to; d = addDays(d, 1)) {
      if (!wanted.length || wanted.indexOf(d.getUTCDay()) !== -1) out.push(d);
    }
    return out;
  }

  let days = daysBetween(start, end);

  if (!days.length) {
    // No free weekday inside his range: move the finish to the first free day after it.
    let d = end;
    for (let i = 0; i < 21 && !days.length; i++) {
      d = addDays(d, 1);
      if (!wanted.length || wanted.indexOf(d.getUTCDay()) !== -1) days = [d];
    }
    if (!days.length) days = [start];
    end = days[days.length - 1];
    nearest = isoOf(end);
    notes.push('الأيام اللي اخترتها مش موجودة في المدى ده، فأقرب نهاية ممكنة هي ' + nearest + '.');
  }

  // Spread the queue over the days: same count every day, the remainder on the first days.
  const n = days.length;
  const q = totalLectures;
  const base = Math.floor(q / n);
  const extra = q % n;

  let idx = 0;
  const planDays = [];
  days.forEach(function (d, i) {
    const take = base + (i < extra ? 1 : 0);
    if (!take) return;
    const slice = queue.slice(idx, idx + take);
    idx += take;
    const minutes = slice.reduce(function (a, x) { return a + x.minutes; }, 0);
    planDays.push({
      date: isoOf(d),
      weekday: WEEKDAY_AR[d.getUTCDay()],
      label: dayLabel(d),
      lectures: slice.length,
      hours: Math.round((minutes / 60) * 10) / 10,
      items: slice.map(function (x) { return { subject: x.subject, lecture: x.lecture }; })
    });
  });

  const totalHours = Math.round(planDays.reduce(function (a, x) { return a + x.hours; }, 0) * 10) / 10;
  const busiest = planDays.reduce(function (a, x) { return Math.max(a, x.lectures); }, 0);
  if (busiest >= 5) notes.push('في أيام فيها ' + busiest + ' محاضرات — ده مضغوط على قد تاريخك، عادي تمدد لو حسّيت إنه كتير.');

  return {
    ok: true,
    startDate: isoOf(start),
    endDate: isoOf(end),
    nearestEndDate: nearest,
    totalLectures: totalLectures,
    totalHours: totalHours,
    days: planDays,
    notes: notes
  };
}

module.exports = { buildPlan: buildPlan, todayISO: todayISO, WEEKDAY_AR: WEEKDAY_AR };
