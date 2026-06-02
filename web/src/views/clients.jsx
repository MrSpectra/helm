// core/web/src/views/clients.jsx  v5.0  -  READABLE EDITION
// kanban(dnd) | table | cards | split | salary | archive

// ── Constants ────────────────────────────────────────────────────────────────

const CRM_STATUSES = [
  { v: 'interested',       l: 'Интерес',     short: 'Интерес',   c: '#fde047' },
  { v: 'awaiting_advance', l: 'Ждём аванс',  short: 'Аванс?',    c: '#fb923c' },
  { v: 'advance_received', l: 'Аванс ✓',     short: 'Аванс ✓',   c: '#34D399' },
  { v: 'in_progress',      l: 'В работе',    short: 'Работаем',  c: '#a855f7' },
  { v: 'revisions',        l: '✏ Правки',    short: 'Правки',    c: '#f43f5e' },
  { v: 'ready',            l: 'Готово',      short: 'Готово',    c: '#4ade80' },
  { v: 'ready_call',      l: '📞 Созвон',    short: 'Созвон!',   c: '#f59e0b' },
  { v: 'paid',             l: '✓ Оплачено',  short: 'Оплачено',  c: '#4ade80' },
];

const CRM_TIERS = [
  { v: 'good',   l: '⭐ Хороший',  c: '#4ade80' },
  { v: 'normal', l: 'Нормальный', c: '#34D399' },
  { v: 'bad',    l: '💀 Гандон',   c: '#f43f5e' },
];

const VIEW_META = [
  { k: 'kanban',   icon: '📋', label: 'Канбан'    },
  { k: 'table',    icon: '📊', label: 'Таблица'   },
  { k: 'cards',    icon: '🃏', label: 'Карточки'  },
  { k: 'split',    icon: '🔍', label: 'Детали'    },
  { k: 'salary',   icon: '💰', label: 'Зарплата'  },
  { k: 'archive',  icon: '🗄️', label: 'Архив'     },
  { k: 'referrals',icon: '🤝', label: 'Рефералки' },
];

const RU_MONTHS = ['Январь','Февраль','Март','Апрель','Май','Июнь',
                   'Июль','Август','Сентябрь','Октябрь','Ноябрь','Декабрь'];

// ── Helpers ──────────────────────────────────────────────────────────────────

const crmStatus = s => CRM_STATUSES.find(x => x.v === s) || CRM_STATUSES[0];
const crmTier   = t => CRM_TIERS.find(x => x.v === t)   || CRM_TIERS[1];
const daysUntil = ts => ts ? Math.ceil((ts * 1000 - Date.now()) / 86400000) : null;
const urgColor  = d => d === null ? '#64748b' : d <= 3 ? '#f43f5e' : d <= 14 ? '#fb923c' : d <= 30 ? '#fde047' : '#64748b';
const fmtDate   = ts => ts ? new Date(ts * 1000).toLocaleDateString('ru-RU', { day:'2-digit', month:'2-digit', year:'2-digit' }) : '-';
const fmtRub    = n => (n || 0).toLocaleString('ru-RU') + ' ₽';
const monthKey  = d => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`;
const monthLabel= k => { const [y,m] = k.split('-'); return `${RU_MONTHS[parseInt(m)-1]} ${y}`; };
const lsGet = (k,def) => { try { const v=localStorage.getItem(k); return v===null?def:JSON.parse(v); } catch { return def; } };
const lsSet = (k,v) => localStorage.setItem(k, JSON.stringify(v));

// (demo) Закрытые месяцы заполняются пользователем через «Закрыть месяц».
// В обезличенной сборке предзаполненных финансовых данных нет.

// ── Shared styled components ──────────────────────────────────────────────────

const S = {
  card: { background:'rgba(13,21,32,.95)', border:'1px solid rgba(34,211,238,.12)', borderRadius:12 },
  surface: { background:'rgba(9,14,19,.9)', border:'1px solid rgba(34,211,238,.08)', borderRadius:8 },
};

function Btn({ children, onClick, variant='default', size='md', style={}, disabled, title }) {
  const base = {
    border: '1px solid',
    borderRadius: 8,
    cursor: disabled ? 'not-allowed' : 'pointer',
    fontFamily: "'Segoe UI', sans-serif",
    fontWeight: 600,
    transition: 'all .15s',
    display: 'inline-flex',
    alignItems: 'center',
    gap: 6,
    opacity: disabled ? 0.5 : 1,
    whiteSpace: 'nowrap',
  };
  const sizes = {
    sm:  { fontSize: 11, padding: '5px 12px' },
    md:  { fontSize: 13, padding: '7px 16px' },
    lg:  { fontSize: 14, padding: '9px 20px' },
    xl:  { fontSize: 15, padding: '11px 24px' },
  };
  const variants = {
    default: { background:'rgba(255,255,255,.05)', borderColor:'rgba(34,211,238,.25)', color:'#e2e8f0' },
    primary: { background:'rgba(34,211,238,.15)',  borderColor:'#34D399',              color:'#34D399' },
    success: { background:'rgba(74,222,128,.12)',  borderColor:'rgba(74,222,128,.5)',  color:'#4ade80' },
    danger:  { background:'rgba(244,63,94,.1)',    borderColor:'rgba(244,63,94,.5)',   color:'#f43f5e' },
    ghost:   { background:'transparent',           borderColor:'rgba(255,255,255,.1)', color:'#94a3b8' },
  };
  return (
    <button onClick={onClick} disabled={disabled} title={title}
      style={{ ...base, ...sizes[size], ...variants[variant], ...style }}>
      {children}
    </button>
  );
}

function StatusBadge({ status, size='sm' }) {
  const st = crmStatus(status);
  const fs = size === 'sm' ? 11 : size === 'md' ? 13 : 14;
  return (
    <span style={{ display:'inline-flex', alignItems:'center', gap:6, fontSize:fs, fontWeight:600, padding:'3px 10px', borderRadius:6, border:`1px solid ${st.c}55`, color:st.c, background:st.c+'15', whiteSpace:'nowrap' }}>
      <span style={{ width:7, height:7, borderRadius:'50%', background:st.c, display:'inline-block', boxShadow:`0 0 6px ${st.c}` }} />
      {st.l}
    </span>
  );
}

function TierBadge({ tier }) {
  const tr = crmTier(tier);
  return <span style={{ fontSize:11, fontWeight:600, padding:'2px 8px', borderRadius:5, border:`1px solid ${tr.c}44`, color:tr.c, background:tr.c+'10' }}>{tr.l}</span>;
}

function ProgressBar({ value, max, color='#4ade80', height=6, refValue=0 }) {
  const safeMax   = max > 0 ? max : 1;
  const yellowPct = refValue > 0 ? (refValue / safeMax) * 100 : 0;
  const greenPct  = Math.max(0, Math.min(100, (value / safeMax) * 100) - yellowPct);
  if (yellowPct > 0) {
    return (
      <div style={{ height, background:'rgba(255,255,255,.08)', borderRadius:height/2, overflow:'hidden', display:'flex' }}>
        <div style={{ height:'100%', background:color, width:greenPct+'%', transition:'width .3s', flexShrink:0 }} />
        <div style={{ height:'100%', background:'#fbbf24', width:yellowPct+'%', transition:'width .3s', flexShrink:0 }} />
      </div>
    );
  }
  return (
    <div style={{ height, background:'rgba(255,255,255,.08)', borderRadius:height/2, overflow:'hidden' }}>
      <div style={{ height:'100%', borderRadius:height/2, background:color, width:Math.min(100,(value/safeMax)*100)+'%', transition:'width .3s' }} />
    </div>
  );
}

// ── closeOrder - зафиксировать финальную оплату и перевести в "Оплачено" ─────

async function closeOrder(client, onReload) {
  const bal = Math.max(0, (client.price||0) - (client.advance||0));
  const msg = bal > 0
    ? `Закрыть заказ "${client.name}"?\n\nФинальная оплата: ${fmtRub(bal)}\nСтатус → Оплачено\n\nСумма войдёт в зарплату текущего месяца.`
    : `Закрыть заказ "${client.name}"?\n\nОплата уже получена полностью.\nПросто переводим статус → Оплачено.`;
  if (!confirm(msg)) return;
  try {
    if (bal > 0) {
      await api.post(`/clients/${client.id}/payments`, { type:'payment', amount:bal, note:'Финальная оплата - заказ закрыт' });
    }
    await api.post(`/clients/${client.id}/move`, { status:'paid' });
    toast(`${client.name} - заказ закрыт ✓`, 'info');
    onReload();
  } catch(e) {
    toast('Ошибка: '+(e.message||String(e)), 'danger');
  }
}

// ── Smart Load Modal ─────────────────────────────────────────────────────────

function SmartLoadModal({ onClose, onReload }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [log,  setLog]  = useState('');

  const run = async () => {
    if (!text.trim() || busy) return;
    setBusy(true); setLog('⏳ Claude разбирает текст...');
    try {
      const r = await api.post('/clients/smart-load', { text: text.trim() });
      const c = r.client || {};
      const action = r.action === 'created' ? '➕ Создан' : '✅ Обновлён';
      let msg = `${action}: ${c.name}\n`;
      msg += `Статус: ${c.status} · Бюджет: ${(c.price||0).toLocaleString('ru-RU')} ₽ · Получено: ${(c.advance||0).toLocaleString('ru-RU')} ₽`;
      if (r.payment_added) msg += '\n💰 Зафиксирован новый платёж';
      if (r.revision_added) msg += '\n✏ Добавлена правка (без изменения суммы)';
      setLog(msg);
      onReload();
    } catch(e) {
      const msg = e?.message || String(e);
      setLog('❌ ' + msg);
    }
    finally { setBusy(false); }
  };

  return (
    <div className="modal-bg" onClick={e=>{if(e.target===e.currentTarget)onClose();}}>
      <div className="modal clip-cyber" style={{ minWidth:580, maxWidth:720 }}>
        <div style={{ fontSize:20, fontWeight:800, color:'#34D399', marginBottom:6, letterSpacing:2 }}>⚡ Умная загрузка</div>
        <div style={{ fontSize:13, color:'#7ba3bd', marginBottom:18 }}>Напиши всё о клиенте - агент разберёт и сохранит сам</div>
        <textarea value={text} onChange={e=>setText(e.target.value)} rows={5} autoFocus
          placeholder="Максим, кофейня «Берег», договорились на 15 000 ₽, аванс 7 500 получил вчера, дедлайн 15 мая, делаем сайт..."
          style={{ width:'100%', marginBottom:14, resize:'vertical', fontSize:14, lineHeight:1.6 }} />
        {log && (
          <div style={{ fontSize:12, color:'#94a3b8', background:'rgba(0,0,0,.3)', border:'1px solid rgba(34,211,238,.12)', borderRadius:8, padding:14, marginBottom:14, maxHeight:180, overflowY:'auto', whiteSpace:'pre-wrap', lineHeight:1.6, fontFamily:'monospace' }}>
            {log}
          </div>
        )}
        <div style={{ display:'flex', justifyContent:'flex-end', gap:10 }}>
          <Btn onClick={onClose}>Закрыть</Btn>
          <Btn onClick={run} variant="primary" disabled={busy||!text.trim()} size="lg">
            {busy ? <span className="spinner"/> : '⚡ Отправить агенту'}
          </Btn>
        </div>
      </div>
    </div>
  );
}

// ── Manual Month Close Modal ──────────────────────────────────────────────────

function ManualCloseModal({ monthKey:mk, suggest, onClose, onSave }) {
  const [salA,    setSalA]    = useState(String(Math.round(suggest.salary_a ?? 0)));
  const [salB,    setSalB]    = useState(String(Math.round(suggest.salary_b ?? 0)));
  const [tax,     setTax]     = useState(String(Math.round(suggest.tax ?? 0)));
  const [aiCost,  setAiCost]  = useState(String(Math.round(suggest.ai_cost ?? suggest.aiCost ?? 0)));
  const [refFee,  setRefFee]  = useState(String(Math.round(suggest.referral_total ?? 0)));
  const [other,   setOther]   = useState('0');
  const [note,    setNote]    = useState(suggest.note || '');

  const salAN    = parseFloat(salA)   || 0;
  const salBN    = parseFloat(salB)   || 0;
  const taxN     = parseFloat(tax)    || 0;
  const aiN      = parseFloat(aiCost) || 0;
  const refN     = parseFloat(refFee) || 0;
  const otherN   = parseFloat(other)  || 0;
  const totalOut = salAN + salBN + taxN + aiN + refN + otherN;
  const balance  = (suggest.received || 0) - totalOut;

  const rowSt = { display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:10 };
  const inp   = { width:130, fontSize:16, fontWeight:700, textAlign:'right', background:'rgba(255,255,255,.06)', border:'1px solid rgba(255,255,255,.15)', borderRadius:6, padding:'6px 10px', color:'#f1f5f9' };

  return (
    <div className="modal-bg" onClick={e=>{if(e.target===e.currentTarget)onClose();}}>
      <div className="modal clip-cyber" style={{ minWidth:500 }}>
        <div style={{ fontSize:18, fontWeight:800, color:'#34D399', marginBottom:4 }}>🔒 Закрыть {monthLabel(mk)}</div>
        <div style={{ fontSize:12, color:'#64748b', marginBottom:16 }}>Укажи фактические суммы - они зафиксируются в базе</div>

        {/* Получено */}
        <div style={{ background:'rgba(74,222,128,.06)', border:'1px solid rgba(74,222,128,.2)', borderRadius:8, padding:'10px 14px', marginBottom:16 }}>
          <div style={{ fontSize:12, color:'#64748b' }}>Получено в этом месяце</div>
          <div style={{ fontSize:22, fontWeight:900, color:'#4ade80' }}>{fmtRub(suggest.received || 0)}</div>
        </div>

        {/* Строки выплат */}
        <div style={{ background:'rgba(0,0,0,.2)', borderRadius:8, padding:'12px 14px', marginBottom:14 }}>
          <div style={rowSt}>
            <span style={{ fontSize:13, color:'#34D399' }}>👤 Зарплата A</span>
            <input type="number" value={salA} onChange={e=>setSalA(e.target.value)} style={inp}/>
          </div>
          <div style={rowSt}>
            <span style={{ fontSize:13, color:'#a855f7' }}>🤝 Зарплата B (партнёр)</span>
            <input type="number" value={salB} onChange={e=>setSalB(e.target.value)} style={inp}/>
          </div>
          <div style={{ height:1, background:'rgba(255,255,255,.07)', margin:'6px 0' }}/>
          <div style={rowSt}>
            <span style={{ fontSize:13, color:'#fde047' }}>🏛 Налог</span>
            <input type="number" value={tax} onChange={e=>setTax(e.target.value)} style={inp}/>
          </div>
          <div style={rowSt}>
            <span style={{ fontSize:13, color:'#94a3b8' }}>🤖 Нейронка / расходы</span>
            <input type="number" value={aiCost} onChange={e=>setAiCost(e.target.value)} style={inp}/>
          </div>
          <div style={rowSt}>
            <span style={{ fontSize:13, color:'#fb923c' }}>🔗 Рефералки</span>
            <input type="number" value={refFee} onChange={e=>setRefFee(e.target.value)} style={inp}/>
          </div>
          <div style={rowSt}>
            <span style={{ fontSize:13, color:'#64748b' }}>📦 Прочее</span>
            <input type="number" value={other} onChange={e=>setOther(e.target.value)} style={inp}/>
          </div>
        </div>

        {/* Итог */}
        <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:10, marginBottom:14 }}>
          <div style={{ background:'rgba(248,113,113,.06)', border:'1px solid rgba(248,113,113,.2)', borderRadius:8, padding:'10px 14px', textAlign:'center' }}>
            <div style={{ fontSize:11, color:'#64748b', marginBottom:4 }}>Всего снимается</div>
            <div style={{ fontSize:20, fontWeight:900, color:'#f87171' }}>{fmtRub(totalOut)}</div>
          </div>
          <div style={{ background:balance>=0?'rgba(34,211,238,.06)':'rgba(248,113,113,.06)', border:`1px solid ${balance>=0?'rgba(34,211,238,.2)':'rgba(248,113,113,.3)'}`, borderRadius:8, padding:'10px 14px', textAlign:'center' }}>
            <div style={{ fontSize:11, color:'#64748b', marginBottom:4 }}>Остаток в портфеле</div>
            <div style={{ fontSize:20, fontWeight:900, color:balance>=0?'#34D399':'#f87171' }}>{fmtRub(balance)}</div>
          </div>
        </div>

        <input value={note} onChange={e=>setNote(e.target.value)} placeholder="Заметка: уже перечислено, расчёт закрыт..." style={{ width:'100%', marginBottom:16, fontSize:13 }}/>

        <div style={{ display:'flex', justifyContent:'flex-end', gap:10 }}>
          <Btn onClick={onClose}>Отмена</Btn>
          <Btn onClick={()=>onSave({ month_key:mk, received:suggest.received||0, tax:taxN, salary_a:salAN, salary_b:salBN, ai_cost:aiN, referral_total:refN, other:otherN, note, manual:1 })} variant="success" size="lg">✓ Закрыть месяц</Btn>
        </div>
      </div>
    </div>
  );
}

// ── CrmHeader ────────────────────────────────────────────────────────────────

function CrmHeader({ view, setView, clients, arcClients=[], salaryWithdrawn=0, onAdd, onSmartLoad }) {
  const allCl    = [...clients, ...arcClients];
  const recvAll  = allCl.reduce((a,c) => a+(c.advance||0), 0);
  const debtAll  = allCl.reduce((a,c) => a+Math.max(0,(c.price||0)-(c.advance||0)), 0);
  const inOborot = recvAll - salaryWithdrawn;  // в обороте = получено − выплачено ЗП
  const fires    = clients.filter(c => { const d=daysUntil(c.deadline_at); return d!==null&&d<=3&&c.status!=='paid'; }).length;
  const overdue  = clients.filter(c => { const d=daysUntil(c.deadline_at); return d!==null&&d<0&&c.status!=='paid'; }).length;
  const inWork   = clients.filter(c => c.status==='in_progress'||c.status==='revisions').length;

  return (
    <div style={{ background:'rgba(10,16,24,.98)', borderBottom:'1px solid rgba(34,211,238,.15)', flexShrink:0 }}>
      <div style={{ padding:'12px 20px', display:'flex', alignItems:'center', gap:14, flexWrap:'wrap' }}>
        <div style={{flexShrink:0}}>
          <div style={{ fontSize:22, fontWeight:900, color:'#34D399', letterSpacing:3, fontFamily:"'Orbitron',sans-serif", lineHeight:1 }}>КЛИЕНТЫ</div>
          <div style={{ fontSize:11, color:'#4a6780', marginTop:3 }}>{clients.length} активных · {arcClients.length} в архиве · {inWork} в работе</div>
        </div>

        <div style={{ display:'flex', gap:8, flex:1, flexWrap:'wrap' }}>
          {[
            { l:'💼 В обороте (−ЗП)',    v:fmtRub(inOborot), c:inOborot>0?'#34D399':'#f43f5e', bg:'rgba(34,211,238,.08)', bc:'rgba(34,211,238,.25)' },
            { l:'Получено всего',         v:fmtRub(recvAll),  c:'#4ade80', bg:'rgba(74,222,128,.06)',  bc:'rgba(74,222,128,.15)' },
            { l:'Ждём ещё',               v:fmtRub(debtAll),  c:debtAll>0?'#fb923c':'#4ade80', bg:'rgba(251,146,60,.06)', bc:'rgba(251,146,60,.15)' },
            { l:'Активных проектов',      v:`${clients.length} · ${inWork} в работе`, c:'#a855f7', bg:'rgba(168,85,247,.05)', bc:'rgba(168,85,247,.15)' },
            ...(fires>0||overdue>0 ? [{ l: overdue>0?'🔥 Просрочено':'🔥 Горят', v:(overdue>0?overdue:fires)+' зак.', c:'#f43f5e', bg:'rgba(244,63,94,.1)', bc:'rgba(244,63,94,.4)' }] : []),
          ].map(({l,v,c,bg,bc}) => (
            <div key={l} style={{ background:bg, border:`1px solid ${bc}`, borderRadius:10, padding:'7px 14px', minWidth:100 }}>
              <div style={{ fontSize:10, color:'#64748b', marginBottom:2, fontWeight:500 }}>{l}</div>
              <div style={{ fontSize:17, fontWeight:800, color:c, lineHeight:1 }}>{v}</div>
            </div>
          ))}
        </div>

        <div style={{ display:'flex', gap:8, flexShrink:0 }}>
          <Btn onClick={onSmartLoad} size="md" style={{ borderColor:'rgba(253,224,71,.5)', color:'#fde047', background:'rgba(253,224,71,.08)' }}>⚡ Загрузить</Btn>
          <Btn onClick={onAdd} variant="primary" size="md">＋ Клиент</Btn>
        </div>
      </div>

      {/* Вкладки видов */}
      <div style={{ display:'flex', borderTop:'1px solid rgba(34,211,238,.08)', overflowX:'auto' }}>
        {VIEW_META.map(({k, icon, label}) => {
          const active = view === k;
          return (
            <button key={k} onClick={()=>setView(k)}
              style={{
                flex:1, minWidth:80, padding:'10px 16px', border:'none', borderBottom:`3px solid ${active?'#34D399':'transparent'}`,
                background: active?'rgba(34,211,238,.1)':'transparent',
                color: active?'#34D399':'#64748b', cursor:'pointer', transition:'all .15s',
                display:'flex', flexDirection:'column', alignItems:'center', gap:3,
              }}>
              <span style={{ fontSize:18 }}>{icon}</span>
              <span style={{ fontSize:11, fontWeight:active?700:500, letterSpacing:.5, whiteSpace:'nowrap' }}>{label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ── VIEW 1: Kanban ────────────────────────────────────────────────────────────

const KANBAN_STYLE = `@keyframes pulse-call{0%,100%{box-shadow:0 0 0 0 rgba(245,158,11,.4)}50%{box-shadow:0 0 0 6px rgba(245,158,11,0)}}`;

function KanbanView({ clients, onEdit, onReload }) {
  const dragRef = useRef(null);
  const [overCol, setOverCol] = useState(null);

  const move = async (clientId, patch) => {
    try { await api.post(`/clients/${clientId}/move`, patch); onReload(); }
    catch(e) { toast(e.message, 'danger'); }
  };

  const onDragStart = (e, c) => { dragRef.current=c; e.dataTransfer.effectAllowed='move'; e.dataTransfer.setData('text/plain', String(c.id)); };
  const onDragEnd   = ()       => { dragRef.current=null; setOverCol(null); };
  const onDragOver  = (e, st)  => { e.preventDefault(); e.stopPropagation(); setOverCol(st); };
  const onDragLeave = (e)      => { if(!e.currentTarget.contains(e.relatedTarget)) setOverCol(null); };
  const onDrop      = (e, st)  => { e.preventDefault(); const c=dragRef.current; if(c&&c.status!==st) move(c.id,{status:st}); dragRef.current=null; setOverCol(null); };

  return (
    <div style={{ flex:1, overflowX:'auto', overflowY:'hidden', padding:16 }}>
      <style>{KANBAN_STYLE}</style>
      <div style={{ display:'flex', gap:12, height:'100%', minWidth:'max-content', alignItems:'flex-start' }}>
        {CRM_STATUSES.map(st => {
          const cols = clients.filter(c => c.status===st.v);
          const isOver = overCol===st.v;
          return (
            <div key={st.v} style={{ width:240, flexShrink:0, display:'flex', flexDirection:'column', maxHeight:'calc(100vh - 200px)' }}
              onDragOver={e=>onDragOver(e,st.v)} onDragLeave={onDragLeave} onDrop={e=>onDrop(e,st.v)}>

              {/* Шапка колонки */}
              <div style={{ padding:'10px 14px', borderRadius:'10px 10px 0 0', background:isOver?st.c+'20':'rgba(13,21,32,.95)', border:`2px solid ${isOver?st.c:st.c+'30'}`, borderBottom:'none', pointerEvents:'none', transition:'all .15s' }}>
                <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center' }}>
                  <span style={{ fontSize:13, fontWeight:700, color:st.c }}>{st.l}</span>
                  <span style={{ fontSize:12, background:st.c+'25', color:st.c, borderRadius:20, padding:'2px 10px', fontWeight:700 }}>{cols.length}</span>
                </div>
                {cols.length>0 && <div style={{ fontSize:12, color:'#64748b', marginTop:4 }}>{fmtRub(cols.reduce((a,c)=>a+(c.price||0),0))}</div>}
              </div>

              {/* Карточки */}
              <div style={{ flex:1, overflowY:'auto', background:isOver?st.c+'08':'rgba(9,14,19,.6)', border:`2px solid ${isOver?st.c:st.c+'20'}`, borderTop:'none', borderRadius:'0 0 10px 10px', padding:8, display:'flex', flexDirection:'column', gap:8, transition:'all .15s' }}>
                {cols.length===0 && (
                  <div style={{ padding:'24px 0', textAlign:'center', color:'#4a6780', fontSize:13, border:isOver?`2px dashed ${st.c}44`:'none', borderRadius:8 }}>
                    {isOver?'Перетащи сюда':'Пусто'}
                  </div>
                )}
                {cols.map(c => {
                  const bal  = (c.price||0)-(c.advance||0);
                  const days = daysUntil(c.deadline_at);
                  const tr   = crmTier(c.tier);
                  return (
                    <div key={c.id} draggable="true"
                      onDragStart={e=>onDragStart(e,c)} onDragEnd={onDragEnd}
                      style={{ background:'rgba(17,29,42,.98)', border:`1px solid ${st.c}30`, borderRadius:10, padding:'12px 14px', cursor:'grab', userSelect:'none', transition:'border-color .1s' }}
                      onMouseEnter={e=>e.currentTarget.style.borderColor=st.c+'70'}
                      onMouseLeave={e=>e.currentTarget.style.borderColor=st.c+'30'}
                    >
                      {/* Имя */}
                      <div style={{ display:'flex', gap:10, alignItems:'center', marginBottom:10, cursor:'pointer' }} onClick={()=>onEdit(c)}>
                        <div style={{ width:36, height:36, borderRadius:'50%', background:st.c+'20', border:`2px solid ${st.c}55`, display:'flex', alignItems:'center', justifyContent:'center', fontSize:15, fontWeight:900, color:st.c, flexShrink:0 }}>
                          {(c.name||'?')[0].toUpperCase()}
                        </div>
                        <div style={{ flex:1, minWidth:0 }}>
                          <div style={{ fontSize:14, fontWeight:700, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
                            {c.name} {c.tier==='bad'&&'💀'}
                          </div>
                          {c.company && <div style={{ fontSize:11, color:'#64748b', marginTop:1 }}>{c.company}</div>}
                          {c.contact && <div style={{ fontSize:11, color:'#34D399', marginTop:1, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>{c.contact}</div>}
                        </div>
                      </div>

                      {/* Проект */}
                      {c.project_folder && (
                        <div style={{ display:'flex', alignItems:'center', gap:5, marginBottom:8, padding:'3px 8px', background:'rgba(34,211,238,.07)', border:'1px solid rgba(34,211,238,.18)', borderRadius:6 }}>
                          <span style={{ fontSize:11 }}>🗂</span>
                          <span style={{ fontSize:11, color:'#34D399', fontWeight:600, flex:1, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
                            {c.project_folder}
                          </span>
                        </div>
                      )}

                      {/* Деньги */}
                      <div style={{ background:'rgba(0,0,0,.2)', borderRadius:8, padding:'8px 10px', marginBottom:10 }}>
                        <div style={{ fontSize:18, fontWeight:800, color:'#4ade80' }}>{fmtRub(c.price)}</div>
                        {bal>0
                          ? <div style={{ fontSize:12, color:'#fb923c', marginTop:2 }}>Остаток: {fmtRub(bal)}</div>
                          : <div style={{ fontSize:12, color:'#4ade80', marginTop:2 }}>Оплачено ✓</div>
                        }
                        <ProgressBar value={c.advance||0} max={c.price||1} height={5} refValue={c.referral_fee||0} />
                        {(c.referral_fee||0)>0&&(
                          <div style={{fontSize:11,color:'#94a3b8',marginTop:3}}>Чистыми: <span style={{color:'#4ade80',fontWeight:700}}>{fmtRub((c.price||0)-(c.referral_fee||0))}</span></div>
                        )}
                      </div>

                      {/* Баннер "Нужен созвон" для статуса ready_call */}
                      {c.status==='ready_call' && (
                        <div style={{ marginBottom:10, padding:'8px 12px', background:'linear-gradient(135deg,rgba(245,158,11,.15),rgba(251,146,60,.1))', border:'1px solid rgba(245,158,11,.5)', borderRadius:8, display:'flex', alignItems:'center', gap:8, animation:'pulse-call 2s ease-in-out infinite' }}>
                          <span style={{ fontSize:18 }}>📞</span>
                          <div>
                            <div style={{ fontSize:12, fontWeight:800, color:'#f59e0b', letterSpacing:.5 }}>НУЖЕН СОЗВОН</div>
                            <div style={{ fontSize:11, color:'#fb923c' }}>Работа готова - назначь звонок</div>
                          </div>
                        </div>
                      )}

                      {/* Мета */}
                      <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:6 }}>
                        <TierBadge tier={c.tier}/>
                        <div style={{ display:'flex', gap:6, alignItems:'center' }}>
                          {c.revisions_count>0 && <span style={{ fontSize:12, color:'#f43f5e', fontWeight:700 }}>✏ {c.revisions_count}</span>}
                          {days!==null && <span style={{ fontSize:12, color:urgColor(days), fontWeight:days<=3?700:400 }}>{days<=0?'🔥 Просрочен':days<=3?`🔥 ${days}д`:`📅 ${days}д`}</span>}
                        </div>
                      </div>
                      {c.referral_name&&<div style={{fontSize:11,color:'#fb923c',marginBottom:8,display:'flex',gap:4,alignItems:'center'}}><span>🤝</span><span style={{fontWeight:600}}>{c.referral_name}</span><span style={{color:'#4a6780'}}>· {fmtRub(c.referral_fee)}</span>{c.referral_paid&&<span style={{color:'#4ade80'}}>✓</span>}</div>}

                      {/* Кнопки статуса */}
                      <div style={{ borderTop:'1px solid rgba(255,255,255,.07)', paddingTop:10 }}>
                        <div style={{ fontSize:11, color:'#4a6780', marginBottom:6, fontWeight:500 }}>Изменить статус:</div>
                        <div style={{ display:'flex', flexWrap:'wrap', gap:4 }}>
                          {CRM_STATUSES.filter(s=>s.v!==c.status).map(s => (
                            <button key={s.v} onClick={()=>move(c.id,{status:s.v})} title={s.l}
                              style={{ background:s.c+'12', border:`1px solid ${s.c}40`, color:s.c, borderRadius:6, padding:'4px 8px', cursor:'pointer', fontSize:10, fontWeight:600, transition:'all .1s' }}
                              onMouseEnter={e=>{e.currentTarget.style.background=s.c+'25';}}
                              onMouseLeave={e=>{e.currentTarget.style.background=s.c+'12';}}>
                              {s.short}
                            </button>
                          ))}
                          <button onClick={()=>move(c.id,{archived:1})}
                            style={{ background:'rgba(100,116,139,.1)', border:'1px solid rgba(100,116,139,.3)', color:'#94a3b8', borderRadius:6, padding:'4px 8px', cursor:'pointer', fontSize:10, fontWeight:600, transition:'all .1s' }}
                            onMouseEnter={e=>{e.currentTarget.style.background='rgba(74,222,128,.12)';e.currentTarget.style.color='#4ade80';}}
                            onMouseLeave={e=>{e.currentTarget.style.background='rgba(100,116,139,.1)';e.currentTarget.style.color='#94a3b8';}}>
                            🗄 Архив
                          </button>
                        </div>
                        {c.status!=='paid' && (
                          <button onClick={()=>closeOrder(c,onReload)}
                            style={{ marginTop:8, width:'100%', background:'rgba(74,222,128,.1)', border:'1px solid rgba(74,222,128,.45)', color:'#4ade80', borderRadius:7, padding:'6px 0', cursor:'pointer', fontSize:11, fontWeight:700, transition:'all .12s', letterSpacing:.3 }}
                            onMouseEnter={e=>{e.currentTarget.style.background='rgba(74,222,128,.22)';}}
                            onMouseLeave={e=>{e.currentTarget.style.background='rgba(74,222,128,.1)';}}>
                            💰 Оплата получена - закрыть заказ
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ── VIEW 2: Table ────────────────────────────────────────────────────────────

function TableView({ clients, onEdit, onReload }) {
  const [sort, setSort]   = useState({ k:'price', dir:-1 });
  const [hov,  setHov]    = useState(null);

  const sorted = [...clients].sort((a,b) => {
    let av=a[sort.k]??0, bv=b[sort.k]??0;
    if(typeof av==='string'){av=av.toLowerCase();bv=(bv||'').toLowerCase();}
    return av<bv?-sort.dir:av>bv?sort.dir:0;
  });

  const H = (k, label) => (
    <div onClick={()=>setSort(s=>({k, dir:s.k===k?-s.dir:-1}))} style={{ cursor:'pointer', userSelect:'none', color:sort.k===k?'#34D399':'#64748b', display:'flex', alignItems:'center', gap:4, fontSize:12, fontWeight:600 }}>
      {label}{sort.k===k&&<span style={{fontSize:10}}>{sort.dir===-1?'↓':'↑'}</span>}
    </div>
  );

  const move = async (e,c,patch) => { e.stopPropagation(); try { await api.post(`/clients/${c.id}/move`,patch); onReload(); } catch(err){toast(err.message,'danger');} };

  return (
    <div style={{ flex:1, overflowY:'auto', padding:'12px 16px 24px' }}>
      <div style={{ ...S.card, overflow:'hidden' }}>
        {/* Заголовок таблицы */}
        <div style={{ display:'grid', gridTemplateColumns:'1fr 120px 120px 110px 95px 130px 80px 150px', padding:'10px 18px', borderBottom:'1px solid rgba(34,211,238,.12)', background:'rgba(0,0,0,.2)', gap:8, alignItems:'center' }}>
          {H('name','Клиент')} {H('price','Бюджет')} {H('advance','Получено')}
          <div style={{fontSize:12,fontWeight:600,color:'#64748b'}}>Остаток</div>
          {H('deadline_at','Дедлайн')} {H('status','Статус')} {H('tier','Тир')}
          <div style={{fontSize:12,fontWeight:600,color:'#64748b'}}>Действия</div>
        </div>

        {sorted.map(c => {
          const st  = crmStatus(c.status);
          const bal = (c.price||0)-(c.advance||0);
          const days = daysUntil(c.deadline_at);
          const pct  = c.price?Math.min(100,Math.round((c.advance/c.price)*100)):0;
          const isHov = hov===c.id;
          const isPaid = c.status==='paid';
          return (
            <div key={c.id} onClick={()=>onEdit(c)}
              onMouseEnter={()=>setHov(c.id)} onMouseLeave={()=>setHov(null)}
              style={{ display:'grid', gridTemplateColumns:'1fr 120px 120px 110px 95px 130px 80px 150px', padding:'12px 18px', borderBottom:'1px solid rgba(34,211,238,.05)', cursor:'pointer', alignItems:'center', gap:8, background:isPaid?'rgba(74,222,128,.02)':isHov?'rgba(34,211,238,.04)':'transparent', transition:'background .1s' }}>
              <div>
                <div style={{ fontSize:14, fontWeight:700, display:'flex', alignItems:'center', gap:6, flexWrap:'wrap' }}>
                  {c.name}
                  {isPaid&&<span style={{fontSize:10,padding:'1px 6px',borderRadius:4,background:'rgba(74,222,128,.15)',color:'#4ade80',border:'1px solid rgba(74,222,128,.3)',fontWeight:600}}>✓ закрыт</span>}
                  {c.tier==='bad'&&<span title="Гандон">💀</span>}
                  {c.revisions_count>0&&<span style={{ fontSize:11, color:'#f43f5e', background:'rgba(244,63,94,.1)', border:'1px solid rgba(244,63,94,.3)', padding:'0 5px', borderRadius:4 }}>✏{c.revisions_count}</span>}
                </div>
                <div style={{display:'flex',gap:6,marginTop:2,flexWrap:'wrap'}}>
                  {c.contact&&<span style={{fontSize:11,color:'#34D399',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',maxWidth:160}}>{c.contact}</span>}
                  {c.company&&<span style={{fontSize:11,color:'#64748b'}}>{c.company}</span>}
                  {c.referral_name&&<span style={{fontSize:11,color:'#fb923c'}}>🤝 {c.referral_name}</span>}
                  {c.project_folder&&<span style={{fontSize:11,color:'#34D399',background:'rgba(34,211,238,.08)',border:'1px solid rgba(34,211,238,.2)',borderRadius:4,padding:'0 5px'}}>🗂 {c.project_folder}</span>}
                </div>
              </div>
              <div style={{ fontSize:15, fontWeight:800, color:'#34D399' }}>{fmtRub(c.price)}</div>
              <div>
                <div style={{ fontSize:14, fontWeight:700, color:'#4ade80' }}>{fmtRub(c.advance)}</div>
                <ProgressBar value={c.advance||0} max={c.price||1} height={4}/>
                <div style={{fontSize:11,color:'#64748b',marginTop:1}}>{pct}%</div>
              </div>
              <div style={{ fontSize:14, fontWeight:700, color:bal>0?'#fb923c':'#4ade80' }}>{bal>0?fmtRub(bal):'✓'}</div>
              <div style={{ fontSize:12, color:urgColor(days), fontWeight:days!==null&&days<=3?700:400 }}>
                {days===null?'-':days<=0?'🔥 Просроч.':fmtDate(c.deadline_at)}
              </div>
              <div><StatusBadge status={c.status}/></div>
              <div><TierBadge tier={c.tier}/></div>
              <div style={{ display:'flex', gap:4, opacity:isHov?1:0.25, transition:'opacity .15s' }} onClick={e=>e.stopPropagation()}>
                {!isPaid&&<Btn size="sm" variant="success" onClick={e=>{e.stopPropagation();closeOrder(c,onReload);}} title="Закрыть заказ">💰</Btn>}
                {c.status!=='revisions'   && <Btn size="sm" variant="danger"  onClick={e=>move(e,c,{status:'revisions'})} title="Правки">✏</Btn>}
                {c.status!=='in_progress' && <Btn size="sm" onClick={e=>move(e,c,{status:'in_progress'})} title="В работу" style={{borderColor:'rgba(168,85,247,.4)',color:'#a855f7'}}>▶</Btn>}
                <Btn size="sm" onClick={e=>move(e,c,{archived:1})} title="Архив" style={{borderColor:'rgba(100,116,139,.3)',color:'#94a3b8'}}>🗄</Btn>
              </div>
            </div>
          );
        })}

        {clients.length===0 && <div style={{padding:'48px 0',textAlign:'center',color:'#4a6780',fontSize:14}}>Нет активных клиентов</div>}
      </div>
    </div>
  );
}

// ── VIEW 3: Cards ────────────────────────────────────────────────────────────

function CardsView({ clients, onEdit, onReload }) {
  const [showArch, setShowArch] = useState(false);
  const [archived,  setArchived] = useState([]);

  useEffect(() => {
    if (showArch) api.get('/clients?archived=1').then(r => setArchived(r||[])).catch(()=>{});
  }, [showArch]);

  const move = async (e,c,patch) => {
    e.stopPropagation();
    try { await api.post(`/clients/${c.id}/move`, patch); onReload(); if(showArch) api.get('/clients?archived=1').then(r=>setArchived(r||[])); }
    catch(err){ toast(err.message,'danger'); }
  };

  const list = showArch ? archived : clients;

  return (
    <div style={{ flex:1, overflowY:'auto', padding:16 }}>
      {/* Переключатель Активные / Архив */}
      <div style={{ display:'flex', alignItems:'center', gap:10, marginBottom:16 }}>
        <div style={{ display:'flex', background:'rgba(0,0,0,.3)', border:'1px solid rgba(34,211,238,.15)', borderRadius:10, padding:4, gap:4 }}>
          <button onClick={() => setShowArch(false)}
            style={{ padding:'8px 20px', borderRadius:7, border:'none', cursor:'pointer', fontSize:14, fontWeight:600, transition:'all .15s', background: !showArch ? 'rgba(34,211,238,.2)' : 'transparent', color: !showArch ? '#34D399' : '#64748b' }}>
            ✅ Активные ({clients.length})
          </button>
          <button onClick={() => setShowArch(true)}
            style={{ padding:'8px 20px', borderRadius:7, border:'none', cursor:'pointer', fontSize:14, fontWeight:600, transition:'all .15s', background: showArch ? 'rgba(100,116,139,.2)' : 'transparent', color: showArch ? '#e2e8f0' : '#64748b' }}>
            🗄️ Архив ({archived.length || '…'})
          </button>
        </div>
        {showArch && <span style={{ fontSize:13, color:'#64748b' }}>Нажми на карточку чтобы изменить · кнопки для возврата в работу</span>}
      </div>

      <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fill,minmax(300px,1fr))', gap:14 }}>
        {list.map(c => {
          const st   = crmStatus(c.status);
          const bal  = (c.price||0)-(c.advance||0);
          const days = daysUntil(c.deadline_at);
          const onFire = !showArch && days!==null&&days<=3&&c.status!=='paid';
          return (
            <div key={c.id} style={{ ...S.card, overflow:'hidden', border:`1px solid ${onFire?'rgba(244,63,94,.4)':'rgba(34,211,238,.12)'}`, transition:'transform .12s, box-shadow .12s' }}
              onMouseEnter={e=>{e.currentTarget.style.transform='translateY(-2px)';e.currentTarget.style.boxShadow=`0 8px 32px ${st.c}20`;}}
              onMouseLeave={e=>{e.currentTarget.style.transform='';e.currentTarget.style.boxShadow='';}}>
              <div style={{ height:4, background:onFire?'#f43f5e':st.c }} />
              <div style={{ padding:'16px 18px' }}>
                {/* Шапка */}
                <div style={{ display:'flex', gap:12, alignItems:'flex-start', marginBottom:14, cursor:'pointer' }} onClick={()=>onEdit(c)}>
                  <div style={{ width:48, height:48, borderRadius:'50%', background:st.c+'20', border:`2px solid ${st.c}55`, display:'flex', alignItems:'center', justifyContent:'center', fontSize:20, fontWeight:900, color:st.c, flexShrink:0 }}>
                    {(c.name||'?')[0].toUpperCase()}
                  </div>
                  <div style={{ flex:1 }}>
                    <div style={{ fontSize:16, fontWeight:800, marginBottom:4 }}>{c.name} {c.tier==='bad'&&'💀'}</div>
                    {c.company&&<div style={{fontSize:12,color:'#64748b',marginBottom:6}}>{c.company}</div>}
                    <div style={{ display:'flex', gap:6, flexWrap:'wrap' }}>
                      <StatusBadge status={c.status}/>
                      <TierBadge tier={c.tier}/>
                      {c.revisions_count>0&&<span style={{fontSize:11,fontWeight:600,padding:'2px 8px',borderRadius:5,border:'1px solid rgba(244,63,94,.4)',color:'#f43f5e',background:'rgba(244,63,94,.08)'}}>✏ {c.revisions_count} правки</span>}
                    </div>
                  </div>
                </div>

                {/* Финансы */}
                <div style={{ background:'rgba(0,0,0,.2)', borderRadius:10, padding:'12px 14px', marginBottom:12 }}>
                  {[['Бюджет','#34D399',fmtRub(c.price)],['Получено','#4ade80',fmtRub(c.advance)],['Остаток',bal>0?'#fb923c':'#4ade80',bal>0?fmtRub(bal):'Нет долга ✓']].map(([k,col,v])=>(
                    <div key={k} style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:4 }}>
                      <span style={{fontSize:13,color:'#64748b'}}>{k}</span>
                      <span style={{fontSize:15,fontWeight:700,color:col}}>{v}</span>
                    </div>
                  ))}
                  <div style={{ marginTop:8 }}><ProgressBar value={c.advance||0} max={c.price||1} height={6}/></div>
                </div>

                {/* Дедлайн */}
                {days!==null && (
                  <div style={{ fontSize:13, color:urgColor(days), fontWeight:days<=3?700:400, marginBottom:12 }}>
                    {days<=0?'🔥 Просрочен!':days<=3?`🔥 Горит! Осталось ${days} дн.`:`📅 Дедлайн: ${fmtDate(c.deadline_at)} · ${days} дн.`}
                  </div>
                )}

                {/* Кнопки */}
                <div style={{ borderTop:'1px solid rgba(255,255,255,.07)', paddingTop:12 }}>
                  <div style={{ fontSize:12, color:'#4a6780', marginBottom:7, fontWeight:500 }}>
                    {showArch ? 'Действия:' : 'Быстрые действия:'}
                  </div>
                  <div style={{ display:'flex', flexWrap:'wrap', gap:5 }} onClick={e=>e.stopPropagation()}>
                    {showArch ? (
                      // Архивные карточки - кнопки возврата
                      <>
                        <Btn size="sm" onClick={e=>move(e,c,{archived:0})} variant="primary">↑ В работу</Btn>
                        <Btn size="sm" variant="danger" onClick={e=>{move(e,c,{archived:0,status:'revisions'});api.post(`/clients/${c.id}/payments`,{type:'revision',amount:0,note:'Правки из архива'});}}>✏ На правки</Btn>
                        <Btn size="sm" onClick={e=>{e.stopPropagation();onEdit(c);}} style={{borderColor:'rgba(34,211,238,.3)',color:'#34D399'}}>✏ Изменить</Btn>
                      </>
                    ) : (
                      // Активные карточки - быстрая смена статуса
                      <>
                        {CRM_STATUSES.filter(s=>s.v!==c.status).slice(0,3).map(s=>(
                          <Btn key={s.v} size="sm" onClick={e=>move(e,c,{status:s.v})} style={{ borderColor:s.c+'55', color:s.c, background:s.c+'10' }}>{s.short}</Btn>
                        ))}
                        <Btn size="sm" onClick={e=>move(e,c,{archived:1})} style={{ borderColor:'rgba(100,116,139,.3)', color:'#94a3b8' }}>🗄 Архив</Btn>
                        {c.status!=='paid' && (
                          <Btn size="sm" variant="success" onClick={e=>{e.stopPropagation();closeOrder(c,onReload);}}>💰 Закрыть заказ</Btn>
                        )}
                      </>
                    )}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
        {list.length===0 && (
          <div style={{padding:'48px 0',textAlign:'center',color:'#4a6780',fontSize:14,gridColumn:'1/-1'}}>
            {showArch ? 'Архив пуст' : 'Нет активных клиентов'}
          </div>
        )}
      </div>
    </div>
  );
}

// ── VIEW 4: Split Pane ───────────────────────────────────────────────────────

function SplitView({ clients, onEdit, onReload }) {
  const [sel,setSel]     = useState(null);
  const [pays,setPays]   = useState([]);
  const [adding,setAdd]  = useState(false);
  const [pf,setPf]       = useState({type:'payment',amount:'',note:'',referral_name:'',referral_fee:''});
  const [busy,setBusy]   = useState(false);

  const client = clients.find(c=>c.id===sel)||null;

  useEffect(() => {
    if(!sel) return;
    api.get(`/clients/${sel}/payments`).then(r=>setPays(r||[])).catch(()=>setPays([]));
  }, [sel, clients]);

  const addPay = async () => {
    if(!sel||busy) return; setBusy(true);
    try {
      await api.post(`/clients/${sel}/payments`,{type:pf.type,amount:parseFloat(pf.amount)||0,note:pf.note,referral_name:pf.referral_name.trim(),referral_fee:parseFloat(pf.referral_fee)||0});
      setPays(await api.get(`/clients/${sel}/payments`)||[]);
      setAdd(false); setPf({type:'payment',amount:'',note:'',referral_name:'',referral_fee:''}); onReload(); toast('Добавлено','info');
    } catch(e){toast(e.message,'danger');} finally{setBusy(false);}
  };

  const delPay = async pid => {
    if(!confirm('Удалить?')) return;
    await api.delete(`/clients/${sel}/payments/${pid}`);
    setPays(await api.get(`/clients/${sel}/payments`)||[]); onReload();
  };

  const move = async patch => { try { await api.post(`/clients/${sel}/move`,patch); onReload(); } catch(e){toast(e.message,'danger');} };

  const TC = t => t==='payment'?'#4ade80':t==='revision'?'#a855f7':'#64748b';
  const TL = t => t==='payment'?'Оплата':t==='revision'?'Правка':'Заметка';

  return (
    <div style={{ display:'flex', flex:1, overflow:'hidden' }}>
      {/* Список */}
      <div style={{ width:300, flexShrink:0, borderRight:'1px solid rgba(34,211,238,.12)', overflowY:'auto', background:'rgba(8,13,18,.98)' }}>
        <div style={{ padding:'10px 16px', borderBottom:'1px solid rgba(34,211,238,.08)', display:'flex', justifyContent:'space-between', fontSize:13, color:'#64748b' }}>
          <span>{clients.length} клиентов</span>
          <span style={{color:'#f43f5e'}}>{clients.filter(c=>{const d=daysUntil(c.deadline_at);return d!==null&&d<=3&&c.status!=='paid';}).length} горят</span>
        </div>
        {clients.map(c=>{
          const st = crmStatus(c.status);
          const bal = (c.price||0)-(c.advance||0);
          const days = daysUntil(c.deadline_at);
          const fire = days!==null&&days<=3&&c.status!=='paid';
          const act = sel===c.id;
          return (
            <div key={c.id} onClick={()=>setSel(c.id)}
              style={{ padding:'12px 16px', borderBottom:'1px solid rgba(34,211,238,.05)', cursor:'pointer', display:'flex', alignItems:'center', gap:12, background:act?'rgba(34,211,238,.08)':'transparent', borderLeft:`3px solid ${act?'#34D399':'transparent'}`, transition:'background .1s' }}>
              <div style={{ width:36, height:36, borderRadius:'50%', background:st.c+'20', border:`2px solid ${st.c}44`, display:'flex', alignItems:'center', justifyContent:'center', fontSize:14, fontWeight:900, color:st.c, flexShrink:0 }}>
                {(c.name||'?')[0].toUpperCase()}
              </div>
              <div style={{flex:1,minWidth:0}}>
                <div style={{fontSize:14,fontWeight:700,overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>{c.name} {fire&&'🔥'} {c.tier==='bad'&&'💀'}</div>
                <div style={{fontSize:12,color:st.c,marginTop:1}}>{st.l}</div>
              </div>
              <div style={{textAlign:'right',flexShrink:0}}>
                <div style={{fontSize:13,fontWeight:800,color:'#34D399'}}>{fmtRub(c.price)}</div>
                <div style={{fontSize:11,color:bal>0?'#fb923c':'#4ade80'}}>{bal>0?`−${fmtRub(bal)}`:'Закрыт'}</div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Детали */}
      <div style={{flex:1,overflowY:'auto',padding:24}}>
        {!client ? (
          <div style={{padding:'80px 0',textAlign:'center',color:'#4a6780',fontSize:16}}>👈 Выбери клиента слева</div>
        ) : (
          <>
            {/* Шапка */}
            <div style={{display:'flex',alignItems:'flex-start',gap:16,marginBottom:24}}>
              <div style={{width:60,height:60,borderRadius:'50%',background:crmStatus(client.status).c+'20',border:`2px solid ${crmStatus(client.status).c}55`,display:'flex',alignItems:'center',justifyContent:'center',fontSize:24,fontWeight:900,color:crmStatus(client.status).c,flexShrink:0}}>
                {(client.name||'?')[0].toUpperCase()}
              </div>
              <div style={{flex:1}}>
                <div style={{fontSize:22,fontWeight:900,marginBottom:4}}>{client.name} {client.tier==='bad'&&'💀'}</div>
                {client.company&&<div style={{fontSize:14,color:'#64748b',marginBottom:4}}>{client.company}</div>}
                {client.contact&&<div style={{fontSize:14,color:'#34D399',marginBottom:8}}>{client.contact}</div>}
                <div style={{display:'flex',gap:8,flexWrap:'wrap'}}>
                  <StatusBadge status={client.status} size="md"/>
                  <TierBadge tier={client.tier}/>
                  {client.revisions_count>0&&<span style={{fontSize:12,fontWeight:600,padding:'3px 10px',borderRadius:6,border:'1px solid rgba(244,63,94,.4)',color:'#f43f5e',background:'rgba(244,63,94,.08)'}}>✏ Правок: {client.revisions_count}</span>}
                </div>
              </div>
              <div style={{display:'flex',gap:8,flexWrap:'wrap',flexShrink:0}}>
                <Btn onClick={()=>onEdit(client)}>✏ Редактировать</Btn>
                {(client.status==='paid'||client.status==='ready')&&<Btn variant="danger" onClick={async()=>{await api.post(`/clients/${client.id}/move`,{status:'revisions'});await api.post(`/clients/${client.id}/payments`,{type:'revision',amount:0,note:'Правки'});onReload();}}>✏ На правки</Btn>}
                {client.status!=='paid'&&<Btn variant="success" size="md" onClick={()=>closeOrder(client,()=>{onReload();setSel(null);})}>💰 Закрыть заказ</Btn>}
                <Btn onClick={()=>{move({archived:1});setSel(null);}} style={{borderColor:'rgba(100,116,139,.3)',color:'#94a3b8'}}>🗄 В архив</Btn>
              </div>
            </div>

            {/* Финансы */}
            <div style={{display:'grid',gridTemplateColumns:'repeat(3,1fr)',gap:12,marginBottom:16}}>
              {[
                {k:'Бюджет',    v:fmtRub(client.price),   c:'#34D399'},
                {k:'Получено',  v:fmtRub(client.advance),  c:'#4ade80'},
                {k:'Остаток',   v:fmtRub((client.price||0)-(client.advance||0)), c:((client.price||0)-(client.advance||0))>0?'#fb923c':'#4ade80'},
              ].map(({k,v,c})=>(
                <div key={k} style={{...S.card,padding:'14px 16px'}}>
                  <div style={{fontSize:12,color:'#64748b',marginBottom:4}}>{k}</div>
                  <div style={{fontSize:22,fontWeight:900,color:c}}>{v}</div>
                </div>
              ))}
            </div>
            {client.price>0&&<div style={{marginBottom:16}}><ProgressBar value={client.advance||0} max={client.price} height={8} color={((client.price||0)-(client.advance||0))<=0?'#4ade80':'#34D399'}/><div style={{fontSize:11,color:'#64748b',marginTop:4,textAlign:'right'}}>{Math.min(100,Math.round(((client.advance||0)/(client.price||1))*100))}% оплачено</div></div>}

            {/* Реферал */}
            {client.referral_name&&(
              <div style={{...S.card,padding:'12px 16px',marginBottom:14,display:'flex',alignItems:'center',gap:12,border:`1px solid ${client.referral_paid?'rgba(74,222,128,.2)':'rgba(251,146,60,.2)'}`}}>
                <span style={{fontSize:22}}>🤝</span>
                <div style={{flex:1}}>
                  <div style={{fontSize:13,fontWeight:700,color:client.referral_paid?'#4ade80':'#fb923c'}}>{client.referral_name}</div>
                  <div style={{fontSize:12,color:'#64748b'}}>Вознаграждение реферала · {fmtRub(client.referral_fee)}</div>
                </div>
                <span style={{fontSize:12,padding:'3px 10px',borderRadius:6,background:client.referral_paid?'rgba(74,222,128,.12)':'rgba(251,146,60,.1)',border:`1px solid ${client.referral_paid?'rgba(74,222,128,.4)':'rgba(251,146,60,.4)'}`,color:client.referral_paid?'#4ade80':'#fb923c',fontWeight:700}}>
                  {client.referral_paid?'✓ Выплачено':'Ожидает выплаты'}
                </span>
              </div>
            )}

            {/* Дедлайн */}
            {client.deadline_at&&<div style={{...S.card,border:`1px solid ${urgColor(daysUntil(client.deadline_at))}44`,padding:'12px 16px',marginBottom:14,display:'flex',alignItems:'center',gap:12}}>
              <span style={{fontSize:24}}>📅</span>
              <div>
                <div style={{fontSize:16,fontWeight:700,color:urgColor(daysUntil(client.deadline_at))}}>{fmtDate(client.deadline_at)}</div>
                <div style={{fontSize:12,color:'#64748b',marginTop:1}}>{daysUntil(client.deadline_at)<=0?'Просрочен!':`Через ${daysUntil(client.deadline_at)} дней`}</div>
              </div>
            </div>}

            {/* Заметки */}
            {client.notes&&<div style={{...S.card,padding:'14px 16px',marginBottom:14,fontSize:14,lineHeight:1.7,color:'#94a3b8',whiteSpace:'pre-wrap'}}>{client.notes}</div>}

            {/* История */}
            <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:12}}>
              <div style={{fontSize:15,fontWeight:700}}>История событий</div>
              <div style={{display:'flex',gap:8}}>
                <Btn size="sm" variant="success" onClick={()=>{setPf({type:'payment',amount:'',note:''});setAdd(true);}}>+ Платёж</Btn>
                <Btn size="sm" onClick={()=>{setPf({type:'revision',amount:'0',note:''});setAdd(true);}} style={{borderColor:'rgba(168,85,247,.4)',color:'#a855f7',background:'rgba(168,85,247,.08)'}}>+ Правка</Btn>
              </div>
            </div>

            {adding&&(
              <div style={{...S.card,padding:16,marginBottom:14}}>
                <div style={{display:'flex',gap:8,marginBottom:12}}>
                  {['payment','revision','note'].map(t=>(
                    <button key={t} onClick={()=>setPf(f=>({...f,type:t}))}
                      style={{background:pf.type===t?TC(t)+'20':'rgba(255,255,255,.04)',border:`1px solid ${TC(t)}${pf.type===t?'88':'33'}`,color:TC(t),borderRadius:7,padding:'6px 14px',cursor:'pointer',fontSize:12,fontWeight:600,transition:'all .1s'}}>
                      {TL(t)}
                    </button>
                  ))}
                </div>
                <div style={{display:'flex',gap:10,alignItems:'center',flexWrap:'wrap'}}>
                  {pf.type!=='revision'&&<input type="number" placeholder="Сумма ₽" value={pf.amount} onChange={e=>setPf(f=>({...f,amount:e.target.value}))} style={{width:130,fontSize:15}}/>}
                  <input placeholder="Заметка..." value={pf.note} onChange={e=>setPf(f=>({...f,note:e.target.value}))} style={{flex:1,minWidth:150}}/>
                  <Btn variant="primary" onClick={addPay} disabled={busy} size="md">{busy?<span className="spinner"/>:'Добавить'}</Btn>
                  <Btn onClick={()=>setAdd(false)} size="md">Отмена</Btn>
                </div>
                {pf.type==='payment'&&(
                  <div style={{display:'flex',gap:10,alignItems:'center',marginTop:10,flexWrap:'wrap'}}>
                    <span style={{fontSize:12,color:'#fde047',fontWeight:600,flexShrink:0}}>🤝 Рефералка:</span>
                    <input placeholder="Кому (имя/ник)" value={pf.referral_name} onChange={e=>setPf(f=>({...f,referral_name:e.target.value}))} style={{flex:1,minWidth:120,fontSize:13}}/>
                    <input type="number" placeholder="Сумма ₽" value={pf.referral_fee} onChange={e=>setPf(f=>({...f,referral_fee:e.target.value}))} style={{width:110,fontSize:13}}/>
                    {pf.referral_fee>0&&<span style={{fontSize:11,color:'#fb923c'}}>{fmtRub(parseFloat(pf.referral_fee)||0)} уйдёт</span>}
                  </div>
                )}
                {pf.type==='revision'&&<div style={{fontSize:12,color:'#a855f7',marginTop:10,padding:'6px 12px',background:'rgba(168,85,247,.08)',borderLeft:'3px solid #a855f7',borderRadius:'0 6px 6px 0'}}>⚠ Правка не меняет сумму «Получено» - это отдельное событие</div>}
              </div>
            )}

            <div style={{display:'flex',flexDirection:'column',gap:8}}>
              {pays.length===0&&!adding&&<div style={{...S.surface,padding:'24px 0',textAlign:'center',fontSize:14,color:'#4a6780'}}>Событий нет - добавь платёж или правку</div>}
              {pays.map(p=>(
                <div key={p.id} style={{display:'flex',alignItems:'center',gap:12,...S.surface,padding:'12px 16px'}}>
                  <div style={{width:36,height:36,borderRadius:'50%',background:TC(p.type)+'18',border:`2px solid ${TC(p.type)}44`,display:'flex',alignItems:'center',justifyContent:'center',fontSize:16,color:TC(p.type),flexShrink:0}}>
                    {p.type==='payment'?'₽':p.type==='revision'?'✏':'·'}
                  </div>
                  <div style={{flex:1}}>
                    <div style={{fontSize:14,fontWeight:600}}>{p.note||TL(p.type)}</div>
                    <div style={{fontSize:12,color:'#64748b',marginTop:2}}>{fmtDate(p.created_at)}</div>
                    {p.referral_name&&p.referral_fee>0&&(
                      <div style={{fontSize:12,color:'#fde047',marginTop:4,display:'flex',alignItems:'center',gap:6}}>
                        <span>🤝</span>
                        <span style={{fontWeight:700}}>{p.referral_name}</span>
                        <span style={{color:'#fb923c',fontWeight:600}}>{fmtRub(p.referral_fee)}</span>
                      </div>
                    )}
                  </div>
                  <span style={{fontSize:11,fontWeight:700,padding:'3px 10px',border:`1px solid ${TC(p.type)}44`,color:TC(p.type),borderRadius:5,background:TC(p.type)+'10'}}>{TL(p.type)}</span>
                  {p.type==='payment'&&p.amount>0&&(
                    <div style={{textAlign:'right',minWidth:90}}>
                      <div style={{fontSize:16,fontWeight:800,color:'#4ade80'}}>+{fmtRub(p.amount)}</div>
                      {p.referral_fee>0&&<div style={{fontSize:11,color:'#fde047',marginTop:1}}>чистыми: {fmtRub(p.amount-p.referral_fee)}</div>}
                    </div>
                  )}
                  <button onClick={()=>delPay(p.id)} style={{background:'none',border:'none',color:'#4a6780',cursor:'pointer',fontSize:16,padding:'2px 6px',borderRadius:5,transition:'color .1s'}} onMouseEnter={e=>e.currentTarget.style.color='#f43f5e'} onMouseLeave={e=>e.currentTarget.style.color='#4a6780'}>✕</button>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

// ── VIEW 5: Salary ───────────────────────────────────────────────────────────

function SalaryView({ clients, allClients=[] }) {
  const [split,    setSplit]    = useState(()=>lsGet('clients_split',60));
  const [taxPct,   setTaxPct]   = useState(()=>lsGet('clients_tax_pct',6));
  const [aiPct,    setAiPct]    = useState(()=>lsGet('clients_ai_pct',20));
  const [czk,      setCzk]      = useState(()=>lsGet('clients_czk_rate',4.1)); // 1 RUB = X CZK
  const [allPay,   setAllPay]   = useState([]);
  const [closed,   setClosed]   = useState({});
  const [manModal, setManModal] = useState(null);
  const [expanded, setExpanded] = useState({});

  const saveSplit  = v => { setSplit(v);  lsSet('clients_split',v); };
  const saveTaxPct = v => { setTaxPct(v); lsSet('clients_tax_pct',v); };
  const saveAiPct  = v => { setAiPct(v);  lsSet('clients_ai_pct',v); };
  const saveCzk    = v => { setCzk(v);    lsSet('clients_czk_rate',v); };
  const fmtCzk     = rub => Math.round(rub / czk).toLocaleString('cs-CZ') + ' Kč';

  // Расчёт долей: Доля A total = split%, из них aiPct% → нейронка, остаток → A net. Доля B = (100-split)%
  const kentPct   = 100 - split;
  const calcShares = received => {
    const afterTax  = received * (1 - taxPct/100);
    const ivan      = afterTax * (split/100);
    const aiCost    = ivan * (aiPct/100);
    const ivanNet   = ivan - aiCost;
    const kent      = afterTax * (kentPct/100);
    return { afterTax, ivan, aiCost, ivanNet, kent };
  };

  const loadClosed = () => api.get('/clients/salary/months').then(rows => {
    const map = {};
    (rows||[]).forEach(r => { map[r.month_key] = r; });
    setClosed(map);
  }).catch(()=>{});

  const saveClosed = async (data) => {
    await api.post('/clients/salary/close', data).catch(()=>{});
    await loadClosed();
  };

  const toggleExp  = mk => setExpanded(e=>({...e,[mk]:!e[mk]}));

  useEffect(()=>{ api.get('/clients/payments/all').then(r=>setAllPay(r||[])).catch(()=>{}); },[]);
  useEffect(()=>{ loadClosed(); },[]);

  // Авто-обновление курса CZK раз в день через Frankfurter API
  useEffect(()=>{
    const today = new Date().toISOString().slice(0,10);
    if(localStorage.getItem('czk_rate_date') === today) return;
    fetch('https://api.frankfurter.app/latest?from=CZK&to=RUB')
      .then(r=>r.json())
      .then(data=>{
        const rate = data?.rates?.RUB;
        if(rate && rate > 0){
          saveCzk(parseFloat(rate.toFixed(2)));
          localStorage.setItem('czk_rate_date', today);
        }
      })
      .catch(()=>{}); // если нет инета - оставляем ручной курс
  },[]);

  // Используем allClients из пропсов (загружено в ClientsView), не делаем дублирующий fetch
  const allCl = allClients.length > 0 ? allClients : clients;
  // Истинная сумма полученных: поле advance накапливается с каждым платежом в БД
  const trueReceived = allCl.reduce((s,c)=>s+(c.advance||0), 0);

  const refClients   = allCl.filter(c=>c.referral_fee>0);
  const totalRefFee  = refClients.reduce((s,c)=>s+(c.referral_fee||0),0);
  const paidRefFee   = refClients.filter(c=>c.referral_paid).reduce((s,c)=>s+(c.referral_fee||0),0);
  const unpaidRefFee = totalRefFee - paidRefFee;

  const now=new Date(), curMK=monthKey(now);

  // Платежи из БД, сгруппированные по месяцу.
  // Включаем все платежи (в т.ч. от архивных клиентов) - для закрытых месяцев
  // всё равно используется снимок, поэтому двойного счёта нет.
  const paysByMonth = useMemo(()=>{
    const map={};
    allPay.filter(p=>p.type==='payment'&&p.amount>0).forEach(p=>{
      const k=monthKey(new Date(p.created_at*1000));
      if(!map[k]) map[k]={received:0,referral_total:0,items:[]};
      map[k].received+=p.amount;
      map[k].referral_total+=(p.referral_fee||0);
      map[k].items.push(p);
    });
    return map;
  },[allPay]);

  // Рефералки суммарно из платежей (точнее чем с уровня клиента)
  const totalRefFromPayments = useMemo(()=>
    allPay.filter(p=>p.type==='payment'&&(p.referral_fee||0)>0).reduce((s,p)=>s+(p.referral_fee||0),0),
  [allPay]);

  // Все месяцы с данными (закрытые снимки + БД-платежи + текущий), новейшие первыми
  const allMonths = useMemo(()=>{
    const keys = new Set([curMK, ...Object.keys(closed), ...Object.keys(paysByMonth)]);
    return Array.from(keys).sort().reverse();
  },[curMK, closed, paysByMonth]);

  // Расчёт месяца: если закрыт - берём снимок из БД
  const calcM = mk => {
    if(closed[mk]) {
      const r = closed[mk];
      // ivan = полная доля (ivan_salary хранится после вычета нейронки → добавляем обратно)
      const ivanFull = (r.ivan_salary||0) + (r.ai_cost||0);
      return {
        received: r.received, tax: r.tax,
        ivan: ivanFull, ivanNet: r.ivan_salary, aiCost: r.ai_cost,
        kent: r.kent_salary, partner: r.kent_salary,
        referral_total: r.referral_total, other: r.other,
        total_withdrawn: r.total_withdrawn, note: r.note,
        frozen: true,
      };
    }
    const received       = paysByMonth[mk]?.received || 0;
    const referral_total = paysByMonth[mk]?.referral_total || 0;
    const tax            = received*(taxPct/100);
    const shares         = calcShares(received);
    return { received, tax, ivan:shares.ivan, ivanNet:shares.ivanNet, aiCost:shares.aiCost, kent:shares.kent, partner:shares.kent, referral_total, other:0, total_withdrawn:0, frozen:false };
  };

  // Согласованный итог: закрытые → снимок, открытые → БД
  const reconciledTotal = useMemo(()=>{
    return allMonths.reduce((sum, mk) => {
      if(closed[mk]) return sum + (closed[mk].received || 0);
      return sum + (paysByMonth[mk]?.received || 0);
    }, 0);
  },[allMonths, closed, paysByMonth]);

  // Суммарно снято зарплатой по всем закрытым месяцам
  const totalWithdrawn = useMemo(()=>{
    return Object.values(closed).reduce((s,r)=>s+(r.total_withdrawn||0),0);
  },[closed]);

  // Правильный итог долей: закрытые месяцы → фактические снимки из БД,
  // открытые → расчёт по текущим ставкам. Это исправляет баг когда
  // смена ставки пересчитывала всю историю включая закрытые месяцы.
  const reconciledShares = useMemo(()=>{
    let tax=0, ivan=0, aiCost=0, ivanNet=0, kent=0;
    const kPct = 100 - split;
    allMonths.forEach(mk=>{
      if(closed[mk]){
        const r = closed[mk];
        tax    += r.tax         || 0;
        aiCost += r.ai_cost     || 0;
        ivanNet+= r.ivan_salary || 0;
        ivan   += (r.ivan_salary||0) + (r.ai_cost||0);
        kent   += r.kent_salary || 0;
      } else {
        const received = paysByMonth[mk]?.received || 0;
        const afterTax = received * (1 - taxPct/100);
        const ivanShare = afterTax * (split/100);
        const aiShare   = ivanShare * (aiPct/100);
        tax    += received * (taxPct/100);
        aiCost += aiShare;
        ivanNet+= ivanShare - aiShare;
        ivan   += ivanShare;
        kent   += afterTax * (kPct/100);
      }
    });
    return { tax, ivan, aiCost, ivanNet, kent };
  },[allMonths, closed, paysByMonth, taxPct, split, aiPct]);

  // Ожидается по ВСЕМ контрактам (активные + архив с долгом)
  const pendingTotal = allCl.reduce((a,c)=>a+Math.max(0,(c.price||0)-(c.advance||0)),0);

  const closeAuto = mk => {
    const m = calcM(mk);
    const shares = calcShares(m.received);
    const data = {
      month_key: mk,
      received: m.received,
      tax: m.tax,
      ivan_salary: Math.round(shares.ivan),   // полная доля, нейронка отдельно
      kent_salary: Math.round(shares.kent),
      ai_cost: Math.round(shares.aiCost),
      referral_total: m.referral_total,
      other: 0,
      note: '',
      manual: 0,
    };
    if(!confirm(`Закрыть ${monthLabel(mk)}?\n\nДоля A: ${fmtRub(data.salary_a)}\nДоля B: ${fmtRub(data.salary_b)}\nНалог: ${fmtRub(data.tax)}\n\nЭто зафиксирует цифры в базе.`)) return;
    saveClosed(data).then(()=>toast(`${monthLabel(mk)} закрыт ✓`,'info'));
  };

  const openM = mk => {
    api.delete(`/clients/salary/months/${mk}`).then(()=>{ loadClosed(); toast(`${monthLabel(mk)} открыт`,'warn'); }).catch(()=>{});
  };

  return (
    <div style={{flex:1,overflowY:'auto',padding:20}}>

      {/* ── НАСТРОЙКИ ────────────────────────────────────────────────────── */}
      <div style={{...S.card,padding:'14px 20px',marginBottom:16,display:'flex',gap:24,alignItems:'center',flexWrap:'wrap'}}>
        <div style={{flex:1,minWidth:220}}>
          <div style={{display:'flex',justifyContent:'space-between',marginBottom:6}}>
            <span style={{fontSize:12,color:'#64748b'}}>Разделение</span>
            <span style={{fontSize:13,fontWeight:700}}>
              <span style={{color:'#34D399'}}>Доля A {split}%</span>
              <span style={{color:'#4a6780',margin:'0 6px'}}>÷</span>
              <span style={{color:'#a855f7'}}>Доля B {100-split}%</span>
            </span>
          </div>
          <input type="range" min={0} max={100} value={split} onChange={e=>saveSplit(parseInt(e.target.value))}
            style={{width:'100%',accentColor:'#a855f7',height:5,cursor:'pointer'}}/>
        </div>
        <div style={{flexShrink:0}}>
          <div style={{fontSize:12,color:'#64748b',marginBottom:5}}>Налог %</div>
          <div style={{display:'flex',gap:4}}>
            {[0,4,6,13].map(p=>(
              <button key={p} onClick={()=>saveTaxPct(p)}
                style={{background:taxPct===p?'rgba(253,224,71,.15)':'rgba(255,255,255,.05)',border:`2px solid ${taxPct===p?'#fde047':'rgba(255,255,255,.1)'}`,color:taxPct===p?'#fde047':'#94a3b8',borderRadius:6,padding:'4px 10px',cursor:'pointer',fontSize:13,fontWeight:700}}>
                {p}%
              </button>
            ))}
          </div>
        </div>
        <div style={{flexShrink:0}}>
          <div style={{fontSize:12,color:'#64748b',marginBottom:5}}>Нейронка (расходы) %</div>
          <div style={{display:'flex',gap:4}}>
            {[10,15,20,25,30].map(p=>(
              <button key={p} onClick={()=>saveAiPct(p)}
                style={{background:aiPct===p?'rgba(148,163,184,.15)':'rgba(255,255,255,.05)',border:`2px solid ${aiPct===p?'#94a3b8':'rgba(255,255,255,.1)'}`,color:aiPct===p?'#94a3b8':'#64748b',borderRadius:6,padding:'4px 10px',cursor:'pointer',fontSize:13,fontWeight:700}}>
                {p}%
              </button>
            ))}
          </div>
        </div>
        <div style={{flexShrink:0}}>
          <div style={{fontSize:12,color:'#64748b',marginBottom:5}}>🇨🇿 Курс (₽ → Kč)</div>
          <div style={{display:'flex',alignItems:'center',gap:6}}>
            <span style={{fontSize:11,color:'#4a6780'}}>1 Kč =</span>
            <input type="number" min={1} max={20} step={0.1} value={czk}
              onChange={e=>saveCzk(parseFloat(e.target.value)||4.1)}
              style={{width:56,fontSize:14,fontWeight:700,textAlign:'center',borderRadius:6,padding:'4px 6px',background:'rgba(255,255,255,.06)',border:'1px solid rgba(255,255,255,.15)',color:'#e2e8f0'}}/>
            <span style={{fontSize:11,color:'#4a6780'}}>₽</span>
          </div>
        </div>
      </div>

      {/* ── ГЛАВНЫЙ РАСЧЁТНЫЙ БЛОК ─────────────────────────────────────────── */}
      {(()=>{
        const rec = reconciledShares;
        const pen = calcShares(pendingTotal);
        // Доля A получает полную долю - нейронка это её расходы, не вычет
        const ivanInHands = rec.ivan - totalRefFromPayments;
        const gap = trueReceived - reconciledTotal;  // разрыв между advance в БД и записями платежей

        return (
          <>
            {/* ═══ ГЛАВНАЯ КАССА ═══════════════════════════════════════════ */}
            {(()=>{
              const totalContracts = trueReceived + pendingTotal;
              const pct = totalContracts > 0 ? Math.round(trueReceived / totalContracts * 100) : 0;
              // Проекция с учётом ВСЕХ контрактов (получено + ждём)
              const projIvan = totalContracts*(1-taxPct/100)*(split/100) - totalRefFee;
              const projKent = totalContracts*(1-taxPct/100)*((100-split)/100);
              // Активные сейчас (в работе или правки)
              const inProgress = clients.filter(c=>c.status==='in_progress'||c.status==='revisions'||c.status==='ready'||c.status==='ready_call');
              return (
            <div style={{...S.card,border:'2px solid rgba(34,211,238,.35)',background:'rgba(34,211,238,.04)',padding:20,marginBottom:12}}>

              {/* Строка 1: В ОБОРОТЕ - главная цифра */}
              <div style={{marginBottom:14}}>
                <div style={{fontSize:11,color:'#64748b',letterSpacing:1,textTransform:'uppercase',marginBottom:4}}>💼 В ОБОРОТЕ (получено − выплачено ЗП)</div>
                <div style={{display:'flex',justifyContent:'space-between',alignItems:'flex-end',flexWrap:'wrap',gap:8}}>
                  <div style={{fontSize:48,fontWeight:900,color:'#34D399',lineHeight:1}}>{fmtRub(trueReceived-totalWithdrawn)}</div>
                  <div style={{textAlign:'right',fontSize:12,color:'#64748b'}}>
                    <span style={{color:'#4ade80',fontWeight:700}}>{fmtRub(trueReceived)}</span> получено
                    <span style={{margin:'0 8px',color:'#64748b'}}>−</span>
                    <span style={{color:'#4ade80',fontWeight:700}}>{fmtRub(totalWithdrawn)}</span> ЗП
                    <span style={{margin:'0 8px',color:'#4a6780'}}>+</span>
                    <span style={{color:'#fb923c',fontWeight:700}}>{fmtRub(pendingTotal)}</span> ждём
                  </div>
                </div>

                {/* Прогресс-бар - % выполнения контрактов */}
                <div style={{marginTop:10,background:'rgba(0,0,0,.3)',borderRadius:6,height:8,overflow:'hidden'}}>
                  <div style={{width:pct+'%',height:'100%',background:'linear-gradient(90deg,#34D399,#4ade80)',borderRadius:6,transition:'width .5s'}}/>
                </div>
                <div style={{display:'flex',justifyContent:'space-between',fontSize:10,color:'#64748b',marginTop:3}}>
                  <span>Получено {pct}% от всех контрактов ({fmtRub(totalContracts)})</span>
                  <span>Осталось {fmtRub(pendingTotal)}</span>
                </div>
              </div>

              {/* Доля A / Доля B - сначала факт, потом ожидание */}
              <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:8,marginBottom:14,borderTop:'1px solid rgba(34,211,238,.12)',paddingTop:12}}>

                {/* Доля A */}
                <div style={{background:'rgba(34,211,238,.06)',border:'1px solid rgba(34,211,238,.18)',borderRadius:8,padding:'10px 12px'}}>
                  <div style={{fontSize:10,color:'#64748b',marginBottom:6}}>👤 Доля A {split}%</div>
                  {/* Факт - что уже на руках */}
                  <div style={{marginBottom:8}}>
                    <div style={{fontSize:10,color:'#64748b',marginBottom:2}}>Сейчас на руках</div>
                    <div style={{fontSize:20,fontWeight:900,color:'#34D399'}}>{fmtRub(ivanInHands)}</div>
                    {totalRefFromPayments>0&&<div style={{fontSize:10,color:'#fb923c',marginTop:1}}>после вычета рефералок {fmtRub(totalRefFromPayments)}</div>}
                  </div>
                  {/* Ожидаем */}
                  {pen.ivan>0&&<div style={{borderTop:'1px solid rgba(34,211,238,.1)',paddingTop:7}}>
                    <div style={{fontSize:10,color:'#64748b',marginBottom:2}}>Ждём ещё</div>
                    <div style={{fontSize:15,fontWeight:700,color:'#fb923c'}}>{fmtRub(pen.ivan)}</div>
                    <div style={{fontSize:10,color:'#4a6780',marginTop:2}}>Итого будет: <span style={{color:'#34D399',fontWeight:700}}>{fmtRub(ivanInHands+pen.ivan)}</span></div>
                  </div>}
                </div>

                {/* Доля B */}
                <div style={{background:'rgba(168,85,247,.06)',border:'1px solid rgba(168,85,247,.18)',borderRadius:8,padding:'10px 12px'}}>
                  <div style={{fontSize:10,color:'#64748b',marginBottom:6}}>🤝 Доля B {kentPct}%</div>
                  {/* Факт */}
                  <div style={{marginBottom:8}}>
                    <div style={{fontSize:10,color:'#64748b',marginBottom:2}}>Сейчас на руках</div>
                    <div style={{fontSize:20,fontWeight:900,color:'#a855f7'}}>{fmtRub(rec.kent)}</div>
                  </div>
                  {/* Ожидаем */}
                  {pen.kent>0&&<div style={{borderTop:'1px solid rgba(168,85,247,.1)',paddingTop:7}}>
                    <div style={{fontSize:10,color:'#64748b',marginBottom:2}}>Ждём ещё</div>
                    <div style={{fontSize:15,fontWeight:700,color:'#fb923c'}}>{fmtRub(pen.kent)}</div>
                    <div style={{fontSize:10,color:'#4a6780',marginTop:2}}>Итого будет: <span style={{color:'#a855f7',fontWeight:700}}>{fmtRub(rec.kent+pen.kent)}</span></div>
                  </div>}
                </div>
              </div>

              {/* В процессе сейчас */}
              {inProgress.length>0&&(
                <div style={{borderTop:'1px solid rgba(34,211,238,.1)',paddingTop:10}}>
                  <div style={{fontSize:10,color:'#64748b',marginBottom:6}}>⚡ В ПРОЦЕССЕ СЕЙЧАС ({inProgress.length})</div>
                  <div style={{display:'flex',gap:6,flexWrap:'wrap'}}>
                    {inProgress.map(c=>{
                      const st=crmStatus(c.status);
                      const rem=Math.max(0,(c.price||0)-(c.advance||0));
                      return (
                        <div key={c.id} style={{background:'rgba(0,0,0,.25)',border:`1px solid ${st.c}30`,borderLeft:`3px solid ${st.c}`,borderRadius:7,padding:'5px 10px',fontSize:12}}>
                          <span style={{fontWeight:700,color:'#e2e8f0'}}>{c.name}</span>
                          <span style={{color:'#4a6780',margin:'0 5px'}}>·</span>
                          <span style={{color:st.c,fontSize:10}}>{st.l}</span>
                          {rem>0&&<span style={{color:'#fb923c',marginLeft:6,fontWeight:700}}>{fmtRub(rem)} ждём</span>}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
              );
            })()}

            {/* Получено сейчас - блок под итого */}
            <div style={{...S.card,padding:'12px 18px',marginBottom:12,display:'flex',gap:20,alignItems:'center',flexWrap:'wrap'}}>
              <div>
                <div style={{fontSize:10,color:'#64748b',marginBottom:2}}>💰 Получено всего</div>
                <div style={{fontSize:24,fontWeight:900,color:'#4ade80'}}>{fmtRub(trueReceived)}</div>
              </div>
              <div style={{width:1,background:'rgba(34,211,238,.1)',alignSelf:'stretch'}}/>
              <div style={{textAlign:'left'}}>
                <div style={{fontSize:10,color:'#64748b',marginBottom:2}}>Откуда</div>
                <div style={{fontSize:11,color:'#94a3b8'}}>
                  {clients.length} активных · {allCl.length-clients.length} в архиве
                </div>
              </div>
            </div>

            {/* ═══ В ОБОРОТЕ - ГЛАВНОЕ ЧИСЛО ═══════════════════════════════ */}
            <div style={{...S.card,border:'2px solid rgba(34,211,238,.3)',background:'rgba(34,211,238,.04)',padding:'18px 20px',marginBottom:12}}>
              <div style={{display:'grid',gridTemplateColumns:'1fr auto 1fr auto 1fr',gap:0,alignItems:'center'}}>
                <div style={{textAlign:'center'}}>
                  <div style={{fontSize:10,color:'#64748b',marginBottom:4,textTransform:'uppercase',letterSpacing:1}}>💰 Получено всего</div>
                  <div style={{fontSize:28,fontWeight:900,color:'#4ade80'}}>{fmtRub(trueReceived)}</div>
                </div>
                <div style={{textAlign:'center',fontSize:22,color:'#4a6780',padding:'0 16px'}}>−</div>
                <div style={{textAlign:'center'}}>
                  <div style={{fontSize:10,color:'#64748b',marginBottom:4,textTransform:'uppercase',letterSpacing:1}}>✅ Выплачено зарплат</div>
                  <div style={{fontSize:28,fontWeight:900,color:'#4ade80'}}>{fmtRub(totalWithdrawn)}</div>
                  {Object.keys(closed).length>0&&<div style={{fontSize:10,color:'#4a6780',marginTop:2}}>{Object.keys(closed).length} мес. закрыто</div>}
                </div>
                <div style={{textAlign:'center',fontSize:22,color:'#4a6780',padding:'0 16px'}}>=</div>
                <div style={{textAlign:'center',background:'rgba(34,211,238,.12)',borderRadius:10,padding:'10px 14px',border:'1px solid rgba(34,211,238,.25)'}}>
                  <div style={{fontSize:10,color:'#34D399',marginBottom:4,textTransform:'uppercase',letterSpacing:1,fontWeight:700}}>💼 В ОБОРОТЕ</div>
                  <div style={{fontSize:34,fontWeight:900,color:(trueReceived-totalWithdrawn)>0?'#34D399':'#f43f5e'}}>{fmtRub(trueReceived-totalWithdrawn)}</div>
                  <div style={{fontSize:10,color:'#4a6780',marginTop:2}}>+ ждём ещё {fmtRub(pendingTotal)}</div>
                </div>
              </div>
            </div>

            {/* ═══ ТРИ КАРТОЧКИ: ДОЛЯ A / НЕЙРОНКА / ДОЛЯ B ═══════════════════ */}
            <div style={{display:'grid',gridTemplateColumns:'1fr 1fr 1fr',gap:10,marginBottom:12}}>

              {/* Доля A */}
              <div style={{...S.card,border:'1px solid rgba(34,211,238,.2)',background:'rgba(34,211,238,.04)',padding:'14px 16px'}}>
                <div style={{fontSize:12,fontWeight:700,color:'#34D399',marginBottom:10}}>👤 Доля A {split}%</div>
                <div style={{fontSize:11,color:'#64748b',marginBottom:2}}>Доля (после налога)</div>
                <div style={{fontSize:26,fontWeight:900,color:'#34D399',marginBottom:10}}>{fmtRub(rec.ivan)}</div>
                <div style={{background:'rgba(0,0,0,.2)',borderRadius:7,padding:'8px 10px',fontSize:11}}>
                  {totalRefFromPayments>0&&<div style={{display:'flex',justifyContent:'space-between',marginBottom:3}}>
                    <span style={{color:'#fb923c'}}>Рефералки −</span>
                    <span style={{color:'#fb923c',fontWeight:700}}>{fmtRub(totalRefFromPayments)}</span>
                  </div>}
                  <div style={{display:'flex',justifyContent:'space-between',paddingTop:totalRefFromPayments>0?4:0,borderTop:totalRefFromPayments>0?'1px solid rgba(255,255,255,.06)':'none'}}>
                    <span style={{fontWeight:700,color:'#e2e8f0'}}>Чистыми в руки</span>
                    <span style={{fontSize:15,fontWeight:900,color:'#34D399'}}>{fmtRub(ivanInHands)}</span>
                  </div>
                  {czk>0&&<div style={{textAlign:'right',marginTop:4,paddingTop:4,borderTop:'1px solid rgba(34,211,238,.1)'}}>
                    <span style={{fontSize:13,fontWeight:800,color:'#6EE7B7'}}>≈ {fmtCzk(ivanInHands)}</span>
                    <span style={{fontSize:9,color:'#4a6780',marginLeft:4}}>по {czk} ₽/Kč</span>
                  </div>}
                </div>
                {pen.ivan>0&&<div style={{fontSize:11,color:'#fb923c',marginTop:7}}>+ ждём {fmtRub(pen.ivan)} / {fmtCzk(pen.ivan)}</div>}
              </div>

              {/* Нейронка */}
              <div style={{...S.card,border:'1px solid rgba(148,163,184,.15)',background:'rgba(20,28,40,.8)',padding:'14px 16px'}}>
                <div style={{fontSize:12,fontWeight:700,color:'#94a3b8',marginBottom:4}}>🤖 Нейронка</div>
                <div style={{fontSize:11,color:'#475569',marginBottom:10}}>{aiPct}% от доли A · на его счёт</div>
                <div style={{fontSize:11,color:'#64748b',marginBottom:2}}>Бюджет расходов</div>
                <div style={{fontSize:26,fontWeight:900,color:'#94a3b8',marginBottom:10}}>{fmtRub(rec.aiCost)}</div>
                <div style={{fontSize:11,color:'#4a6780',borderTop:'1px solid rgba(148,163,184,.1)',paddingTop:8}}>
                  <div style={{display:'flex',justifyContent:'space-between',marginBottom:3}}>
                    <span>Ожидается ещё</span><span style={{color:'#64748b'}}>{fmtRub(pen.aiCost)}</span>
                  </div>
                  <div style={{display:'flex',justifyContent:'space-between'}}>
                    <span>Всего бюджет</span><span style={{color:'#94a3b8',fontWeight:700}}>{fmtRub(rec.aiCost+pen.aiCost)}</span>
                  </div>
                </div>
              </div>

              {/* Доля B */}
              <div style={{...S.card,border:'1px solid rgba(168,85,247,.2)',background:'rgba(168,85,247,.04)',padding:'14px 16px'}}>
                <div style={{fontSize:12,fontWeight:700,color:'#a855f7',marginBottom:10}}>🤝 Доля B {kentPct}%</div>
                <div style={{fontSize:11,color:'#64748b',marginBottom:2}}>Доля (после налога)</div>
                <div style={{fontSize:26,fontWeight:900,color:'#a855f7',marginBottom:10}}>{fmtRub(rec.kent)}</div>
                <div style={{fontSize:11,color:'#4a6780',borderTop:'1px solid rgba(168,85,247,.1)',paddingTop:8}}>
                  <div style={{display:'flex',justifyContent:'space-between',marginBottom:3}}>
                    <span>Ожидается ещё</span><span style={{color:'#fb923c'}}>{fmtRub(pen.kent)}</span>
                  </div>
                  <div style={{display:'flex',justifyContent:'space-between'}}>
                    <span>Всего заработает</span><span style={{color:'#a855f7',fontWeight:700}}>{fmtRub(rec.kent+pen.kent)}</span>
                  </div>
                </div>
              </div>
            </div>

            {/* ═══ НАЛОГ (маленький) ═══════════════════════════════════════ */}
            <div style={{...S.card,padding:'10px 16px',marginBottom:12,display:'flex',alignItems:'center',gap:16,opacity:0.65}}>
              <span style={{fontSize:11,color:'#64748b'}}>🏛 Налог {taxPct}%</span>
              <span style={{fontSize:18,fontWeight:900,color:'#fde047'}}>{fmtRub(trueReceived*(taxPct/100))}</span>
              <span style={{fontSize:11,color:'#4a6780'}}>откладывать государству</span>
            </div>


            {/* ═══ РЕФЕРАЛКИ ДЕТАЛЬНО (если есть) ═══════════════════════ */}
            {refClients.length>0&&(
              <div style={{...S.card,padding:'12px 16px',marginBottom:14,border:'1px solid rgba(251,146,60,.15)'}}>
                <div style={{fontSize:12,fontWeight:700,color:'#fb923c',marginBottom:10}}>🔗 Рефералки из проектов</div>
                <div style={{display:'flex',gap:7,flexWrap:'wrap'}}>
                  {refClients.map(c=>(
                    <div key={c.id} style={{background:c.referral_paid?'rgba(74,222,128,.08)':'rgba(251,146,60,.1)',border:`1px solid ${c.referral_paid?'rgba(74,222,128,.3)':'rgba(251,146,60,.35)'}`,borderRadius:8,padding:'6px 12px',fontSize:12}}>
                      <span style={{fontWeight:700,color:c.referral_paid?'#4ade80':'#fb923c'}}>{c.referral_name}</span>
                      <span style={{color:'#64748b',margin:'0 5px'}}>·</span>
                      <span style={{fontWeight:700,color:c.referral_paid?'#4ade80':'#fb923c'}}>{fmtRub(c.referral_fee)}</span>
                      <span style={{color:'#4a6780',fontSize:11,marginLeft:5}}>({c.name})</span>
                      {c.referral_paid?<span style={{color:'#4ade80',marginLeft:5}}>✓</span>:<span style={{color:'#fb923c',marginLeft:5}}>⚡ надо выплатить</span>}
                    </div>
                  ))}
                </div>
              </div>
            )}

          </>
        );
      })()}

      {/* ── МАСШТАБ - для кайфа ─────────────────────────────────────────── */}
      {(()=>{
        const grandTotal = allCl.reduce((s,c)=>s+(c.price||0),0);
        const grandRecv  = trueReceived;
        return (
          <div style={{...S.surface,padding:'10px 16px',marginBottom:16,display:'flex',gap:20,alignItems:'center',flexWrap:'wrap',opacity:0.75}}>
            <span style={{fontSize:12,color:'#4a6780'}}>🌍 За всё время:</span>
            <span style={{fontSize:15,fontWeight:800,color:'#4ade80'}}>{fmtRub(grandRecv)} получено</span>
            <span style={{fontSize:12,color:'#4a6780'}}>по контрактам на</span>
            <span style={{fontSize:15,fontWeight:800,color:'#34D399'}}>{fmtRub(grandTotal)}</span>
            <span style={{fontSize:11,color:'#334155',marginLeft:'auto'}}>все клиенты · {allCl.length} чел.</span>
          </div>
        );
      })()}

      {/* ── МЕСЯЦЫ ──────────────────────────────────────────────────────── */}
      <div style={{fontSize:16,fontWeight:700,marginBottom:12}}>💼 По месяцам</div>
      <div style={{display:'flex',flexDirection:'column',gap:8,marginBottom:24}}>
        {allMonths.map(mk=>{
          const m      = calcM(mk);
          const isCur  = mk===curMK;
          const isCl   = m.frozen;
          const isOpen = expanded[mk] || isCur;
          const payCount = paysByMonth[mk]?.items?.length||0;
          return (
            <div key={mk} style={{...S.card,border:`1px solid ${isCur?'rgba(34,211,238,.3)':isCl?'rgba(74,222,128,.2)':'rgba(34,211,238,.08)'}`,background:isCur?'rgba(34,211,238,.04)':'rgba(13,21,32,.9)',overflow:'hidden'}}>
              {/* Шапка строки */}
              <div style={{padding:'14px 18px',cursor:'pointer',display:'flex',alignItems:'center',gap:14,flexWrap:'wrap'}}
                onClick={()=>toggleExp(mk)}>
                {/* Название */}
                <div style={{minWidth:160}}>
                  <div style={{fontSize:16,fontWeight:700,color:isCur?'#34D399':isCl?'#4ade80':'#e2e8f0',display:'flex',alignItems:'center',gap:8,flexWrap:'wrap'}}>
                    {monthLabel(mk)}
                    {isCur&&<span style={{fontSize:11,padding:'2px 8px',borderRadius:20,background:'rgba(34,211,238,.2)',color:'#34D399',fontWeight:600}}>сейчас</span>}
                    {isCl&&<span style={{fontSize:11,padding:'2px 8px',borderRadius:20,background:'rgba(74,222,128,.2)',color:'#4ade80',fontWeight:600}}>{m.manual?'ручной':'авто'} ✓</span>}
                  </div>
                  <div style={{fontSize:12,color:'#4a6780',marginTop:3}}>{payCount} платеж{payCount===1?'':payCount>4?'ей':'а'} · нажми чтобы {isOpen?'скрыть':'раскрыть'}</div>
                </div>

                {/* Числа */}
                <div style={{flex:1,display:'grid',gridTemplateColumns:'repeat(6,1fr)',gap:8}}>
                  {[
                    {k:'Получено',    v:fmtRub(m.received),  c:m.received>0?'#4ade80':'#4a6780'},
                    {k:`Налог`,       v:fmtRub(m.tax),       c:m.received>0?'#fde047':'#4a6780'},
                    {k:`Доля A чист.`, v:fmtRub(m.ivanNet||m.ivan), c:m.received>0?'#34D399':'#4a6780'},
                    {k:`Нейронка`,    v:fmtRub(m.aiCost||0), c:m.received>0?'#94a3b8':'#4a6780'},
                    {k:`Рефер.`,      v:fmtRub(m.referral_total||0), c:(m.referral_total||0)>0?'#fb923c':'#4a6780'},
                    {k:`Доля B`,      v:fmtRub(m.kent||m.partner), c:m.received>0?'#a855f7':'#4a6780'},
                  ].map(({k,v,c})=>(
                    <div key={k}>
                      <div style={{fontSize:11,color:'#64748b',marginBottom:2}}>{k}</div>
                      <div style={{fontSize:16,fontWeight:800,color:c}}>{v}</div>
                    </div>
                  ))}
                </div>

                {/* Кнопки */}
                <div style={{display:'flex',gap:7,flexShrink:0}} onClick={e=>e.stopPropagation()}>
                  {isCl
                    ? <Btn size="sm" onClick={()=>openM(mk)} style={{borderColor:'rgba(251,146,60,.4)',color:'#fb923c'}}>Открыть</Btn>
                    : <>
                        <Btn size="sm" onClick={()=>setManModal(mk)} style={{borderColor:'rgba(34,211,238,.4)',color:'#34D399'}}>Вручную</Btn>
                        {m.received>0&&<Btn size="sm" variant="success" onClick={()=>closeAuto(mk)}>✓ Закрыть</Btn>}
                      </>
                  }
                </div>
              </div>

              {/* Список платежей (раскрытый) */}
              {isOpen && paysByMonth[mk]?.items?.length>0 && (
                <div style={{borderTop:'1px solid rgba(34,211,238,.08)',background:'rgba(0,0,0,.15)'}}>
                  {isCl&&m.note&&<div style={{padding:'8px 18px',fontSize:12,color:'#7ba3bd',fontStyle:'italic',borderBottom:'1px solid rgba(34,211,238,.06)'}}>📌 {m.note}</div>}
                  {paysByMonth[mk].items.map((p,i)=>(
                    <div key={i} style={{display:'flex',justifyContent:'space-between',alignItems:'center',padding:'10px 18px',borderBottom:'1px solid rgba(255,255,255,.04)',fontSize:14}}>
                      <span style={{color:'#94a3b8',fontWeight:500}}>{p.client_name}</span>
                      <div style={{display:'flex',gap:20,alignItems:'center'}}>
                        <span style={{fontSize:12,color:'#4a6780'}}>{fmtDate(p.created_at)}</span>
                        <span style={{color:'#4ade80',fontWeight:700}}>+{fmtRub(p.amount)}</span>
                        <span style={{color:'#34D399',fontSize:13}}>→ мне {fmtRub(p.amount*(1-taxPct/100)*(split/100))}</span>
                      </div>
                    </div>
                  ))}
                  <div style={{display:'flex',justifyContent:'flex-end',padding:'8px 18px',fontSize:13,color:'#64748b'}}>
                    Итого месяц: <strong style={{color:'#34D399',marginLeft:8}}>{fmtRub(m.ivan)} доля A · {fmtRub(m.kent||m.partner)} доля B</strong>
                  </div>
                </div>
              )}
              {isOpen && !paysByMonth[mk]?.items?.length && (
                <div style={{padding:'14px 18px',borderTop:'1px solid rgba(34,211,238,.06)',fontSize:13,color:'#4a6780',textAlign:'center'}}>
                  В этом месяце платежей нет
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* ── ПО КЛИЕНТАМ ─────────────────────────────────────────────────── */}
      <div style={{fontSize:16,fontWeight:700,marginBottom:12}}>👥 По клиентам</div>
      <div style={{...S.card,overflow:'hidden'}}>
        <div style={{display:'grid',gridTemplateColumns:'1fr 120px 120px 120px 120px',padding:'10px 18px',borderBottom:'1px solid rgba(34,211,238,.12)',background:'rgba(0,0,0,.2)',gap:8}}>
          {[['Клиент','left'],['Бюджет','right'],['Получено','right'],['Моя чистая','right'],['Жду ещё','right']].map(([h,ta])=>(
            <div key={h} style={{fontSize:12,fontWeight:600,color:'#64748b',textAlign:ta}}>{h}</div>
          ))}
        </div>
        {clients.map(c=>{
          const received = c.advance||0;
          const pending  = Math.max(0,(c.price||0)-received);
          const myNet    = received*(1-taxPct/100)*(split/100);
          const myPend   = pending*(1-taxPct/100)*(split/100);
          return (
            <div key={c.id} style={{display:'grid',gridTemplateColumns:'1fr 120px 120px 120px 120px',padding:'12px 18px',borderBottom:'1px solid rgba(34,211,238,.05)',alignItems:'center',gap:8}}>
              <div style={{display:'flex',alignItems:'center',gap:10}}>
                <div style={{width:34,height:34,borderRadius:'50%',background:crmStatus(c.status).c+'20',border:`2px solid ${crmStatus(c.status).c}44`,display:'flex',alignItems:'center',justifyContent:'center',fontSize:13,fontWeight:900,color:crmStatus(c.status).c,flexShrink:0}}>
                  {(c.name||'?')[0].toUpperCase()}
                </div>
                <div>
                  <div style={{fontSize:14,fontWeight:700}}>{c.name}</div>
                  <div style={{marginTop:2}}><StatusBadge status={c.status} size="sm"/></div>
                </div>
              </div>
              <div style={{fontSize:14,fontWeight:700,textAlign:'right',color:'#34D399'}}>{fmtRub(c.price)}</div>
              <div style={{textAlign:'right'}}>
                <div style={{fontSize:14,fontWeight:700,color:'#4ade80'}}>{fmtRub(received)}</div>
                <ProgressBar value={received} max={c.price||1} height={4}/>
              </div>
              <div style={{fontSize:14,fontWeight:800,textAlign:'right',color:'#a855f7'}}>{fmtRub(myNet)}</div>
              <div style={{fontSize:14,fontWeight:700,textAlign:'right',color:myPend>0?'#fb923c':'#4ade80'}}>
                {myPend>0?fmtRub(myPend):'✓ Нет долга'}
              </div>
            </div>
          );
        })}
        <div style={{display:'grid',gridTemplateColumns:'1fr 120px 120px 120px 120px',padding:'14px 18px',background:'rgba(168,85,247,.06)',borderTop:'1px solid rgba(34,211,238,.15)',gap:8}}>
          <div style={{fontSize:14,fontWeight:800}}>ИТОГО (активные)</div>
          <div style={{fontSize:16,fontWeight:900,textAlign:'right',color:'#34D399'}}>{fmtRub(clients.reduce((a,c)=>a+(c.price||0),0))}</div>
          <div style={{fontSize:16,fontWeight:900,textAlign:'right',color:'#4ade80'}}>{fmtRub(clients.reduce((a,c)=>a+(c.advance||0),0))}</div>
          <div style={{fontSize:16,fontWeight:900,textAlign:'right',color:'#a855f7'}}>{fmtRub(clients.reduce((a,c)=>a+(c.advance||0),0)*(1-taxPct/100)*(split/100))}</div>
          <div style={{fontSize:16,fontWeight:900,textAlign:'right',color:'#fb923c'}}>{fmtRub(clients.reduce((a,c)=>a+Math.max(0,(c.price||0)-(c.advance||0)),0)*(1-taxPct/100)*(split/100))}</div>
        </div>
      </div>

      {manModal&&<ManualCloseModal monthKey={manModal} suggest={{...calcM(manModal),taxPct}} onClose={()=>setManModal(null)} onSave={data=>{saveClosed(data).then(()=>{setManModal(null);toast(`${monthLabel(manModal)} закрыт вручную ✓`,'info');});}}/>}
    </div>
  );
}

// ── VIEW 6: Archive ───────────────────────────────────────────────────────────

function ArchiveView({ onReload, onEdit }) {
  const [archived,  setArchived]  = useState([]);
  const [loading,   setLoading]   = useState(true);
  const [refEditId, setRefEditId] = useState(null);   // id клиента с открытой формой реферала
  const [refForm,   setRefForm]   = useState({name:'', fee:0});

  const load = () => { setLoading(true); api.get('/clients?archived=1').then(r=>{setArchived(r||[]);setLoading(false);}).catch(()=>setLoading(false)); };
  useEffect(load,[]);

  const revive    = async c => { await api.post(`/clients/${c.id}/move`,{archived:0}); onReload(); load(); toast(`${c.name} возвращён в работу`,'info'); };
  const revisions = async c => { await api.post(`/clients/${c.id}/move`,{archived:0,status:'revisions'}); await api.post(`/clients/${c.id}/payments`,{type:'revision',amount:0,note:'Правки после архива'}); onReload(); load(); toast(`${c.name} → правки`,'warn'); };

  const openRefEdit = c => { setRefEditId(c.id); setRefForm({name:c.referral_name||'', fee:c.referral_fee||0}); };
  const saveRef = async id => {
    await api.patch(`/clients/${id}`, {referral_name: refForm.name.trim(), referral_fee: parseFloat(refForm.fee)||0});
    setRefEditId(null); load();
    toast('Реферал сохранён', 'info');
  };

  const gandonyi = archived.filter(c=>c.tier==='bad');
  const rest     = archived.filter(c=>c.tier!=='bad');

  if(loading) return <div style={{padding:'80px 0',textAlign:'center',color:'#4a6780',fontSize:16}}>Загружаю архив...</div>;

  const Row = ({c}) => {
    const st  = crmStatus(c.status);
    const bal = (c.price||0)-(c.advance||0);
    const isRefOpen = refEditId === c.id;
    return (
      <div style={{borderBottom:'1px solid rgba(34,211,238,.05)'}}>
        <div style={{display:'flex',alignItems:'center',gap:14,padding:'14px 20px',transition:'background .1s'}}
          onMouseEnter={e=>e.currentTarget.style.background='rgba(34,211,238,.03)'}
          onMouseLeave={e=>e.currentTarget.style.background=''}>
          <div style={{width:42,height:42,borderRadius:'50%',background:st.c+'20',border:`2px solid ${st.c}44`,display:'flex',alignItems:'center',justifyContent:'center',fontSize:17,fontWeight:900,color:st.c,flexShrink:0,cursor:'pointer'}}
            onClick={()=>onEdit(c)}>
            {(c.name||'?')[0].toUpperCase()}
          </div>
          <div style={{flex:1,cursor:'pointer',minWidth:0}} onClick={()=>onEdit(c)}>
            <div style={{fontSize:15,fontWeight:700}}>{c.name} {c.tier==='bad'&&'💀'}</div>
            <div style={{fontSize:13,color:'#64748b',marginTop:2}}>{c.company||c.contact||'-'}</div>
            {c.referral_name&&<div style={{fontSize:12,color:c.referral_paid?'#4ade80':'#fb923c',marginTop:2}}>🤝 {c.referral_name} · {fmtRub(c.referral_fee)}{c.referral_paid?' ✓':''}</div>}
          </div>
          <StatusBadge status={c.status}/>
          <div style={{textAlign:'right',minWidth:120}}>
            <div style={{fontSize:16,fontWeight:800,color:'#34D399'}}>{fmtRub(c.price)}</div>
            <div style={{fontSize:13,color:bal>0?'#fb923c':'#4ade80',marginTop:2}}>{bal>0?`Долг: ${fmtRub(bal)}`:'Оплачено ✓'}</div>
          </div>
          <div style={{display:'flex',gap:7,flexShrink:0}}>
            <button onClick={()=>isRefOpen?setRefEditId(null):openRefEdit(c)}
              style={{background:isRefOpen?'rgba(251,146,60,.2)':c.referral_name?'rgba(251,146,60,.1)':'rgba(255,255,255,.05)',border:`1px solid ${c.referral_name?'rgba(251,146,60,.4)':'rgba(255,255,255,.1)'}`,color:c.referral_name?'#fb923c':'#64748b',borderRadius:7,padding:'6px 10px',cursor:'pointer',fontSize:12,fontWeight:700,transition:'all .12s'}}>
              🤝{c.referral_name?` ${c.referral_name.split(' ')[0]}`:''}
            </button>
            <Btn size="md" onClick={()=>onEdit(c)}>✏</Btn>
            <Btn size="md" onClick={()=>revive(c)} variant="primary">↑ В работу</Btn>
            <Btn size="md" variant="danger" onClick={()=>revisions(c)}>Правки</Btn>
          </div>
        </div>
        {isRefOpen&&(
          <div style={{padding:'10px 20px 14px',background:'rgba(251,146,60,.05)',borderTop:'1px solid rgba(251,146,60,.12)',display:'flex',gap:10,alignItems:'flex-end',flexWrap:'wrap'}}>
            <div>
              <div style={{fontSize:11,color:'#94a3b8',marginBottom:4}}>Кто привёл клиента</div>
              <input value={refForm.name} onChange={e=>setRefForm(f=>({...f,name:e.target.value}))}
                placeholder="Имя или @ник" autoFocus
                style={{fontSize:13,padding:'6px 10px',width:180}}/>
            </div>
            <div>
              <div style={{fontSize:11,color:'#94a3b8',marginBottom:4}}>Вознаграждение (₽)</div>
              <input type="number" value={refForm.fee} onChange={e=>setRefForm(f=>({...f,fee:e.target.value}))}
                style={{fontSize:13,padding:'6px 10px',width:110}}/>
            </div>
            <Btn variant="success" size="md" onClick={()=>saveRef(c.id)}>✓ Сохранить</Btn>
            <Btn size="md" onClick={()=>setRefEditId(null)}>Отмена</Btn>
          </div>
        )}
      </div>
    );
  };

  return (
    <div style={{flex:1,overflowY:'auto',padding:20}}>
      {/* Сводка */}
      <div style={{display:'grid',gridTemplateColumns:'repeat(4,1fr)',gap:12,marginBottom:20}}>
        {[
          {l:'В архиве',     v:`${archived.length} клиентов`,    c:'#64748b'},
          {l:'Бюджет архива',v:fmtRub(archived.reduce((a,c)=>a+(c.price||0),0)), c:'#34D399'},
          {l:'Получено',     v:fmtRub(archived.reduce((a,c)=>a+(c.advance||0),0)), c:'#4ade80'},
          {l:'💀 Гандоны',   v:`${gandonyi.length} клиентов`,    c:'#f43f5e'},
        ].map(({l,v,c})=>(
          <div key={l} style={{...S.card,padding:'16px 18px'}}>
            <div style={{fontSize:13,color:'#64748b',marginBottom:6}}>{l}</div>
            <div style={{fontSize:20,fontWeight:900,color:c}}>{v}</div>
          </div>
        ))}
      </div>

      {/* Гандоны */}
      {gandonyi.length>0&&(
        <div style={{marginBottom:20}}>
          <div style={{...S.card,border:'1px solid rgba(244,63,94,.3)',background:'rgba(244,63,94,.04)',overflow:'hidden'}}>
            <div style={{padding:'14px 20px',borderBottom:'1px solid rgba(244,63,94,.2)',display:'flex',alignItems:'center',gap:12}}>
              <span style={{fontSize:24}}>💀</span>
              <div style={{fontSize:18,fontWeight:900,color:'#f43f5e',letterSpacing:2}}>ГАНДОНЫ</div>
              <span style={{fontSize:13,color:'rgba(244,63,94,.7)',marginLeft:'auto'}}>кинули · не заплатили · проблемные клиенты</span>
            </div>
            {gandonyi.map(c=><Row key={c.id} c={c}/>)}
          </div>
        </div>
      )}

      {/* Остальные */}
      {rest.length>0&&(
        <div style={{...S.card,overflow:'hidden'}}>
          <div style={{padding:'14px 20px',borderBottom:'1px solid rgba(34,211,238,.08)'}}>
            <div style={{fontSize:16,fontWeight:700,color:'#64748b'}}>🗄️ Завершённые клиенты</div>
          </div>
          {rest.map(c=><Row key={c.id} c={c}/>)}
        </div>
      )}

      {archived.length===0&&<div style={{padding:'80px 0',textAlign:'center',color:'#4a6780',fontSize:16}}>Архив пуст</div>}
    </div>
  );
}

// ── VIEW 7: Referrals ─────────────────────────────────────────────────────────

function ReferralsView({ onEdit }) {
  const [all, setAll] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = () => {
    setLoading(true);
    Promise.all([api.get('/clients?archived=0'), api.get('/clients?archived=1')]).then(([act, arc]) => {
      const combined = [...(act||[]), ...(arc||[])].filter(c => c.referral_name && c.referral_name.trim() && c.referral_fee > 0);
      setAll(combined);
      setLoading(false);
    }).catch(() => setLoading(false));
  };

  useEffect(load, []);

  const togglePaid = async c => {
    try {
      await api.patch(`/clients/${c.id}`, { referral_paid: c.referral_paid ? 0 : 1 });
      load();
    } catch(e) { toast('Ошибка: ' + (e.message||String(e)), 'danger'); }
  };

  if (loading) return <div style={{padding:'80px 0',textAlign:'center',color:'#4a6780',fontSize:16}}>Загружаю рефералки...</div>;

  if (all.length === 0) return (
    <div style={{padding:'80px 0',textAlign:'center',color:'#4a6780'}}>
      <div style={{fontSize:48,marginBottom:16}}>🤝</div>
      <div style={{fontSize:20,fontWeight:700,marginBottom:8,color:'#94a3b8'}}>Рефералок нет</div>
      <div style={{fontSize:14}}>Добавь реферала в карточке клиента (поле «Реферал» и «Вознаграждение»)</div>
    </div>
  );

  // Группируем по referral_name
  const groups = {};
  all.forEach(c => {
    const key = c.referral_name.trim();
    if (!groups[key]) groups[key] = { name: key, clients: [], total: 0, paid: 0 };
    groups[key].clients.push(c);
    groups[key].total += c.referral_fee || 0;
    if (c.referral_paid) groups[key].paid += c.referral_fee || 0;
  });
  const sorted = Object.values(groups).sort((a,b) => b.total - a.total);

  const totalFee  = all.reduce((s,c) => s + (c.referral_fee||0), 0);
  const paidFee   = all.filter(c => c.referral_paid).reduce((s,c) => s + (c.referral_fee||0), 0);
  const unpaidFee = totalFee - paidFee;

  return (
    <div style={{flex:1,overflowY:'auto',padding:20}}>
      {/* Статистика */}
      <div style={{...S.card,padding:'14px 20px',marginBottom:20,display:'flex',gap:14,flexWrap:'wrap'}}>
        {[
          {l:'Рефералов',           v:Object.keys(groups).length,       c:'#34D399'},
          {l:'Клиентов по реф.',    v:all.length,                       c:'#94a3b8'},
          {l:'Всего к выплате',     v:fmtRub(totalFee),                 c:'#fb923c'},
          {l:'Уже выплачено',       v:fmtRub(paidFee),                  c:'#4ade80'},
          {l:'Ещё не выплачено',    v:fmtRub(unpaidFee),                c:unpaidFee>0?'#fde047':'#4ade80'},
        ].map(({l,v,c})=>(
          <div key={l} style={{padding:'8px 16px',background:'rgba(0,0,0,.25)',borderRadius:8,minWidth:120}}>
            <div style={{fontSize:11,color:'#64748b',marginBottom:3}}>{l}</div>
            <div style={{fontSize:18,fontWeight:800,color:c}}>{v}</div>
          </div>
        ))}
      </div>

      {/* Группы рефералов */}
      <div style={{display:'flex',flexDirection:'column',gap:14}}>
        {sorted.map(g => {
          const allPaid = g.paid >= g.total;
          return (
            <div key={g.name} style={{...S.card,overflow:'hidden',border:`1px solid ${allPaid?'rgba(74,222,128,.2)':'rgba(251,146,60,.2)'}`}}>
              {/* Шапка реферала */}
              <div style={{padding:'16px 20px',borderBottom:'1px solid rgba(34,211,238,.08)',display:'flex',alignItems:'center',gap:14,flexWrap:'wrap',background:allPaid?'rgba(74,222,128,.04)':'rgba(251,146,60,.03)'}}>
                <div style={{width:46,height:46,borderRadius:'50%',background:'rgba(251,146,60,.15)',border:'2px solid rgba(251,146,60,.45)',display:'flex',alignItems:'center',justifyContent:'center',fontSize:20,fontWeight:900,color:'#fb923c',flexShrink:0}}>
                  {(g.name[0]||'?').toUpperCase()}
                </div>
                <div style={{flex:1}}>
                  <div style={{fontSize:17,fontWeight:800,color:'#fb923c'}}>{g.name}</div>
                  <div style={{fontSize:12,color:'#64748b',marginTop:2}}>
                    привёл {g.clients.length} клиент{g.clients.length===1?'а':g.clients.length<5?'а':'ов'}
                  </div>
                </div>
                <div style={{textAlign:'right'}}>
                  <div style={{fontSize:11,color:'#64748b',marginBottom:2}}>Сумма вознаграждения</div>
                  <div style={{fontSize:24,fontWeight:900,color:allPaid?'#4ade80':'#fb923c'}}>{fmtRub(g.total)}</div>
                  {g.paid>0&&!allPaid&&<div style={{fontSize:12,color:'#4ade80',marginTop:2}}>выплачено {fmtRub(g.paid)}</div>}
                  {allPaid&&<div style={{fontSize:13,color:'#4ade80',fontWeight:700,marginTop:2}}>✓ Полностью выплачено</div>}
                </div>
              </div>

              {/* Клиенты этого реферала */}
              {g.clients.map(c => (
                <div key={c.id} style={{display:'flex',alignItems:'center',gap:12,padding:'12px 20px',borderBottom:'1px solid rgba(34,211,238,.04)',transition:'background .1s'}}
                  onMouseEnter={e=>e.currentTarget.style.background='rgba(34,211,238,.03)'}
                  onMouseLeave={e=>e.currentTarget.style.background=''}>
                  <div style={{flex:1,cursor:'pointer',minWidth:0}} onClick={()=>onEdit(c)}>
                    <div style={{fontSize:14,fontWeight:700}}>
                      {c.name}
                      {c.archived?<span style={{fontSize:11,color:'#64748b',fontWeight:400,marginLeft:6}}>(архив)</span>:null}
                    </div>
                    <div style={{fontSize:12,color:'#64748b',marginTop:1}}>{c.company||c.contact||'-'}</div>
                  </div>
                  <StatusBadge status={c.status}/>
                  <div style={{textAlign:'right',minWidth:90}}>
                    <div style={{fontSize:11,color:'#64748b'}}>Вознаграждение</div>
                    <div style={{fontSize:16,fontWeight:800,color:c.referral_paid?'#4ade80':'#fb923c'}}>{fmtRub(c.referral_fee)}</div>
                  </div>
                  <button onClick={()=>togglePaid(c)}
                    style={{flexShrink:0,background:c.referral_paid?'rgba(74,222,128,.12)':'rgba(251,146,60,.1)',border:`1px solid ${c.referral_paid?'rgba(74,222,128,.5)':'rgba(251,146,60,.45)'}`,color:c.referral_paid?'#4ade80':'#fb923c',borderRadius:8,padding:'7px 14px',cursor:'pointer',fontSize:12,fontWeight:700,whiteSpace:'nowrap',transition:'all .15s'}}>
                    {c.referral_paid ? '✓ Выплачено' : 'Выплатить'}
                  </button>
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ── Main ─────────────────────────────────────────────────────────────────────

function ClientsView() {
  const [clients,         setClients]        = useState([]);
  const [arcClients,      setArcClients]     = useState([]);
  const [salaryWithdrawn, setSalaryWithdrawn]= useState(0);
  const [loading,         setLoading]        = useState(true);
  const [view,            setViewRaw]        = useState(()=>lsGet('clients_view','kanban'));
  const [formOpen,        setFormOpen]       = useState(false);
  const [editing,         setEditing]        = useState(null);
  const [smartOpen,       setSmartOpen]      = useState(false);

  const setView = v => { setViewRaw(v); lsSet('clients_view',v); };

  const load = () => {
    setLoading(true);
    Promise.all([
      api.get('/clients'),
      api.get('/clients?archived=1'),
      api.get('/clients/salary/months'),
    ]).then(([act,arc,sal])=>{
      setClients(act||[]);
      setArcClients(arc||[]);
      setSalaryWithdrawn((sal||[]).reduce((s,r)=>s+(r.total_withdrawn||0),0));
      setLoading(false);
    }).catch(()=>setLoading(false));
  };
  useEffect(load,[]);

  if(loading) return <div style={{padding:'80px 0',textAlign:'center',color:'#4a6780',fontSize:16}}>Загружаю клиентов...</div>;

  const allClients = [...clients, ...arcClients];
  const vp = {clients, onEdit:c=>{setEditing(c);setFormOpen(true);}, onReload:load};

  return (
    <div style={{display:'flex',flexDirection:'column',height:'100%',minHeight:0}}>
      <CrmHeader view={view} setView={setView} clients={clients} arcClients={arcClients} salaryWithdrawn={salaryWithdrawn} onAdd={()=>{setEditing(null);setFormOpen(true);}} onSmartLoad={()=>setSmartOpen(true)}/>

      {view==='kanban'  && <KanbanView  {...vp}/>}
      {view==='table'   && <TableView   {...vp}/>}
      {view==='cards'   && <CardsView   {...vp}/>}
      {view==='split'   && <SplitView   {...vp}/>}
      {view==='salary'  && <SalaryView  clients={clients} allClients={allClients}/>}
      {view==='archive'   && <ArchiveView   onReload={load} onEdit={c=>{setEditing(c);setFormOpen(true);}}/>}
      {view==='referrals' && <ReferralsView onEdit={c=>{setEditing(c);setFormOpen(true);}}/>}

      {formOpen  && <ClientModal client={editing} statuses={CRM_STATUSES} tiers={CRM_TIERS} onClose={()=>setFormOpen(false)} onSaved={()=>{setFormOpen(false);load();}}/>}
      {smartOpen && <SmartLoadModal onClose={()=>setSmartOpen(false)} onReload={load}/>}
    </div>
  );
}

// ── ClientModal ───────────────────────────────────────────────────────────────

function ClientModal({ client, statuses, tiers, onClose, onSaved }) {
  const [form, setForm] = useState({
    name:          client?.name||'',      contact:       client?.contact||'',
    company:       client?.company||'',   status:        client?.status||'interested',
    tier:          client?.tier||'normal', price:        client?.price||0,
    advance:       client?.advance||0,    notes:         client?.notes||'',
    deadline_at:   client?.deadline_at ? new Date(client.deadline_at*1000).toISOString().slice(0,10) : '',
    referral_name: client?.referral_name||'',
    referral_fee:  client?.referral_fee||0,
  });
  const [busy,setBusy]=useState(false);
  const set=(k,v)=>setForm(f=>({...f,[k]:v}));

  const save=async()=>{
    if(!form.name.trim()){toast('Введи имя клиента','warn');return;}
    const price=parseFloat(form.price)||0, advance=parseFloat(form.advance)||0;
    if(price>0 && advance>price && !confirm(`Получено (${fmtRub(advance)}) больше бюджета (${fmtRub(price)}). Всё верно?`)) return;
    setBusy(true);
    const p={...form,price,advance,referral_fee:parseFloat(form.referral_fee)||0,deadline_at:form.deadline_at?new Date(form.deadline_at).getTime()/1000:null};
    try {
      if(client?.id){await api.patch('/clients/'+client.id,p);toast('Клиент обновлён','info');}
      else{await api.post('/clients',p);toast('Клиент добавлен','info');}
      onSaved();
    } catch(e){toast('Ошибка: '+(e.message||String(e)),'danger');}
    finally{setBusy(false);}
  };

  const del=async()=>{ if(!client?.id||!confirm('Удалить клиента?')) return; try{await api.delete('/clients/'+client.id);toast('Удалён','warn');onSaved();}catch(e){toast(e.message,'danger');} };
  const toRevisions=async()=>{ await api.post('/clients/'+client.id+'/move',{status:'revisions'}); await api.post('/clients/'+client.id+'/payments',{type:'revision',amount:0,note:'Правка'}); toast('→ Правки','warn'); onSaved(); };
  const toArchive=async()=>{ await api.post('/clients/'+client.id+'/move',{archived:1}); toast('В архив','info'); onSaved(); };

  const isPaidOrReady = client&&(client.status==='paid'||client.status==='ready');

  return (
    <div className="modal-bg" onClick={e=>{if(e.target===e.currentTarget)onClose();}}>
      <div className="modal clip-cyber" style={{minWidth:560}}>
        <div style={{fontSize:20,fontWeight:800,color:'#34D399',marginBottom:5,letterSpacing:2}}>{client?'Редактировать клиента':'Новый клиент'}</div>

        <label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6,marginTop:12}}>Имя *</label>
        <input value={form.name} onChange={e=>set('name',e.target.value)} placeholder="Максим А." autoFocus style={{fontSize:16,marginBottom:14}}/>

        <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:14,marginBottom:0}}>
          <div><label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Контакт</label><input value={form.contact} onChange={e=>set('contact',e.target.value)} placeholder="@telegram" style={{fontSize:14,marginBottom:14}}/></div>
          <div><label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Компания</label><input value={form.company} onChange={e=>set('company',e.target.value)} placeholder="ООО..." style={{fontSize:14,marginBottom:14}}/></div>
        </div>
        <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:14,marginBottom:0}}>
          <div>
            <label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Статус</label>
            <select value={form.status} onChange={e=>set('status',e.target.value)} style={{width:'100%',fontSize:14,marginBottom:14}}>
              {statuses.map(s=><option key={s.v} value={s.v}>{s.l}</option>)}
            </select>
          </div>
          <div>
            <label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Тип клиента</label>
            <select value={form.tier} onChange={e=>set('tier',e.target.value)} style={{width:'100%',fontSize:14,marginBottom:14}}>
              {tiers.map(t=><option key={t.v} value={t.v}>{t.l}</option>)}
            </select>
          </div>
        </div>
        <div style={{display:'grid',gridTemplateColumns:'1fr 1fr 1fr',gap:14,marginBottom:0}}>
          <div><label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Бюджет (₽)</label><input type="number" value={form.price} onChange={e=>set('price',e.target.value)} style={{fontSize:15,marginBottom:14}}/></div>
          <div><label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Получено (₽)</label><input type="number" value={form.advance} onChange={e=>set('advance',e.target.value)} style={{fontSize:15,marginBottom:14}}/></div>
          <div><label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Дедлайн</label><input type="date" value={form.deadline_at} onChange={e=>set('deadline_at',e.target.value)} style={{fontSize:14,marginBottom:14}}/></div>
        </div>
        <label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Заметки</label>
        <textarea value={form.notes} onChange={e=>set('notes',e.target.value)} rows={3} placeholder="Любая информация по клиенту..." style={{width:'100%',fontSize:14,marginBottom:14,resize:'vertical'}}/>

        <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:14,marginBottom:20}}>
          <div>
            <label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Реферал (кто привёл)</label>
            <input value={form.referral_name} onChange={e=>set('referral_name',e.target.value)} placeholder="Имя или @ник" style={{fontSize:14}}/>
          </div>
          <div>
            <label style={{fontSize:13,color:'#94a3b8',display:'block',marginBottom:6}}>Вознаграждение рефералу (₽)</label>
            <input type="number" value={form.referral_fee} onChange={e=>set('referral_fee',e.target.value)} placeholder="0" style={{fontSize:14}}/>
          </div>
        </div>

        <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',flexWrap:'wrap',gap:10}}>
          <div style={{display:'flex',gap:8,flexWrap:'wrap'}}>
            {client&&<Btn size="md" variant="danger" onClick={del}>🗑 Удалить</Btn>}
            {isPaidOrReady&&<Btn size="md" variant="danger" onClick={toRevisions}>✏ На правки</Btn>}
            {client&&<Btn size="md" onClick={toArchive} style={{borderColor:'rgba(100,116,139,.3)',color:'#94a3b8'}}>🗄 В архив</Btn>}
          </div>
          <div style={{display:'flex',gap:10}}>
            <Btn size="md" onClick={onClose}>Отмена</Btn>
            <Btn size="lg" variant="primary" onClick={save} disabled={busy}>{busy?<span className="spinner"/>:'Сохранить'}</Btn>
          </div>
        </div>
      </div>
    </div>
  );
}
