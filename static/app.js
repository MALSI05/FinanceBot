const cats=['Еда','Транспорт','Учёба','Развлечения','Другое'];
const colors=['#53dfb2','#849cff','#ffc777','#d49aff','#ff889c'];
const tg=window.Telegram?.WebApp;
tg?.ready();tg?.expand();
const $=id=>document.getElementById(id);
const key='financebot-v1';
let data={operations:[],goals:[],messages:[],limit:0};
const remote=Boolean(tg?.initData);
const telegramWithoutSession=Boolean(tg?.platform && tg.platform!=='unknown' && !remote);
let busy=false, loaded=!remote&&!telegramWithoutSession;
try{if(!remote){
  const saved=JSON.parse(localStorage.getItem(key));
  if(saved) data={...data,...saved};
}}catch{}
const save=()=>{if(!remote)localStorage.setItem(key,JSON.stringify(data));};
async function exchange(action={type:'get'}){
  const response=await fetch('/api/sync',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({initData:tg.initData,action})});
  const result=await response.json();
  if(!response.ok)throw new Error(result.error||'Не удалось загрузить данные');
  data=result; loaded=true;
}
function status(text){$('syncStatus').textContent=text;}
async function refresh(){
  if(!remote||busy)return;
  busy=true;
  try{await exchange();status('Синхронизация включена');render();}
  catch{status('Нет связи с сервером FinanceBot. Проверь запуск приложения.');}
  finally{busy=false;}
}
async function commit(action,local){
  if(busy||!loaded){status('Дождись подключения к серверу.');return false;}
  if(!remote){local();save();render();return true;}
  busy=true;
  try{await exchange(action);status('Синхронизировано');render();return true;}
  catch(e){status('Ошибка сохранения: '+e.message);return false;}
  finally{busy=false;}
}
const fmt=n=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(n)+' ₸';
const sum=(kind,list=data.operations)=>list.filter(x=>x.kind===kind).reduce((a,x)=>a+Number(x.amount),0);
const monthKey=d=>{const v=new Date(d);return v.getFullYear()+'-'+v.getMonth()};
const monthly=()=>data.operations.filter(x=>monthKey(x.date)===monthKey(new Date()));
function element(tag,cls,txt){const e=document.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e;}
function row(label,value,cls=''){const r=element('div','row');r.append(element('span','',label),element('b',cls,value));return r;}
function showOps(target,list){
  target.replaceChildren();
  if(!list.length){target.append(element('p','empty','Операций пока нет. Добавь первую.'));return;}
  list.forEach(x=>target.append(row(x.category+' · '+new Date(x.date).toLocaleDateString('ru-RU'),(x.kind==='income'?'+':'−')+fmt(x.amount),x.kind==='income'?'positive':'negative')));
}
function categoryTotals(list=data.operations){return cats.map(c=>list.filter(x=>x.kind==='expense'&&x.category===c).reduce((a,x)=>a+Number(x.amount),0));}
function render(){
  const income=sum('income'),expense=sum('expense');
  $('period').textContent=new Date().toLocaleDateString('ru-RU',{month:'long',year:'numeric'}).toUpperCase();
  $('balance').textContent=fmt(income-expense);$('income').textContent=fmt(income);$('expense').textContent=fmt(expense);
  $('chart').replaceChildren();$('legend').replaceChildren();
  categoryTotals().forEach((s,i)=>{
    if(!s)return;
    const bar=element('span');bar.style.width=(s/expense*100)+'%';bar.style.background=colors[i];$('chart').append(bar);
    const r=row(cats[i],fmt(s));const dot=element('i','dot');dot.style.background=colors[i];r.firstChild.prepend(dot);$('legend').append(r);
  });
  if(!expense)$('legend').append(element('p','empty','Добавь расход, чтобы увидеть категории.'));
  showOps($('recent'),data.operations.slice(0,3));showOps($('allOps'),data.operations);
  $('goalList').replaceChildren();
  data.goals.forEach((g,i)=>{
    const box=element('div','goalCard'), saved=Number(g.saved||0);
    box.append(row(g.name,fmt(g.amount)),element('small','',fmt(saved)+' из '+fmt(g.amount)));
    const track=element('div','progress'),fill=element('span');fill.style.width=Math.min(100,saved/g.amount*100)+'%';track.append(fill);
    const button=element('button','secondary','Пополнить цель');button.onclick=()=>{goalIndex=i;$('progressForm').reset();$('goalDialog').showModal();};
    box.append(track,button);$('goalList').append(box);
  });
  if(!data.goals.length)$('goalList').append(element('p','empty','Создай первую цель.'));
  const sums=categoryTotals(monthly()),max=Math.max(...sums);
  $('tipText').textContent=max?'В этом месяце больше всего потрачено на «'+cats[sums.indexOf(max)]+'» — '+fmt(max)+'. Попробуй установить лимит для этой категории.':'Добавь расходы, чтобы получить персональный совет.';
  $('limitStatus').textContent=data.limit?'За месяц потрачено '+fmt(sum('expense',monthly()))+' из '+fmt(data.limit)+'. Осталось по лимиту '+fmt(data.limit-sum('expense',monthly()))+'.':'Лимит пока не установлен.';
  renderMessages();
}
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('[data-tab]').forEach(x=>x.classList.toggle('active',x===b));
  document.querySelectorAll('.page').forEach(x=>x.hidden=x.id!==b.dataset.tab);
});
let kind='income',step=1,goalIndex=0;
function displayStep(){
  [1,2,3].forEach(n=>$('step'+n).hidden=n!==step);
  $('stepLabel').textContent='ШАГ '+step+' ИЗ 3';$('back').hidden=step===1;
  $('next').textContent=step===3?'Сохранить':'Далее';
}
document.querySelectorAll('[data-kind]').forEach(b=>b.onclick=()=>{
  kind=b.dataset.kind;step=1;$('entryForm').reset();
  $('entryTitle').textContent=kind==='income'?'Новый доход':'Новый расход';
  $('category').replaceChildren();
  (kind==='income'?['Зарплата','Стипендия','Подарок','Другое']:cats).forEach(c=>$('category').append(element('option','',c)));
  displayStep();$('entry').showModal();
});
$('close').onclick=()=>$('entry').close();
$('back').onclick=()=>{if(step>1){step--;displayStep();}};
$('entryForm').onsubmit=async e=>{
  e.preventDefault();const amount=Number($('amount').value);
  if(step===1&&(!Number.isFinite(amount)||amount<1)){$('amount').reportValidity();return;}
  if(step<3){step++;if(step===3)$('confirmText').textContent=(kind==='income'?'Доход':'Расход')+' · '+fmt(amount)+' · '+$('category').value;displayStep();return;}
  const category=$('category').value;
  if(await commit({type:'operation',kind,amount,category},()=>data.operations.unshift({kind,amount,category,date:new Date().toISOString()})))$('entry').close();
};
$('goalForm').onsubmit=async e=>{
  e.preventDefault();const f=new FormData(e.target),name=String(f.get('name')).trim(),amount=Number(f.get('amount'));
  if(!name||!Number.isFinite(amount)||amount<1)return;
  const form=e.target;
  if(await commit({type:'goal',name,amount},()=>data.goals.push({name,amount,saved:0})))form.reset();
};
$('cancelGoal').onclick=()=>$('goalDialog').close();
$('progressForm').onsubmit=async e=>{
  e.preventDefault();const n=Number(new FormData(e.target).get('amount'));
  if(!Number.isFinite(n)||n<1)return;
  const goal=data.goals[goalIndex];
  if(await commit({type:'progress',id:goal.id,amount:n},()=>goal.saved=Number(goal.saved||0)+n))$('goalDialog').close();
};
$('limitForm').onsubmit=async e=>{
  e.preventDefault();const n=Number(new FormData(e.target).get('limit'));
  if(!Number.isFinite(n)||n<1)return;const form=e.target;
  if(await commit({type:'limit',amount:n},()=>data.limit=n))form.reset();
};
const prompts=['Баланс','Доходы за месяц','Расходы за месяц','Остаток за месяц','Расходы на еду','Расходы на транспорт','Мои цели','Совет'];
function answer(query){
  const q=query.toLowerCase().trim(),m=monthly(),inc=sum('income',m),exp=sum('expense',m);
  const now=new Date(),dayStart=new Date(now.getFullYear(),now.getMonth(),now.getDate()),weekStart=new Date(dayStart);
  weekStart.setDate(weekStart.getDate()-((weekStart.getDay()+6)%7));
  const period=q.includes('сегодня')?['сегодня',data.operations.filter(x=>new Date(x.date)>=dayStart)]:
    q.includes('недел')?['за неделю',data.operations.filter(x=>new Date(x.date)>=weekStart)]:
    q.includes('месяц')?['за месяц',m]:['за всё время',data.operations];
  const [label,records]=period,pi=sum('income',records),pe=sum('expense',records);
  if(/сравни|сравнение/.test(q))return 'За месяц доходы '+fmt(inc)+', расходы '+fmt(exp)+'. Разница '+fmt(inc-exp)+'.';
  if(/средний|средняя/.test(q))return records.length?'Средний расход '+fmt(pe/Math.max(1,records.filter(x=>x.kind==='expense').length))+'.':'Операций пока нет.';
  if(/крупн|максимальн/.test(q)){const a=records.filter(x=>x.kind==='expense').sort((a,b)=>b.amount-a.amount)[0];return a?'Крупнейший расход '+label+' — '+a.category+', '+fmt(a.amount)+'.':'Расходов пока нет.';}
  if(/сколько операций|количество операций/.test(q))return 'Операций '+label+' — '+records.length+'.';
  if(/привет|здравств/.test(q))return 'Привет! Спроси о балансе, расходах или целях.';
  if(/цел|накоп/.test(q)){return data.goals.map(g=>g.name+' · '+fmt(g.saved||0)+' из '+fmt(g.amount)).join('\n')||'Целей пока нет. Создай их в разделе «Цели».';}
  if(/лимит/.test(q))return data.limit?'Лимит на месяц '+fmt(data.limit)+', осталось '+fmt(data.limit-exp)+'.':'Установи лимит в разделе «Советы».';
  if(/совет|эконом|сэконом/.test(q)){const a=categoryTotals(m),max=Math.max(...a);return max?'Попробуй ограничить расходы на «'+cats[a.indexOf(max)]+'» в следующую неделю.':'Добавь расходы для персонального совета.';}
  if(/истори|операци|последн/.test(q))return data.operations.slice(0,5).map(x=>x.category+' · '+fmt(x.amount)).join('\n')||'Операций пока нет.';
  const ci=cats.findIndex(c=>q.includes(c.toLowerCase())||(c==='Еда'&&/еду|еде|еды|продукт/.test(q))||(c==='Транспорт'&&/транспорт/.test(q))||(c==='Учёба'&&/учеб|учёб/.test(q))||(c==='Развлечения'&&/развлечен/.test(q))||(c==='Другое'&&/другое|другие/.test(q)));
  if(ci>=0)return cats[ci]+', за месяц '+fmt(categoryTotals(m)[ci])+'.';
  if(/доход|заработ|поступлен|зарплат/.test(q))return 'Доходы '+label+' '+fmt(pi)+'.';
  if(/расход|потрат|траты/.test(q))return 'Расходы '+label+' '+fmt(pe)+'.';
  if(/баланс|остаток|сколько денег|бюджет/.test(q))return 'Остаток '+label+' '+fmt(pi-pe)+'.';
  if(/помощ|умеешь|команд/.test(q))return 'Спроси о балансе, доходах, расходах, категориях, лимите или целях.';
  return 'Не понял запрос. Попробуй «Баланс», «Расходы за месяц» или «Мои цели».';
}
function renderMessages(){
  $('chat').replaceChildren();$('messageList').replaceChildren();
  data.messages.forEach(m=>{
    const u=element('div','bubble user',m.query),a=element('div','bubble bot',m.reply);$('chat').append(u,a);
    $('messageList').append(row(m.query,new Date(m.date).toLocaleDateString('ru-RU')));
    $('messageList').append(element('p','',m.reply));
  });
  if(!data.messages.length)$('messageList').append(element('p','empty','Сообщений пока нет.'));
}
async function ask(q){q=q.trim();if(!q)return false;return commit({type:'ask',query:q},()=>data.messages.push({query:q,reply:answer(q),date:new Date().toISOString()}));}
prompts.forEach(q=>{const b=element('button','chip',q);b.onclick=()=>ask(q);$('suggestions').append(b);});
$('chatForm').onsubmit=async e=>{e.preventDefault();const form=e.target;if(await ask(String(new FormData(form).get('query'))))form.reset();};
$('clearMessages').onclick=async()=>{if(confirm('Очистить историю сообщений? Финансовые операции сохранятся.'))await commit({type:'clear'},()=>data.messages=[]);};
render();
if(remote){status('Подключение к FinanceBot…');refresh();window.addEventListener('focus',refresh);setInterval(refresh,15000);}
else if(telegramWithoutSession)status('Открой приложение кнопкой под сообщением бота.');
else status('Локальный просмотр. Для синхронизации открой приложение из бота.');
