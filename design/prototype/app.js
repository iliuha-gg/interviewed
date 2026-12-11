import { demoProfile } from './model.js';
import { avatar } from './ui.js';
import {
  action,
  icon,
  link,
  empty,
  esc,
  badge
} from './ui.js';
import {
  state,
  stored,
  persist,
  sync,
  api,
  command,
  getAttempt,
  dateKey
} from './model.js';
import {
  home,
  catalog,
  subjectRows,
  subject,
  chapter,
  reader
} from './learn.js';
import {
  tests,
  quiz,
  configure,
  pool,
  results,
  mistakePage
} from './quiz.js';
import {
  stats,
  profile
} from './insights.js';

const $ = s => document.querySelector(s),
  main = $('main'),
  sheet = $('dialog'),
  media = matchMedia('(prefers-color-scheme: dark)');
let currentDoc = null,
  currentPart = 0,
  currentQuestion = null,
  epoch = 0,
  busy = false,
  toastTimer;
const memory = new Map(),
  route = () => location.hash.slice(1).split('/').map(decodeURIComponent),
  go = path => {
    location.hash = path;
  };
const tabs = [
  ['home', 'home', 'Главная'],
  ['theory', 'book', 'Теория'],
  ['tests', 'quiz', 'Тесты'],
  ['stats', 'stats', 'Статистика']
];
const tabFor = v => ['theory', 'chapter', 'lesson', 'subject'].includes(v) ? 'theory' : ['tests', 'result', 'review', 'config', 'quiz', 'mistakes'].includes(v) ? 'tests' : v === 'stats' ? 'stats' : 'home';

function applyTheme(v) {
  state.appearance = v;
  persist('theme', v);
  document.documentElement.dataset.appearance = v === 'auto' ? (media.matches ? 'dark' : 'light') : v;
}
applyTheme(stored('theme', 'auto'));
media.addEventListener('change', () => applyTheme(state.appearance));

function toast(msg) {
  const n = $('#notice');
  n.textContent = msg;
  n.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => n.classList.remove('show'), 2200);
}

function modal(heading, body) {
  if (sheet.open) sheet.close();
  sheet.innerHTML = `<div class="handle"></div><header><h2 id="sheet-title">${heading}</h2>${action('dismiss',icon('close',18),'iconbtn','aria-label="Закрыть"')}</header>${body}`;
  sheet.showModal();
}

function back() {
  if (sheet.open) {
    sheet.close();
    return;
  }
  if (history.state?.study) history.back();
  else go(tabFor(route()[0]) === 'home' ? 'home' : tabFor(route()[0]));
}

function shell(v) {
  const top = tabs.some(t => t[0] === v),
    focus = ['lesson', 'quiz', 'review'].includes(v);
  document.body.classList.toggle('focused', focus);
  $('#top').innerHTML = `<div class="topinner">${top?`<a href="#home" class="brand"><span class="mark">${icon('layers',23)}</span><strong>Интервью</strong></a><span class="brandcourse">Python Backend</span>`:action('back',icon('back',18)+' Назад','backbtn')}<div class="topright">${top?'<span class="demo-label">Демо</span>':''}${!top?'<span class="toplabel">Python Backend</span>':''}${link('profile',avatar(demoProfile)+'<span class="sr">Открыть профиль</span>','avatarbtn')}</div></div>`;
  $('#tabs').innerHTML = tabs.map(([id, i, s]) => `<a href="#${id}" ${tabFor(v)===id?'aria-current="page"':''}>${icon(i,22)}<span>${s}</span></a>`).join('');
  const tg = window.Telegram?.WebApp?.BackButton;
  if (tg) {
    tg.offClick(back);
    tg.onClick(back);
    if (top) tg.hide();
    else tg.show();
  }
}

function showState(type) {
  if (type === 'loading') {
    main.innerHTML = '<div class="sr" role="status">Загрузка</div><div class="skeleton"></div><div class="skeleton short"></div>';
    return;
  }
  const data = {
    offline: ['Нет подключения', 'Проверьте сеть и повторите загрузку.', 'wifi'],
    error: ['Не удалось загрузить экран', 'Можно повторить запрос.', 'warn'],
    empty: ['Вы пока не начинали обучение', 'Откройте первый урок Python.', 'book']
  } [type];
  main.innerHTML = '<div class="narrow">' + empty(...data) + (type === 'empty' ? link('theory', 'К теории', 'primary wide') : action('retry', 'Попробовать снова', 'primary wide')) + '</div>';
}
async function render(scroll = true) {
  main.removeAttribute("data-rendered");
  const stamp = ++epoch,
    [v = 'home', id, arg] = route(),
    name = v || 'home';
  if (sheet.open) sheet.close();
  shell(name);
  let html = '';
  try {
    if (!state.subjects.length) {
      showState('loading');
      await sync();
    }
    if (stamp !== epoch) return;
    if (name === 'home') html = home();
    else if (name === 'theory') html = catalog();
    else if (name === 'subject') html = subject(id);
    else if (name === 'chapter') html = chapter(id);
    else if (name === 'lesson') {
      if (!memory.has(id)) {
        showState('loading');
        memory.set(id, await api('lesson/' + id));
      }
      if (stamp !== epoch) return;
      currentDoc = memory.get(id);
      const index = currentDoc.concepts.findIndex(c => c.id === arg);
      currentPart = index >= 0 ? index : Math.min(state.reading.parts[id] || 0, currentDoc.concepts.length - 1);
      state.reading.lesson = id;
      state.reading.parts[id] = currentPart;
      persist('reading', state.reading);
      html = reader(currentDoc, currentPart);
    } else if (name === 'tests') html = tests();
    else if (name === 'config') {
      if (!state.config || state.config.kind !== id) state.config = {
        kind: id,
        count: Math.min(10, pool(id)),
        mode: id === 'course' ? 'exam' : 'practice'
      };
      html = configure(id);
    } else if (name === 'quiz' || name === 'review') {
      const a = getAttempt(id);
      if (!a) throw Error();
      if (name === 'quiz' && a.finished) {
        go('result/' + id);
        return;
      }
      if (name === 'review' && !a.finished) {
        go('quiz/' + id);
        return;
      }
      const pos = name === 'review' ? Number(arg || 0) : a.pos;
      const q = await api('question/' + id + '/' + pos);
      if (stamp !== epoch) return;
      currentQuestion = q;
      html = quiz(a, q, name === 'review');
    } else if (name === 'result') {
      const a = getAttempt(id);
      if (!a) throw Error();
      if (!a.finished) {
        go('quiz/' + id);
        return;
      }
      html = results(a);
    } else if (name === 'stats') html = stats();
    else if (name === 'profile') html = profile();
    else if (name === 'mistakes') html = mistakePage();
    else if (name === 'state') {
      showState(id);
      main.dataset.rendered = location.hash;
      window.scrollTo(0, 0);
      if (id === 'loading') main.insertAdjacentHTML('beforeend', action('retry', 'К главной', 'outline'));
      return;
    } else html = empty('Экран не найден', 'Выберите раздел в нижней навигации.');
    if (stamp !== epoch) return;
    main.innerHTML = html;
    main.dataset.rendered = location.hash;
    document.title = (main.querySelector('h1')?.textContent || 'Главная') + ' · Интервью';
    if (scroll) {
      window.scrollTo(0, 0);
      main.focus({
        preventScroll: true
      });
    }
  } catch {
    if (stamp === epoch) {
      showState(navigator.onLine ? 'error' : 'offline');
    }
  }
}
async function move(a, pos) {
  await command({
    op: 'move',
    id: a.id,
    pos
  });
  state.selection = null;
  await render();
}

function parts() {
  modal('Содержание урока', currentDoc.concepts.map((c, i) => action('part/' + i, '<span>' + esc(c.title) + '</span>' + (i === currentPart ? icon('check') : icon('chev', 16)), 'sheetrow')).join(''));
}

function gotoPart(i) {
  const c = currentDoc.concepts[i];
  if (c) {
    sheet.close();
    go('lesson/' + currentDoc.id + '/' + c.id);
  }
}
async function perform(key) {
  const [op, n] = key.split('/'), [page, id] = route(), a = getAttempt(id);
  switch (op) {
    case 'back':
      back();
      return;
    case 'dismiss':
      sheet.close();
      return;
    case 'retry':
      if (page === 'state') {
        go('home');
        return;
      }
      await sync();
      break;
    case 'demo-states':
      modal('Состояния интерфейса', [
        ['loading', 'Загрузка'],
        ['empty', 'Нет данных'],
        ['offline', 'Без сети'],
        ['error', 'Ошибка']
      ].map(([v, l]) => link('state/' + v, l + icon('chev', 15), 'sheetrow')).join(''));
      return;
    case 'theme':
      applyTheme(n);
      break;
    case 'period':
      state.period = Number(n);
      break;
    case 'filter':
      state.filter = n;
      break;
    case 'parts':
      parts();
      return;
    case 'part-next':
      gotoPart(currentPart + 1);
      return;
    case 'part':
      gotoPart(Number(n));
      return;
    case 'copy': {
      const ex = currentDoc.concepts[currentPart].example;
      await navigator.clipboard.writeText(ex.code || ex.snippet.code);
      toast('Код скопирован');
      return;
    }
    case 'complete-lesson':
      if (state.reading.done[id]) delete state.reading.done[id];
      else state.reading.done[id] = dateKey(new Date());
      persist('reading', state.reading);
      toast(state.reading.done[id] ? 'Урок отмечен как изученный' : 'Отметка снята');
      break;
    case 'count':
      state.config.count = Number(n);
      break;
    case 'mode':
      state.config.mode = n;
      break;
    case 'start': {
      const c = state.config,
        count = Number($('#custom-count').value);
      if (!Number.isInteger(count) || count < 1 || count > pool(c.kind)) {
        toast('Введите число от 1 до ' + pool(c.kind));
        return;
      }
      const item = await command({
        op: 'start',
        ...c,
        count
      });
      go('quiz/' + item.id);
      return;
    }
    case 'option':
      state.selection = n;
      main.innerHTML = quiz(a, currentQuestion);
      main.querySelector('[data-do="option/' + n + '"]')?.focus({
        preventScroll: true
      });
      return;
    case 'confirm':
      await command({
        op: 'answer',
        id,
        key: currentQuestion.key,
        option: state.selection
      });
      state.selection = null;
      break;
    case 'next':
      await move(a, a.pos + 1);
      return;
    case 'previous':
      await move(a, a.pos - 1);
      return;
    case 'review-prev':
      go('review/' + id + '/' + (currentQuestion.pos - 1));
      return;
    case 'positions':
      modal('Вопросы теста', '<p class="muted">✓ — подтверждён, ↷ — пропущен.</p><div class="positions">' + Array.from({
        length: a.total
      }, (_, i) => action('position/' + i, String(i + 1) + (currentQuestion.answered.includes(i) ? ' ✓' : currentQuestion.skipped.includes(i) ? ' ↷' : ''), i === currentQuestion.pos ? 'chosen' : '')).join('') + '</div>');
      return;
    case 'position':
      sheet.close();
      if (page === 'review') go('review/' + id + '/' + n);
      else await move(a, Number(n));
      return;
    case 'finish':
      modal('Сдать тест?', `<p>Подтверждено ${a.answered} из ${a.total}. ${a.total>a.answered?'Без ответа останется '+(a.total-a.answered)+'.':''}</p>${action('submit','Сдать и увидеть результат','primary wide')}${action('dismiss','Продолжить тест','outline wide')}`);
      return;
    case 'submit':
      await command({
        op: 'finish',
        id
      });
      go('result/' + id);
      return;
    case 'retake': {
      const count = Math.min(a.total, pool(a.kind));
      if (!count) {
        go('mistakes');
        return;
      }
      const item = await command({
        op: 'start',
        kind: a.kind,
        count,
        mode: a.mode
      });
      go('quiz/' + item.id);
      return;
    }
    case 'review-errors':
      modal('Разбор ошибок', a.events.filter(e => !e.correct).map(e => link('review/' + id + '/' + e.position, esc(e.prompt) + icon('chev', 16), 'sheetrow')).join(''));
      return;
    default:
      return;
  }
  await render(false);
  const control = Array.from(main.querySelectorAll('[data-do]')).find(el => el.dataset.do === key);
  control?.focus({
    preventScroll: true
  });
}
document.addEventListener('click', async e => {
  const b = e.target.closest('[data-do]');
  if (!b || busy) return;
  busy = true;
  try {
    await perform(b.dataset.do);
  } catch {
    toast('Не удалось выполнить действие. Повторите попытку.');
  } finally {
    busy = false;
  }
});
document.addEventListener('input', e => {
  if (e.target.id === 'subject-search') {
    state.query = e.target.value;
    $('#subjects').innerHTML = subjectRows();
  }
  if (e.target.id === 'custom-count') {
    state.config.count = Number(e.target.value);
    document.querySelectorAll('.chip').forEach(b => b.classList.toggle('chosen', b.dataset.do === 'count/' + e.target.value));
  }
});
document.addEventListener('change', e => {
  if (e.target.id === 'mistake-subject') {
    state.subjectFilter = e.target.value;
    render(false);
  }
});
sheet.addEventListener('click', e => {
  if (e.target === sheet) {
    const r = sheet.getBoundingClientRect();
    if (e.clientY < r.top || e.clientY > r.bottom || e.clientX < r.left || e.clientX > r.right) sheet.close();
  }
});
window.addEventListener('hashchange', () => {
  history.replaceState({
    study: true
  }, '');
  state.selection = null;
  render();
});
window.addEventListener('offline', () => {
  ++epoch;
  showState('offline');
});
window.addEventListener('online', () => render());
render();
