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

function toUTC(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || '').trim());
  if (!m) return null;
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return isNaN(d.getTime()) ? null : d;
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

  const start = toUTC(src.startDate) || toUTC(today);
  let end = toUTC(src.endDate);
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
