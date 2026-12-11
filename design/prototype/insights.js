import { demoProfile } from './model.js';
import { avatar } from './ui.js';
import {
  state,
  metrics,
  activity,
  completed,
  lessons,
  attempts,
  streak,
  ago,
  dateKey,
  dateLabel,
  topic
} from './model.js';
import {
  action,
  icon,
  esc,
  link,
  badge,
  row,
  bar,
  pct,
  numPct,
  kindName,
  mode,
  empty
} from './ui.js';
import {
  title
} from './quiz.js';

function trend(points) {
  const used = points.filter(p => p.value != null);
  if (!used.length) return empty('Пока нет оценок', 'Завершите тест, чтобы увидеть динамику.', 'trend');
  const coords = used.map(p => [32 + (p.i / Math.max(1, points.length - 1)) * 252, 100 - p.value * .8]);
  const line = coords.map(p => p.join(',')).join(' ');
  return `<svg class="trend" viewBox="0 0 300 128" role="img" aria-label="Динамика точности в процентах">${[0,50,100].map(v=>`<text x="0" y="${103-v*.8}">${v}</text><path d="M32 ${100-v*.8}h252"/>`).join('')}<polygon points="${coords[0][0]},100 ${line} ${coords.at(-1)[0]},100"/><polyline points="${line}"/>${coords.map(([x,y])=>`<circle cx="${x}" cy="${y}" r="3"/>`).join('')}<text x="32" y="123">${points[0].label}</text><text x="284" y="123" text-anchor="end">${points.at(-1).label}</text></svg><details><summary>Значения графика</summary>${used.map(p=>`<div class="statline"><span>${p.label}</span><b>${p.value}%</b></div>`).join('')}</details>`;
}
export function stats() {
  const period = state.period,
    m = metrics(period),
    days = activity(),
    first = [...days.keys()].sort()[0];
  const n = period || Math.max(7, Math.round((new Date(dateKey(new Date())) - new Date(first)) / 86400000) + 1),
    step = Math.ceil(n / 8);
  const points = [],
    cells = [];
  let bucket;
  for (let i = 0; i < n; i++) {
    const day = ago(n - 1 - i),
      key = dateKey(day),
      p = days.get(key),
      label = day.toLocaleDateString('ru-RU', {
        day: 'numeric',
        month: 'short'
      });
    if (i % step === 0) {
      bucket = {
        i: points.length,
        label,
        yes: 0,
        total: 0,
        value: null
      };
      points.push(bucket);
    }
    if (p) {
      bucket.yes += p.right;
      bucket.total += p.answered;
      bucket.value = pct(bucket.yes, bucket.total);
    }
    cells.push(`<span class="cell l${p?Math.min(3,Math.ceil((p.answered+p.lessons)/4)):0}" title="${label}: ${p?.answered||0} ответов, ${p?.lessons||0} уроков"></span>`);
  }
  const history = attempts().filter(a => a.finished && (!period || dateKey(new Date(a.finished * 1000)) >= dateKey(ago(period - 1))));
  const rec = topic();
  return `${title('Статистика')}<div class="segment period">${[[7,'7 дней'],[30,'30 дней'],[90,'90 дней'],[0,'Всё время']].map(([v,s])=>action('period/'+v,s,period===v?'on':'','aria-pressed="'+(period===v)+'"')).join('')}</div>
 <div class="statsgrid"><section class="panel chartcard"><div class="summary-head"><h2>Точность ответов</h2>${badge('target','teal')}</div><div class="bigmetric">${numPct(m.accuracy)}</div><p class="muted">${m.right} из ${m.ev.length} ответов верно</p>${trend(points)}</section>
 <section class="panel chartcard"><div class="summary-head"><h2>Активность</h2>${badge('calendar','violet')}</div><div class="bigmetric">${streak()} <small>дн. подряд</small></div><p class="muted">Уроки и ответы по дням</p><div class="weekday" aria-hidden="true">${['Пн','Вт','Ср','Чт','Пт','Сб','Вс'].map(x=>'<span>'+x+'</span>').join('')}</div><div class="calendar" role="img" aria-label="Активных дней за период: ${points.length&&Array.from(days.keys()).filter(k=>k>=dateKey(ago(n-1))).length}">${'<i></i>'.repeat((ago(n-1).getDay()+6)%7)}${cells.join('')}</div><div class="legend"><span>Меньше</span><i class="cell l0"></i><i class="cell l1"></i><i class="cell l2"></i><i class="cell l3"></i><span>Больше</span></div></section>
 <section class="panel chartcard"><h2>Покрытие банка</h2><div class="bigmetric">${String(m.coverage??0).replace('.',',')}<small>%</small></div><p>${m.unique} из ${m.bank} исходных вопросов за период</p>${bar(m.coverage)}<div class="statline"><span>Теория за всё время</span><b>${completed()} из ${lessons().length} · ${numPct(pct(completed(),lessons().length))}</b></div></section>
 <section class="panel chartcard"><h2>По предметам</h2><div class="statline"><span>Python</span><b>${numPct(m.accuracy)}</b></div>${bar(m.accuracy||0)}<p class="minor">По другим предметам пока нет ответов.</p><h3>Сильные и слабые темы</h3><p>${rec?(rec.kind==='weak'?'Стоит повторить':'Сильная тема')+' · '+rec.name:'Пока недостаточно выраженных различий'}</p><small class="muted">${rec?rec.unique+' уникальных вопросов · '+rec.ratio+'% верно за последние 30 дней.':'Оценка появится после достаточного количества ответов.'}</small></section></div>
 <h2>История тестов</h2><div class="panel rows">${history.length?history.map(a=>row('result/'+a.id,'quiz',a.mode==='exam'?'violet':'blue',kindName(a.kind)+' · '+mode(a),dateLabel(a.finished)+' · '+a.total+' вопросов','<b>'+numPct(pct(a.events.filter(e=>e.correct).length,a.total))+'</b>')).join(''):'<p class="inset">За этот период нет сданных тестов.</p>'}</div>`;
}
export function profile() {
  return `<div class="narrow">${title('Профиль')}<div class="panel profile">${avatar(demoProfile,true)}<h2>${esc(demoProfile.first_name)} ${esc(demoProfile.last_name)}</h2><p>@${esc(demoProfile.username)} · Демо-профиль Telegram</p></div><h2>Оформление</h2><div class="panel rows">${[['auto','auto','Как в системе'],['light','sun','Светлая тема'],['dark','moon','Тёмная тема']].map(([v,i,s])=>action('theme/'+v,badge(i,'slate')+'<span class="rowtext">'+s+'</span>'+(state.appearance===v?icon('check'):' '),'row','aria-pressed="'+(state.appearance===v)+'"')).join('')}</div>
 <h2>Моё обучение</h2><div class="panel rows">${row('stats','stats','blue','Персональная статистика',completed()+' из '+lessons().length+' уроков')}${row('mistakes','repeat','rose','Мои ошибки','Повторение и разбор')}</div><h2>Демонстрация</h2>${action('demo-states','Состояния интерфейса '+icon('chev',16),'outline wide')}</div>`;
}
