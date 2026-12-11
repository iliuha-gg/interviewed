const paths = {
  home: 'M3 10.5 12 3l9 7.5v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z',
  book: 'M12 6C8 3 5 3 2 4v15c4-1 7 0 10 2 3-2 6-3 10-2V4c-3-1-6-1-10 2zm0 0v15',
  quiz: 'M7 4h10a2 2 0 0 1 2 2v14H5V6a2 2 0 0 1 2-2zm2 0V2h6v2M8 11l2 2 5-5m-7 9h7',
  stats: 'M4 20h16M6 16v-4m6 4V5m6 11V9',
  arrow: 'M4 12h15m-6-6 6 6-6 6',
  chev: 'm9 6 6 6-6 6',
  back: 'm15 5-7 7 7 7',
  flame: 'M13 2c1 6-5 6-3 11 1-1 3-2 4-5 3 2 6 6 4 10a7 7 0 0 1-13-3c0-5 5-7 8-13z',
  target: 'M20 11a8 8 0 1 1-7-7m4 6a5 5 0 1 1-6-3m1 5 8-8m-1-2v4h4',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zm-9-5v5l3 2',
  repeat: 'M5 8h10a5 5 0 0 1 0 10h-4M9 4 5 8l4 4',
  layers: 'm2 8 10-5 10 5-10 5zM3 12l9 5 9-5M3 16l9 5 9-5',
  code: 'm7 7-5 5 5 5m10-10 5 5-5 5m-4-13-3 16',
  db: 'M4 6c0-4 16-4 16 0s-16 4-16 0zm0 0v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0',
  route: 'M5 6h12m-4-4 4 4-4 4M19 18H7m4-4-4 4 4 4',
  lock: 'M6 10h12v11H6zm3 0V7a3 3 0 0 1 6 0v3',
  search: 'M16 16l5 5m-4-11a7 7 0 1 1-14 0 7 7 0 0 1 14 0z',
  check: 'm4 12 5 5L20 6',
  close: 'm6 6 12 12m0-12L6 18',
  more: 'M5 12h1m5 0h1m5 0h1',
  copy: 'M9 8h11v13H9zm6-3V3H4v13h2',
  flag: 'M5 21V3m0 1c6-4 8 4 15 0v9c-7 4-9-4-15 0',
  bulb: 'M9 18h6m-5 3h4M8 14c-6-7 0-13 5-12 7 1 8 7 3 12l-1 2H9z',
  sun: 'M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0zm-4-10v2m0 16v2M2 12h2m16 0h2M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2',
  moon: 'M20 16A9 9 0 0 1 8 4a9 9 0 1 0 12 12z',
  auto: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zm-9-9v18',
  person: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM4 21a8 8 0 0 1 16 0',
  list: 'M8 6h13M8 12h13M8 18h13M3 6h1m-1 6h1m-1 6h1',
  calendar: 'M3 6h18v15H3zm4-3v5m10-5v5M3 11h18',
  stack: 'm4 7 8-4 8 4-8 4zm0 5 8 4 8-4m-16 5 8 4 8-4',
  network: 'M4 4h6v6H4zm10 10h6v6h-6zM7 10v7h7',
  bolt: 'm14 2-11 12h8l-1 8 11-13h-8z',
  terminal: 'M2 4h20v16H2zm3 5 3 3-3 3m6 0h5',
  cloud: 'M6 18a4 4 0 1 1 0-8 6 6 0 0 1 12-1 5 5 0 0 1 0 9z',
  branch: 'M8 3v16m0-5c7 0 9-3 9-8M6 4a2 2 0 1 0 4 0 2 2 0 1 0-4 0zm9 1a2 2 0 1 0 4 0 2 2 0 1 0-4 0z',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zm-9-1v6m0-10v1',
  play: 'm7 4 13 8-13 8z',
  trend: 'm3 17 6-6 4 3 8-9m-6 0h6v6',
  warn: 'm12 3 10 18H2zm0 6v5m0 2v1',
  wifi: 'M2 8a16 16 0 0 1 20 0M6 12a10 10 0 0 1 12 0m-9 4a5 5 0 0 1 6 0m-3 3h.1',
  box: 'm3 7 9-5 9 5v10l-9 5-9-5zm0 0 9 5 9-5m-9 5v10'
};
export const icon = (name, size = 22) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]||paths.book}"/></svg>`;
export const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
} [c]));
export const link = (url, label, cls = '') => `<a class="${cls}" href="#${url}">${label}</a>`;
export const action = (cmd, label, cls = '', attrs = '') => `<button type="button" data-do="${cmd}" class="${cls}" ${attrs}>${label}</button>`;
export const badge = (i, c = 'blue') => `<span class="tile ${c}">${icon(i)}</span>`;
export const row = (url, i, c, title, sub, tail = '') => link(url, `${badge(i,c)}<span class="rowtext"><strong>${esc(title)}</strong><small>${esc(sub)}</small></span>${tail}${icon('chev',16)}`, 'row');
export const bar = (n) => `<div class="bar" aria-hidden="true"><i style="width:${n}%"></i></div>`;
export const pct = (n, d) => d ? Math.round(n / d * 100) : null;
export const numPct = n => n == null ? '—' : n + '%';
export const ring = (n, label) => `<div class="ring" role="img" aria-label="${esc(label)}: ${numPct(n)}"><svg viewBox="0 0 120 120" aria-hidden="true"><circle class="rail" cx="60" cy="60" r="51"/><circle class="arc" visibility="${n?'visible':'hidden'}" cx="60" cy="60" r="51" stroke-dasharray="${(n||0)*3.2044} 320.44"/></svg><b>${n??'—'}${n==null?'':'<small>%</small>'}</b></div>`;
export const mode = a => a.mode === 'exam' ? 'Экзамен' : 'Тренировка';
export const kindName = k => ({
  extra: 'Дополнительная практика',
  review: 'Повторение ошибок',
  subject: 'Python',
  course: 'Весь курс'
} [k]);
export const subjectIcon = id => ({
  python: ['code', 'blue'],
  oop: ['box', 'violet'],
  async: ['bolt', 'amber'],
  http: ['route', 'teal'],
  security: ['lock', 'slate'],
  sql: ['db', 'violet'],
  postgresql: ['db', 'blue'],
  fastapi: ['bolt', 'teal'],
  django: ['layers', 'green'],
  testing: ['quiz', 'amber'],
  'git-linux': ['branch', 'rose'],
  docker: ['box', 'blue'],
  cloud: ['cloud', 'slate'],
  'ci-cd': ['route', 'teal'],
  redis: ['stack', 'rose'],
  architecture: ['layers', 'violet'],
  coding: ['terminal', 'slate'],
  experience: ['person', 'amber']
} [id]);
export const empty = (title, body, i = 'book') => `<section class="empty panel">${badge(i,'slate')}<h3>${esc(title)}</h3><p>${esc(body)}</p></section>`;
export function syntax(s) {
  return esc(s).replace(/(&quot;.*?&quot;|&#39;.*?&#39;|\b(?:True|False|None|def|return|in|for|if|else|class|print|len|set|list|dict|range|int|str)\b|\b\d+\b)/g, token => `<span class="${token.startsWith('&')?'string':'keyword'}">${token}</span>`);
}

export function avatar(profile, large = false) {
  const initials = [profile.first_name, profile.last_name]
    .filter(Boolean).map(name => name.trim().charAt(0)).join('');
  const image = profile.photo_url
    ? `<img alt="" src="${esc(profile.photo_url)}">`
    : esc(initials);
  return `<span class="avatar${large?' large':''}" aria-hidden="true">${image}</span>`;
}
