import {
  state,
  active,
  attempts,
  mistakes,
  metrics,
  dateLabel,
  duration
} from './model.js';
import {
  icon,
  link,
  badge,
  row,
  esc,
  bar,
  ring,
  action,
  pct,
  numPct,
  mode,
  empty,
  kindName,
  syntax
} from './ui.js';

export const title = (s, n = '') => `<div class="pagehead"><h1>${esc(s)}</h1>${n?'<p>'+esc(n)+'</p>':''}</div>`;
export function tests() {
  const s = state.subjects.find(s => s.id === 'python'),
    open = active(),
    errors = mistakes().filter(e => !e.correct),
    last = attempts().find(a => a.finished && a.kind === 'subject');
  return title('Тесты', 'Тренировки и экзамены') + `<div class="testgrid"><section><h2>В процессе</h2><div class="panel rows">${open.length?open.map(a=>row('quiz/'+a.id,'play','blue',kindName(a.kind)+' · '+mode(a),a.answered+' из '+a.total+' ответов', '<b class="pill">'+numPct(pct(a.answered,a.total))+'</b>')).join(''):'<p class="inset muted">Нет незавершённых тестов</p>'}</div>
 <h2>По предметам</h2><div class="panel rows">${row('config/subject','code','blue','Python',s.main+' вопросов · '+(last?'Последний итог '+numPct(pct(last.events.filter(e=>e.correct).length,last.total)):'Пока нет результатов'))}</div></section>
 <section><h2>Другие форматы</h2><div class="panel rows">${row('config/course','layers','violet','Экзамен по курсу',s.main+' доступных вопросов')}${row('mistakes','repeat','rose','Работа над ошибками','Для повторения · '+errors.length)}${row('config/extra','bolt','amber','Дополнительная практика',s.extra+' заданий вне основного теста')}</div></section></div>`;
}
export function pool(kind) {
  return kind === 'review' ? mistakes().filter(e => !e.correct).length : state.subjects.reduce((n, s) => n + (kind === 'extra' ? s.extra : s.main), 0);
}
export function configure(kind) {
  if (!['subject', 'course', 'extra', 'review'].includes(kind)) return empty('Формат не найден', 'Откройте каталог тестов.');
  const max = pool(kind),
    c = state.config;
  return `<div class="narrow">${title('Настройка теста',kindName(kind))}<div class="panel settings"><label for="subject-choice">Предмет</label><select id="subject-choice">${kind==='course'?'<option>Все доступные предметы</option>':state.subjects.map(s=>`<option ${s.id==='python'?'selected':'disabled'}>${esc(s.title)}${s.id==='python'?'':' · пока нет заданий'}</option>`).join('')}</select>
 <fieldset><legend>Количество вопросов</legend><div class="chips">${[...new Set([10,20,30,50,100].filter(n=>n<max))].map(n=>action('count/'+n,String(n),c.count===n?'chip chosen':'chip')).join('')}${action('count/'+max,'Все · '+max,c.count===max?'chip chosen':'chip')}</div><label class="inline-label">Своё количество<input id="custom-count" type="number" min="1" max="${max}" value="${c.count}" inputmode="numeric"></label></fieldset>
 <fieldset><legend>Режим</legend>${['practice','exam'].filter(m=>kind!=='review'||m==='practice').map(m=>action('mode/'+m,`${badge(m==='exam'?'clock':'bulb',m==='exam'?'violet':'blue')}<span class="rowtext"><strong>${m==='exam'?'Экзамен':'Тренировка'}</strong><small>${m==='exam'?'Разбор после сдачи всего теста':'Ответ и объяснение сразу после выбора'}</small></span><i class="radio"></i>`,'mode '+(c.mode===m?'selected':''),'aria-pressed="'+(c.mode===m)+'"')).join('')}</fieldset></div>
 ${action('start','Начать тест '+icon('arrow',18),'primary wide',max?'':'disabled')}</div>`;
}
export function quiz(a, q, review = false) {
  const confirmed = q.selected != null,
    sel = confirmed ? q.selected : state.selection,
    f = q.feedback;
  const options = q.options.map((o, i) => {
    const good = f && f.right === o.id,
      bad = f && confirmed && q.selected === o.id && !good;
    const label = good ? 'Верный ответ' : bad ? 'Ваш ответ · Ошибка' : confirmed && o.id === sel ? 'Ваш ответ' : '';
    return action('option/' + o.id, `<span class="letter">${good?icon('check',16):bad?icon('close',16):'АБВГД'[i]}</span><span>${esc(o.text)}${label?'<small>'+label+'</small>':''}</span>`, 'option ' + (good ? 'correct' : bad ? 'incorrect' : o.id === sel ? 'selected' : ''), `aria-pressed="${o.id===sel}" ${confirmed||review?'disabled':''}`);
  }).join('');
  const left = a.total - a.answered;
  return `<div class="narrow quiz"><div class="quiz-meta"><span>${badge(review?'list':a.mode==='exam'?'clock':'quiz','blue')}${review?'Разбор ответов':mode(a)}</span>${action('positions',icon('list',18)+' Вопросы','textbtn')}</div>
 <div class="question-step"><span>Вопрос ${q.pos+1} из ${a.total}</span><small>${review?'Сдано':'Ответов: '+a.answered}</small></div>${bar(pct(a.answered,a.total))}
 ${(!confirmed&&(review||q.skipped?.includes(q.pos)))?'<p class="skip-status">Вопрос пропущен</p>':''}<h1>${esc(q.prompt)}</h1>${q.code?`<div class="code"><div><small>${esc(q.code.language)}</small></div><pre><code>${syntax(q.code.code)}</code></pre></div>`:''}
 <div class="options">${options}</div>${f?`<div class="explanation"><h3>${icon('bulb',18)} Разбор</h3>${confirmed&&q.selected!==f.right?'<p>'+esc(f.why[q.selected])+'</p>':''}<p>${esc(f.why[f.right])}</p>${link('lesson/'+f.lesson+'/'+f.concept,'Открыть теорию '+icon('arrow',16))}</div>`:confirmed?'<p class="quietnote">Ответ сохранён. Разбор откроется после сдачи.</p>':''}
 ${review?(q.pos<a.total-1?link('review/'+a.id+'/'+(q.pos+1),'Следующий ответ '+icon('arrow',18),'primary wide'):link('result/'+a.id,'К результатам','primary wide')):confirmed?(q.pos<a.total-1?action('next','Следующий вопрос '+icon('arrow',18),'primary wide'):action('finish','Сдать тест','primary wide')):action('confirm','Подтвердить ответ','primary wide',sel?'':'disabled')}
 <div class="split">${q.pos?action(review?'review-prev':'previous','← Назад','textbtn'):''}${!confirmed&&!review&&q.pos<a.total-1?action('next','Пропустить →','textbtn'):''}${!review?action('finish',left?'Сдать досрочно':'Сдать тест','textbtn'):''}</div></div>`;
}
export function results(a) {
  const right = a.events.filter(e => e.correct).length,
    bad = a.answered - right,
    skipped = a.total - a.answered;
  return `<div class="narrow">${title('Результат',mode(a)+' · '+kindName(a.kind))}<section class="panel result">${ring(pct(right,a.total),'Итоговый балл')}<h2>Тест завершён</h2><p>${a.total} вопросов <span>·</span> ${duration(Math.max(0,a.finished-a.started))}</p><div class="distribution">${[[right,'Верно','green'],[bad,'Ошибки','rose'],[skipped,'Пропущено','slate']].map(([n,l,c])=>`<div class="${c}"><b>${n}</b><small>${l}</small></div>`).join('')}</div></section>
 ${bad?action('review-errors','Разобрать ошибки '+icon('arrow',17),'primary wide'):''}${link('review/'+a.id+'/0','Посмотреть все ответы','outline wide')}${action('retake','Пройти ещё раз','outline wide')}</div>`;
}
export function mistakePage() {
  const all = mistakes(),
    activeCount = all.filter(e => !e.correct).length;
  const items = all.filter(e => ['all', 'python'].includes(state.subjectFilter) && (state.filter === 'active' ? !e.correct : state.filter === 'resolved' ? e.correct : e.wrong >= 2));
  return `<div class="narrow">${title('Мои ошибки','Основной банк вопросов')}<div class="panel mistake-summary">${badge('repeat','rose')}<div><strong>${activeCount}</strong><small>Для повторения</small></div><div><strong>${all.length-activeCount}</strong><small>Исправлено</small></div></div>
 ${link('config/review','Начать повторение '+icon('arrow',17),activeCount?'primary wide':'hidden')}
 <label class="inline-label">Предмет<select id="mistake-subject"><option value="all">Все предметы</option>${state.subjects.map(s=>`<option value="${s.id}" ${state.subjectFilter===s.id?'selected':''}>${esc(s.title)}</option>`).join('')}</select></label>
 <div class="segment">${[['active','Активные'],['resolved','Исправлены'],['frequent','Частые']].map(([id,s])=>action('filter/'+id,s,state.filter===id?'on':'','aria-pressed="'+(state.filter===id)+'"')).join('')}</div>
 ${items.length?'<div class="panel rows">'+items.map(e=>row('lesson/'+e.lesson+'/'+e.concept,'book',e.correct?'green':'rose',e.prompt,'Ошибок: '+e.wrong+' · К теории')).join('')+'</div>':empty('Список пуст','Здесь появятся вопросы выбранной категории.','check')}</div>`;
}
