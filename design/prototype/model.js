import {
  pct
} from './ui.js';

export const demoProfile = Object.freeze({
  first_name: 'Анна', last_name: 'Котова', username: 'anna_demo', photo_url: null
});

export const state = {
  subjects: [],
  attempts: [],
  period: 30,
  appearance: 'auto',
  query: '',
  filter: 'active',
  subjectFilter: 'all',
  selection: null,
  config: null,
  reviewOnly: false
};
const key = 'interview.design.v1.';
export function stored(name, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key + name)) ?? fallback;
  } catch {
    return fallback;
  }
}
export function persist(name, value) {
  try {
    localStorage.setItem(key + name, JSON.stringify(value));
  } catch {
    /* Частный режим браузера. */ }
}
export const dateKey = d => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
export function ago(n) {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return d;
}
export const dateLabel = (stamp, opt = {
  day: 'numeric',
  month: 'short'
}) => new Date(stamp * 1000).toLocaleDateString('ru-RU', opt);
export const duration = n => `${Math.floor(n/60)} мин ${Math.floor(n%60)} с`;
state.reading = stored('reading', {
  done: {
    'py-types': dateKey(ago(3)),
    'py-collections': dateKey(ago(1))
  },
  lesson: 'py-dict',
  parts: {}
});
export const lessons = () => state.subjects.flatMap(s => s.chapters.flatMap(ch => ch.lessons));
export const attempts = () => [...state.attempts].sort((a, b) => b.started - a.started);
export const active = () => attempts().filter(a => !a.finished);
export const events = (period = 0) => attempts().filter(a => a.kind !== 'extra').flatMap(a => a.events).filter(e => !period || dateKey(new Date(e.time * 1000)) >= dateKey(ago(period - 1))).sort((a, b) => a.time - b.time);
export function mistakes() {
  const map = new Map();
  for (const e of events()) {
    const item = map.get(e.key) || {
      ...e,
      wrong: 0
    };
    Object.assign(item, e);
    if (!e.correct) item.wrong++;
    map.set(e.key, item);
  }
  return [...map.values()].filter(e => e.wrong).sort((a, b) => b.time - a.time);
}
export function metrics(period = 0) {
  const ev = events(period),
    right = ev.filter(e => e.correct).length;
  const bank = state.subjects.reduce((n, s) => n + s.total, 0),
    unique = new Set(ev.map(e => e.source)).size;
  return {
    ev,
    right,
    accuracy: pct(right, ev.length),
    unique,
    bank,
    coverage: bank ? Number((unique / bank * 100).toFixed(1)) : null
  };
}
export function activity() {
  const map = new Map();
  const point = k => {
    if (!map.has(k)) map.set(k, {
      answered: 0,
      right: 0,
      lessons: 0
    });
    return map.get(k);
  };
  for (const e of events()) {
    const p = point(dateKey(new Date(e.time * 1000)));
    p.answered++;
    if (e.correct) p.right++;
  }
  for (const day of Object.values(state.reading.done)) point(day).lessons++;
  return map;
}
export function streak() {
  const days = activity();
  let i = days.has(dateKey(ago(0))) ? 0 : 1,
    n = 0;
  while (days.has(dateKey(ago(i++)))) n++;
  return n;
}
export const completed = () => Object.keys(state.reading.done).length;
export const lastLesson = () => lessons().find(l => l.id === state.reading.lesson) || lessons()[0];
export async function api(path, body) {
  const res = await fetch('/demo/' + path, body ? {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(body)
  } : {});
  if (!res.ok) throw Error('Не удалось получить данные');
  return res.json();
}
export async function sync() {
  const data = await api('state');
  state.subjects = data.subjects;
  state.attempts = data.attempts;
}
export async function command(body) {
  const a = await api('command', body);
  state.attempts = state.attempts.filter(x => x.id !== a.id).concat(a);
  return a;
}
export const getAttempt = id => state.attempts.find(a => a.id === id);

export function topic() {
  const all = metrics(),
    recent = metrics(30),
    unique = all.unique,
    coverage = unique / 30;
  if (all.ev.length < 10 || recent.ev.length < 5 || unique < 5 || coverage < .1) return null;
  const score = all.right / all.ev.length,
    latest = recent.right / recent.ev.length;
  const kind = Math.max(score, latest) < .6 ? 'weak' : Math.min(score, latest) >= .8 ? 'strong' : null;
  return kind ? {
    kind,
    name: 'Типы данных и коллекции',
    ratio: recent.accuracy,
    unique,
    total: all.ev.length
  } : null;
}
