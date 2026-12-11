import { demoProfile } from './model.js';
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
  subjectIcon,
  syntax
} from './ui.js';
import {
  state,
  completed,
  lessons,
  lastLesson,
  metrics,
  streak,
  active,
  mistakes,
  topic
} from './model.js';

const heading = (title, sub = '') => `<div class="pagehead"><h1>${title}</h1>${sub?'<p>'+sub+'</p>':''}</div>`;
export function summary() {
  const done = completed(),
    total = lessons().length;
  return `<section class="panel summary"><div class="summary-head"><h2>Прогресс обучения</h2>${link('stats',icon('arrow',18)+'<span class="sr">Открыть статистику</span>','roundlink')}</div>
 <div class="ringrow">${ring(pct(done,total),'Прогресс по доступным урокам')}<div><span class="muted">Изучено уроков</span><h3 class="count">${done} <small>из ${total}</small></h3><span class="minor">по доступной теории</span></div></div>
 <div class="pair"><div><i class="amber">${icon('flame',18)}</i><strong>${streak()}</strong><small>Дней подряд</small></div><div><i class="green">${icon('target',18)}</i><strong>${numPct(metrics().accuracy)}</strong><small>Точность ответов</small></div></div></section>`;
}
export function home() {
  const l = lastLesson(),
    i = lessons().indexOf(l) + 1,
    a = active()[0],
    wrong = mistakes().filter(e => !e.correct),
    rec = topic();
  return `<div class="pagehead homehead"><span class="eyebrow">${new Date().toLocaleDateString('ru-RU',{weekday:'long',day:'numeric',month:'long'})}</span><h1>Привет, ${esc(demoProfile.first_name)}!</h1></div>
 <div class="dashboard-grid"><section class="cover"><img src="cover.svg" alt=""><div class="cover-body"><span class="cover-tag">${icon('book',16)} Продолжить чтение</span><div class="cover-text"><small>Python <span> / </span> Урок ${i} из ${lessons().length}</small><h2>${esc(l.title)}</h2></div>${link('lesson/'+l.id,'Читать дальше '+icon('arrow',16),'cover-action')}</div></section>
 ${summary()}
 <section class="homeblock"><h2>Практика</h2><div class="panel rows">${a?row('quiz/'+a.id,'play','blue','Продолжить тест',mode(a)+' · '+a.answered+' из '+a.total+' ответов'):row('tests','quiz','blue','Выбрать тест','Тренировка или экзамен')}${row('mistakes','repeat','rose','Работа над ошибками','Вопросы для повторения','<b class="pill">'+wrong.length+'</b>')}</div></section>
 <section class="homeblock"><h2>Рекомендации</h2><div class="panel rows">${rec?.kind==='weak'?row('chapter/chapter-01','trend','violet',rec.name,'Стоит повторить · точность '+rec.ratio+'% за 30 дней'):row('mistakes','target','violet','Повторить трудные вопросы','По последним ошибкам')}${row('theory','layers','teal','Каталог теории',state.subjects.length+' предметов')}</div></section></div>`;
}
export function catalog() {
  return heading('Теория', 'Материалы для подготовки к собеседованию') + `<label class="search">${icon('search',20)}<input id="subject-search" type="search" value="${esc(state.query)}" placeholder="Поиск предмета" aria-label="Поиск предмета"></label><div id="subjects">${subjectRows()}</div>`;
}
export function subjectRows() {
  const found = state.subjects.filter(s => s.title.toLocaleLowerCase().includes(state.query.trim().toLocaleLowerCase()) || s.id.includes(state.query.trim().toLowerCase()));
  if (!found.length) return empty('Ничего не найдено', 'Попробуйте название предмета или технологии.', 'search');
  return [true, false].map(available => {
    const items = found.filter(s => Boolean(s.chapters.some(c => c.lessons.length)) === available);
    if (!items.length) return '';
    return `<div class="section-title"><h2>${available?'Доступно для изучения':'В программе'}</h2><small>${items.length}</small></div><div class="subjectgrid">${items.map(s=>{
 const list=s.chapters.flatMap(c=>c.lessons),done=list.filter(l=>state.reading.done[l.id]).length,n=pct(done,list.length);
 return link('subject/'+s.id,`${badge(...subjectIcon(s.id))}<div class="rowtext"><strong>${esc(s.title)}</strong><small>${available?done+' из '+list.length+' уроков':'Уроки готовятся · 0 доступно'}</small>${available?bar(n):''}</div><span class="subtail">${available?numPct(n):icon('lock',16)}</span>`,'panel subjectrow');}).join('')}</div>`;
  }).join('');
}
export function subject(id) {
  const s = state.subjects.find(x => x.id === id);
  if (!s) return empty('Предмет не найден', 'Вернитесь в каталог.');
  return `${badge(...subjectIcon(id))}${heading(esc(s.title),s.total+' исходных вопросов')}<h2>Главы</h2><div class="panel rows">${s.chapters.map((ch,i)=>ch.lessons.length?row('chapter/'+ch.id,'book','blue',ch.title,'Глава '+(i+1)+' · '+ch.lessons.length+' уроков'):`<div class="row unavailable">${badge('lock','slate')}<div class="rowtext"><strong>${esc(ch.title)}</strong><small>Глава ${i+1} · Готовится к публикации</small></div></div>`).join('')}</div>`;
}
export function chapter(id) {
  const ch = state.subjects.flatMap(s => s.chapters).find(x => x.id === id);
  if (!ch) return empty('Глава не найдена', 'Вернитесь в каталог.');
  return heading(esc(ch.title), 'Python · ' + ch.lessons.length + ' уроков') + `<div class="panel rows">${ch.lessons.map((l,i)=>{const done=state.reading.done[l.id],current=state.reading.lesson===l.id||Object.hasOwn(state.reading.parts,l.id);return row('lesson/'+l.id,done?'check':current?'book':'list',done?'green':current?'blue':'slate',l.title,'Урок '+(i+1)+' · '+(done?'Изучен':current?'В процессе':'Не начат'));}).join('')}</div>`;
}
export function reader(doc, index) {
  const c = doc.concepts[index],
    ex = c.example,
    all = lessons(),
    i = all.findIndex(x => x.id === doc.id),
    done = state.reading.done[doc.id];
  const snippet = ex.code ? ex : ex.snippet;
  const code = snippet ? `<div class="code"><div><small>${esc(snippet.language)}</small>${action('copy',icon('copy',16)+' Копировать','code-copy')}</div><pre><code>${syntax(snippet.code)}</code></pre>${ex.output!=null?'<footer><small>Вывод</small><pre>'+esc(ex.output)+'</pre></footer>':''}</div>` : '';
  return `<article class="reader"><div class="crumb">Python <span>/</span> Урок ${i+1} из ${all.length}</div>${heading(esc(doc.title),esc(doc.overview))}
 ${action('parts',`<span>${icon('list',19)} Содержание урока</span><b>${index+1} / ${doc.concepts.length} ${icon('chev',14)}</b>`,'outline section-control')}${bar(pct(index+1,doc.concepts.length))}
 <h2 class="concept-title">${esc(c.title)}</h2><p>${esc(c.explanation)}</p>${code}
 ${ex.scenario?'<p>'+esc(ex.scenario)+'</p>':''}${ex.outcome?'<p>'+esc(ex.outcome)+'</p>':''}<h3>По шагам</h3><p>${esc(ex.walkthrough)}</p>
 ${c.table?`<div class="tablewrap"><table><thead><tr>${c.table.columns.map(v=>'<th>'+esc(v)+'</th>').join('')}</tr></thead><tbody>${c.table.rows.map(r=>'<tr>'+r.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`:''}
 ${doc.id==='py-dict'&&index===0?'<figure class="diagram"><figcaption>Поиск по ключу</figcaption><div><b>Ключ</b><span>→</span><b>Хеш</b><span>→</span><b>Ячейка</b></div></figure>':''}
 <aside class="callout amber"><strong>${icon('warn',18)} Частая ошибка</strong><p>${esc(c.common_mistake)}</p></aside>
 <details><summary>Технические детали</summary><p>${esc(c.details)}</p></details><details><summary>Ответ на собеседовании</summary><p>${esc(c.interview.sample_answer)}</p><h3>${esc(c.interview.follow_up)}</h3><p>${esc(c.interview.follow_up_answer)}</p></details>
 <details><summary>Практика и источники</summary><p>${esc(doc.practice)}</p>${c.references.map(u=>`<a href="${esc(u)}" target="_blank" rel="noreferrer">${esc(new URL(u).hostname)} ↗</a>`).join('')}</details>
 <div class="reader-actions">${index<doc.concepts.length-1?action('part-next','Следующий раздел '+icon('arrow',16),'primary'):''}${action('complete-lesson',icon(done?'check':'flag',17)+(done?' Изучен · Снять отметку':' Отметить урок изученным'),done?'outline':'primary')}</div>
 <div class="split">${i?link('lesson/'+all[i-1].id,'← Предыдущий урок'):''}${i+1<all.length?link('lesson/'+all[i+1].id,'Следующий урок →'):''}</div></article>`;
}
