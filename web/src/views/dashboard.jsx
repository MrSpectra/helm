// ── views/dashboard.jsx ─────────────────────────────────────────
// Авто-сгенерировано из index.html рефакторингом.
// Работает в global script scope (НЕ ESM), доступны useState/useEffect/api/icons.

// Перевод reset-строк с claude.ai на русский. 2026-05-22.
//   "in 4 hr 36 min" → "через 4 ч 36 мин"
//   "Sun 10:00 AM" → "Воскресенье 10:00"
const _DAY_FULL_RU = { Sun:'Воскресенье', Mon:'Понедельник', Tue:'Вторник', Wed:'Среда', Thu:'Четверг', Fri:'Пятница', Sat:'Суббота' };
const _DAY_IDX = { Sun:0, Mon:1, Tue:2, Wed:3, Thu:4, Fri:5, Sat:6 };

function _parseDayTime(s) {
  if (!s || typeof s !== 'string') return null;
  const m = s.trim().match(/^(Sun|Mon|Tue|Wed|Thu|Fri|Sat)\s+(\d{1,2}):(\d{2})\s*(AM|PM)?/i);
  if (!m) return null;
  const dayKey = m[1][0].toUpperCase() + m[1].slice(1,3).toLowerCase();
  let hh = parseInt(m[2], 10);
  const mm = parseInt(m[3], 10);
  const ampm = (m[4]||'').toUpperCase();
  if (ampm === 'PM' && hh < 12) hh += 12;
  if (ampm === 'AM' && hh === 12) hh = 0;
  return { dayKey, hh, mm };
}

function formatResetRu(raw) {
  if (!raw || typeof raw !== 'string') return raw || '';
  let s = raw.trim();
  const inMatch = s.match(/^in\s+(?:(\d+)\s*(?:hours?|hrs?|h)\b)?\s*(?:(\d+)\s*(?:minutes?|mins?|m)\b)?\s*$/i);
  if (inMatch && (inMatch[1] || inMatch[2])) {
    const h = parseInt(inMatch[1]||'0', 10);
    const m = parseInt(inMatch[2]||'0', 10);
    const parts = [];
    if (h) parts.push(h + ' ч');
    if (m) parts.push(m + ' мин');
    return 'через ' + (parts.join(' ') || '0 мин');
  }
  const dt = _parseDayTime(s);
  if (dt) {
    return (_DAY_FULL_RU[dt.dayKey] || dt.dayKey) + ' ' + String(dt.hh).padStart(2,'0') + ':' + String(dt.mm).padStart(2,'0');
  }
  return s;
}

// "Sun 10:00 AM" → "через 2 дн 14 ч" (вычисляется от now)
function computeDeltaUntil(raw) {
  const dt = _parseDayTime(raw);
  if (!dt) return '';
  const now = new Date();
  const target = new Date(now);
  let daysAhead = (_DAY_IDX[dt.dayKey] - now.getDay() + 7) % 7;
  if (daysAhead === 0) {
    if (now.getHours() > dt.hh || (now.getHours() === dt.hh && now.getMinutes() >= dt.mm)) {
      daysAhead = 7;
    }
  }
  target.setDate(now.getDate() + daysAhead);
  target.setHours(dt.hh, dt.mm, 0, 0);
  const totalMin = Math.max(0, Math.floor((target - now) / 60000));
  const d = Math.floor(totalMin / 1440);
  const h = Math.floor((totalMin % 1440) / 60);
  const m = totalMin % 60;
  const parts = [];
  if (d) parts.push(d + ' дн');
  if (h) parts.push(h + ' ч');
  if (!d && m) parts.push(m + ' мин');
  return parts.length ? 'через ' + parts.join(' ') : 'скоро';
}

function useAnimatedNumber(target, duration = 600) {
  const [display, setDisplay] = useState(0);
  const ref = React.useRef(0);
  useEffect(() => {
    const from = ref.current;
    const diff = target - from;
    if (diff === 0) return;
    const start = performance.now();
    const tick = (now) => {
      const t = Math.min((now - start) / duration, 1);
      const ease = 1 - Math.pow(1 - t, 3);
      const val = Math.round(from + diff * ease);
      setDisplay(val);
      if (t < 1) requestAnimationFrame(tick);
      else ref.current = target;
    };
    requestAnimationFrame(tick);
  }, [target, duration]);
  return display;
}

function Dashboard({ projects, stats, events, onOpenProject, rateLimit }) {
  const [queuedTasks, setQueuedTasks] = useState([]);
  const [deadlines, setDeadlines] = useState([]);
  const [clock, setClock] = useState('--:--:--');
  const [cuData, setCuData] = useState(null);
  const [bannerDismissed, setBannerDismissed] = useState(false);

  const [bootLog] = useState(null);
  const [featureUsage, setFeatureUsage] = useState([]);

  // Clock ticker
  useEffect(() => {
    const tick = () => {
      const n = new Date();
      const pad = x => String(x).padStart(2,'0');
      setClock(pad(n.getHours())+':'+pad(n.getMinutes())+':'+pad(n.getSeconds()));
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, []);

  // Fetch queued tasks with polling every 10s
  useEffect(() => {
    const load = () => api.get('/tasks?status=queued&limit=5').then(r => setQueuedTasks(r||[])).catch(()=>{});
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  // Fetch deadlines (graceful 404)
  useEffect(() => {
    api.get('/deadlines?limit=6').then(r => setDeadlines(r||[])).catch(()=>{});
  }, []);

  // Fetch per-feature token usage every 30s
  useEffect(() => {
    const load = () => api.get('/token-usage/by-feature').then(r => setFeatureUsage(r||[])).catch(()=>{});
    load();
    const id = setInterval(load, 30000);
    return () => clearInterval(id);
  }, []);

  // Fetch claude.ai subscription usage every 60s (+ manual refresh via event)
  useEffect(() => {
    const load = () => api.get('/claude-usage').then(r => setCuData(r?.ok ? r : null)).catch(()=>{});
    load();
    const id = setInterval(load, 60000);
    window.addEventListener('helm:refresh-usage', load);
    return () => { clearInterval(id); window.removeEventListener('helm:refresh-usage', load); };
  }, []);

  // Active: projects with active_task and not deleted/archived
  const activeProjs = (projects||[]).filter(p => p.active_task && !p.deleted_at);

  // Recent commits from events
  const recentCommits = (events||[]).filter(e => (e.type||e.kind)==='commit').slice(0, 5);

  // Worker / queue / commit summary derived from the projects list + recent commits.
  const factoryActiveWorkers = (projects || []).filter(p => p.active_task);
  const factoryQueue = (projects || []).flatMap(p => {
    const s = p.stats || {};
    return new Array((s.queued || 0) + (s.backlog || 0)).fill(0);
  });
  const [factoryCommits, setFactoryCommits] = useState([]);
  useEffect(() => {
    const load = () => api.get('/commits?limit=5').then(d => setFactoryCommits(Array.isArray(d) ? d : (d.commits || []))).catch(() => {});
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, []);

  const rlHard = rateLimit?.limited || false;

  const activeCount = useAnimatedNumber(factoryActiveWorkers.length);
  const queueCount = useAnimatedNumber(factoryQueue.length);
  const commitCount = useAnimatedNumber(factoryCommits.length);
  const deadlineCount = useAnimatedNumber(deadlines.length);

  return (
    <div className="p-6">
      {/* ── Header ── */}
      <div className="dash-enter" style={{'--d':'0ms',display:'flex',alignItems:'flex-end',justifyContent:'space-between',marginBottom:'14px'}}>
        <div>
          <h1 className="display text-4xl font-black tracking-widest glitch glitch-heavy neon-teal" data-text="HELM-HUD//ONLINE">HELM-HUD//ONLINE</h1>
          <p className="mono text-xs mt-1" style={{color:'#4a6780',letterSpacing:'1.5px'}}>
            {'> '}auto.claude.operator::v4.2.0 <span className="animate-blink">▊</span>
          </p>
        </div>
        <div style={{textAlign:'right'}}>
          <div className="mono font-black" style={{fontSize:22,letterSpacing:3,color:'#34D399',textShadow:'0 0 12px rgba(34,211,238,.4)'}}>{clock}</div>
          <div className="mono" style={{fontSize:9,color:'#3a5a7a',letterSpacing:2,marginTop:2}}>{new Date().toISOString().slice(0,10)}</div>
        </div>
      </div>

      {/* ── Stat Cards Row ── */}
      <div className="dash-enter" style={{'--d':'60ms',display:'grid',gridTemplateColumns:'repeat(4, 1fr)',gap:10,marginBottom:14}}>
        <div className="stat-card panel-cyber" style={{'--accent':'#34D399','--accent-glow':'rgba(34,211,238,.12)'}}>
          <div className="stat-value">{activeCount}</div>
          <div className="stat-label">активных</div>
        </div>
        <div className="stat-card panel-cyber" style={{'--accent':'#a855f7','--accent-glow':'rgba(168,85,247,.12)'}}>
          <div className="stat-value" style={{color:'#a855f7',textShadow:'0 0 12px rgba(168,85,247,.5)'}}>{queueCount}</div>
          <div className="stat-label">в очереди</div>
        </div>
        <div className="stat-card panel-cyber" style={{'--accent':'#4ade80','--accent-glow':'rgba(74,222,128,.12)'}}>
          <div className="stat-value" style={{color:'#4ade80',textShadow:'0 0 12px rgba(74,222,128,.5)'}}>{commitCount}</div>
          <div className="stat-label">коммитов</div>
        </div>
        <div className="stat-card panel-cyber" style={{'--accent':deadlineCount>0?'#f43f5e':'#4a6780','--accent-glow':deadlineCount>0?'rgba(244,63,94,.12)':'rgba(74,103,128,.08)'}}>
          <div className="stat-value" style={{color:deadlineCount>0?'#f43f5e':'#4a6780',textShadow:deadlineCount>0?'0 0 12px rgba(244,63,94,.5)':'none'}}>{deadlineCount}</div>
          <div className="stat-label">дедлайнов</div>
        </div>
      </div>

      {/* ── Usage Banner ── */}
      {!bannerDismissed && <div className="panel panel-cyber dash-enter" style={{'--d':'120ms',padding:'20px 26px',marginBottom:14,borderColor:rlHard?'rgba(244,63,94,.4)':'rgba(34,211,238,.14)',position:'relative',cursor:'pointer'}} onClick={()=>window.open('https://claude.ai/settings/usage','_blank')}>

        {/* Row 1: claude.ai subscription (сессия / неделя) - крупнее x1.5 2026-05-22 */}
        <div style={{display:'flex',alignItems:'center',gap:20,marginBottom:cuData?14:0}}>
          <div className="mono" style={{fontSize:13,letterSpacing:2,color:'#3a5a7a',width:120,flexShrink:0}}>
            {rlHard ? '⚠ ЛИМИТ ↗' : '● USAGE ↗'}
          </div>
          {cuData ? (<>
            {/* Session bar - сессия */}
            <div style={{display:'flex',alignItems:'center',gap:10,flex:1}}>
              <span className="mono" style={{fontSize:16,color:'#4a6780',flexShrink:0}}>сессия</span>
              <div className="bar-enhanced" style={{flex:1,height:7,background:'rgba(34,211,238,.07)',borderRadius:3,overflow:'hidden'}}>
                <div style={{width:Math.min(cuData.session||0,100)+'%',height:'100%',background:cuData.session>=90?'#f43f5e':cuData.session>=70?'#fb923c':'#34D399',borderRadius:3,transition:'width .8s cubic-bezier(.22,1,.36,1)'}}/>
              </div>
              <span className={'mono font-black' + (cuData.session>=90?' neon-pulse-danger':cuData.session>=70?' neon-pulse':'')} style={{fontSize:22,color:cuData.session>=90?'#f43f5e':cuData.session>=70?'#fb923c':'#34D399',flexShrink:0,minWidth:60,textAlign:'right'}}>{cuData.session??'-'}%</span>
            </div>
            {/* Weekly bar - неделя (all models) */}
            <div style={{display:'flex',alignItems:'center',gap:10,flex:1}}>
              <span className="mono" style={{fontSize:16,color:'#4a6780',flexShrink:0}}>неделя</span>
              <div className="bar-enhanced" style={{flex:1,height:7,background:'rgba(34,211,238,.07)',borderRadius:3,overflow:'hidden'}}>
                <div style={{width:Math.min(cuData.allModels||0,100)+'%',height:'100%',background:cuData.allModels>=90?'#f43f5e':cuData.allModels>=70?'#fb923c':'#4ade80',borderRadius:3,transition:'width .8s cubic-bezier(.22,1,.36,1)'}}/>
              </div>
              <span className={'mono font-black' + (cuData.allModels>=90?' neon-pulse-danger':cuData.allModels>=70?' neon-pulse':'')} style={{fontSize:22,color:cuData.allModels>=90?'#f43f5e':cuData.allModels>=70?'#fb923c':'#4ade80',flexShrink:0,minWidth:60,textAlign:'right'}}>{cuData.allModels??'-'}%</span>
            </div>
          </>) : (
            <div className="mono" style={{flex:1,fontSize:9,color:'#3a5a7a'}}>
              нет данных - расширение подтянет при открытии claude.ai
            </div>
          )}
          {rlHard && <span className="mono" style={{color:'#f43f5e',fontSize:9,flexShrink:0}}>⚠ HARD LIMIT</span>}
          {/* Кнопка ✕ скрыть баннер */}
          <button
            onClick={e=>{e.stopPropagation();setBannerDismissed(true);}}
            style={{marginLeft:'auto',background:'none',border:'1px solid rgba(74,103,128,.4)',color:'#4a6780',fontSize:10,padding:'1px 7px',borderRadius:3,cursor:'pointer',flexShrink:0,lineHeight:'16px'}}
            title="Скрыть баннер">✕</button>
        </div>

        {/* Row 2: крупные неоновые таймеры reset + sonnet bar (2026-05-22, +x1.5) */}
        {cuData && <div style={{display:'flex',alignItems:'center',gap:18,marginTop:11,paddingTop:11,borderTop:'1px solid rgba(34,211,238,.06)'}}>
          <div className="mono" style={{fontSize:13,letterSpacing:2,color:'#3a5a7a',width:120,flexShrink:0}}>↻ RESET</div>
          {cuData.sessionReset && (
            <div style={{display:'flex',alignItems:'baseline',gap:9}}>
              <span className="mono" style={{fontSize:14,color:'#4a6780'}}>сессия</span>
              <span className="mono font-black" style={{fontSize:21,color:'#34D399',textShadow:'0 0 10px rgba(34,211,238,.75), 0 0 20px rgba(34,211,238,.4)',letterSpacing:'0.5px'}}>{formatResetRu(cuData.sessionReset)}</span>
            </div>
          )}
          {cuData.weeklyReset && (
            <div style={{display:'flex',alignItems:'baseline',gap:9}}>
              <span className="mono" style={{fontSize:14,color:'#4a6780'}}>неделя</span>
              <span className="mono font-black" style={{fontSize:21,color:'#34D399',textShadow:'0 0 10px rgba(34,211,238,.75), 0 0 20px rgba(34,211,238,.4)',letterSpacing:'0.5px'}}>{formatResetRu(cuData.weeklyReset)}</span>
              <span className="mono" style={{fontSize:14,color:'#4a6780',opacity:.85}}>({computeDeltaUntil(cuData.weeklyReset)})</span>
            </div>
          )}
          {/* Sonnet bar - растянутый, тот же тонкий */}
          <div style={{display:'flex',alignItems:'center',gap:10,flex:1}}>
            <span className="mono" style={{fontSize:14,color:'#4a6780',flexShrink:0}}>sonnet</span>
            <div className="bar-enhanced" style={{flex:1,height:7,background:'rgba(168,85,247,.06)',borderRadius:3,overflow:'hidden'}}>
              <div style={{width:Math.min(cuData.sonnet||0,100)+'%',height:'100%',background:cuData.sonnet>=90?'#f43f5e':cuData.sonnet>=70?'#fb923c':'#a855f7',borderRadius:3,transition:'width .8s cubic-bezier(.22,1,.36,1)'}}/>
            </div>
            <span className="mono font-black" style={{fontSize:18,color:cuData.sonnet>=90?'#f43f5e':cuData.sonnet>=70?'#fb923c':'#a855f7',flexShrink:0,minWidth:48,textAlign:'right'}}>{cuData.sonnet??'-'}%</span>
          </div>
        </div>}

      </div>}

      {/* ── Main Grid: 3:2 ── */}
      <div className="dash-enter" style={{'--d':'180ms',display:'grid',gridTemplateColumns:'3fr 2fr',gap:12,marginBottom:12}}>

        {/* Left column */}
        <div style={{display:'flex',flexDirection:'column',gap:12}}>

          {/* Active project tasks */}
          <div className="panel panel-cyber breathe scanline">
            <div className="panel-head">
              <div className="display text-xs tracking-widest neon-teal">◉ АКТИВНЫЕ ЗАДАЧИ</div>
              <span className="chip" style={factoryActiveWorkers.length?{borderColor:'rgba(253,224,71,.3)',color:'#fde047'}:{}}>{factoryActiveWorkers.length} в работе</span>
            </div>
            {factoryActiveWorkers.length === 0 && (
              <div className="py-6 text-center mono text-xs" style={{color:'#3a5a7a'}}>{'>'} нет активных задач</div>
            )}
            {factoryActiveWorkers.map(p => (
              <div key={p.id} className="row-hover" style={{display:'flex',alignItems:'center',gap:10,padding:'8px 14px',borderBottom:'1px solid rgba(34,211,238,.04)',cursor:'pointer'}}
                   onClick={() => onOpenProject && onOpenProject(p.id)}>
                <span className="dot live radar" style={{flexShrink:0,background:'#34D399',boxShadow:'0 0 8px #34D399'}}/>
                <span className="mono" style={{fontSize:9,letterSpacing:1,color:'#34D399',width:90,flexShrink:0,overflow:'hidden',textOverflow:'ellipsis'}}>{p.name}</span>
                <span style={{flex:1,fontSize:11,color:'#9abcd4',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>{p.active_task?.title || ''}</span>
                <span className="mono" style={{fontSize:9,color:'#3a5a7a',flexShrink:0}}>
                  {p.active_task?.started_at ? Math.round((Date.now()/1000 - p.active_task.started_at)/60)+'м' : ''}
                </span>
              </div>
            ))}
          </div>

          {/* Queue + Commits */}
          <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:12}}>
            <div className="panel">
              <div className="panel-head">
                <div className="display text-xs tracking-widest neon-teal">⋯ ОЧЕРЕДЬ</div>
                <span className="chip" style={{borderColor:'rgba(168,85,247,.3)',color:'#a855f7'}}>{factoryQueue.length}</span>
              </div>
              {factoryQueue.length === 0 && <div className="p-4 mono text-xs text-center" style={{color:'#3a5a7a'}}>пусто</div>}
              {factoryQueue.length > 0 && (
                <div style={{padding:'10px 14px',fontSize:11,color:'#7ba3bd'}}>{factoryQueue.length} задач в очереди / бэклоге по всем проектам</div>
              )}
            </div>
            <div className="panel">
              <div className="panel-head">
                <div className="display text-xs tracking-widest neon-teal">⬦ КОММИТЫ</div>
                <span className="chip ok chip-live">live</span>
              </div>
              {factoryCommits.length === 0 && <div className="p-4 mono text-xs text-center" style={{color:'#3a5a7a'}}>нет коммитов</div>}
              {factoryCommits.map((c,i) => {
                const t = c.ts ? new Date(c.ts*1000).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'}) : '';
                return (
                  <div key={c.sha||i} className="row-hover" style={{display:'flex',alignItems:'center',gap:8,padding:'4px 14px',borderBottom:'1px solid rgba(34,211,238,.03)'}}>
                    <span className="mono sha-hover" style={{color:'#34D399',flexShrink:0,fontSize:9}}>{c.sha}</span>
                    <span style={{flex:1,fontSize:10,overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',color:'#7ba3bd'}}>{c.message}</span>
                    <span className="mono" style={{fontSize:9,color:'#3a5a7a',flexShrink:0}}>{t}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right column */}
        <div style={{display:'flex',flexDirection:'column',gap:12}}>

          {/* Deadlines today */}
          <div className="panel">
            <div className="panel-head">
              <div className="display text-xs tracking-widest neon-teal">📅 ДЕДЛАЙНЫ</div>
              <span className="chip" style={deadlines.length?{borderColor:'rgba(244,63,94,.3)',color:'#f43f5e'}:{}}>{deadlines.length}</span>
            </div>
            {deadlines.length === 0 && <div className="p-4 mono text-xs text-center" style={{color:'#3a5a7a'}}>нет дедлайнов</div>}
            {deadlines.slice(0,5).map((d,i) => {
              const dt = d.due_at ? new Date(d.due_at*1000) : null;
              const day = dt ? dt.getDate() : '-';
              const timeStr = dt ? dt.toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'}) : '';
              const tagColor = {'встреча':'#fde047','дедлайн':'#f43f5e','релиз':'#4ade80','оплата':'#fb923c'}[d.tag] || '#34D399';
              return (
                <div key={d.id||i} className="row-hover" style={{display:'flex',alignItems:'center',gap:10,padding:'8px 14px',borderBottom:'1px solid rgba(34,211,238,.04)'}}>
                  <div style={{textAlign:'center',width:32,flexShrink:0}}>
                    <div className="mono font-black" style={{fontSize:16,color:tagColor,lineHeight:1}}>{day}</div>
                    <div className="mono" style={{fontSize:7,color:'#3a5a7a'}}>{timeStr}</div>
                  </div>
                  <div style={{flex:1,overflow:'hidden'}}>
                    <div style={{fontSize:11,color:'#a0c0d8',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>{d.title}</div>
                    {d.tag && <div className="mono" style={{fontSize:8,color:tagColor,marginTop:1}}>{d.tag}</div>}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Boot session log - заменяет бесполезный лог событий */}
          <div className="panel" style={{flex:1}}>
            <div className="panel-head">
              <div className="display text-xs tracking-widest neon-teal">◈ BOOT SESSION</div>
              {bootLog && (
                <span className="mono" style={{fontSize:9,color:'#4a6780'}}>
                  {new Date(bootLog.ts||Date.now()).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'})} · {(bootLog.time_label||'').toUpperCase()}{bootLog.day_label ? ' · ' + bootLog.day_label : ''}
                </span>
              )}
            </div>
            <div className="mono">
              {!bootLog && (
                <div className="py-6 text-center" style={{color:'#3a5a7a',fontSize:12}}>{'>'} перезапусти страницу для загрузки лога</div>
              )}
              {bootLog && (bootLog.lines||[]).map(([text, status], i) => (
                <div key={i} style={{display:'flex',gap:7,padding:'4px 12px',borderBottom:'1px solid rgba(34,211,238,.03)'}}>
                  <span style={{
                    color:status==='ok'?'#34D399':status==='warn'?'#fde047':'#3a5a7a',
                    flexShrink:0,width:34,fontSize:10,fontWeight:700,lineHeight:1.9
                  }}>[{status==='ok'?'OK':status==='warn'?'!!':'..'}]</span>
                  <span style={{color:'#7aabcc',flex:1,fontSize:12,lineHeight:1.9}}>{(text||'').replace(/^> /,'')}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* ── Token Usage by Feature ── */}
      {featureUsage.length > 0 && (
        <div className="panel panel-cyber dash-enter" style={{'--d':'240ms',marginBottom:12}}>
          <div className="panel-head">
            <div className="display text-xs tracking-widest neon-teal">⬡ ТОКЕНЫ · 24Ч</div>
            <span className="mono" style={{fontSize:9,color:'#3a5a7a'}}>по категориям</span>
          </div>
          <table style={{width:'100%',borderCollapse:'collapse',fontSize:10}}>
            <thead>
              <tr style={{borderBottom:'1px solid rgba(34,211,238,.1)'}}>
                <th className="mono" style={{textAlign:'left',padding:'4px 14px',color:'#3a5a7a',fontWeight:400,fontSize:9,letterSpacing:1}}>КАТЕГОРИЯ</th>
                <th className="mono" style={{textAlign:'right',padding:'4px 10px',color:'#3a5a7a',fontWeight:400,fontSize:9,letterSpacing:1}}>INPUT</th>
                <th className="mono" style={{textAlign:'right',padding:'4px 10px',color:'#3a5a7a',fontWeight:400,fontSize:9,letterSpacing:1}}>OUTPUT</th>
                <th className="mono" style={{textAlign:'right',padding:'4px 10px',color:'#3a5a7a',fontWeight:400,fontSize:9,letterSpacing:1}}>CACHE</th>
                <th className="mono" style={{textAlign:'right',padding:'4px 14px',color:'#3a5a7a',fontWeight:400,fontSize:9,letterSpacing:1}}>COST</th>
              </tr>
            </thead>
            <tbody>
              {featureUsage.map((r,i) => {
                const featureColor = {implement:'#34D399',design:'#a855f7',debug:'#f43f5e',verify:'#4ade80',refactor:'#fb923c',unknown:'#4a6780'}[r.feature] || '#7ba3bd';
                const fmt = n => n >= 1000 ? (n/1000).toFixed(1)+'k' : String(n);
                return (
                  <tr key={r.feature} style={{borderBottom:'1px solid rgba(34,211,238,.03)',background:i%2?'rgba(34,211,238,.015)':'transparent'}}>
                    <td style={{padding:'5px 14px'}}>
                      <span className="mono" style={{fontSize:10,color:featureColor,letterSpacing:1}}>{r.feature.toUpperCase()}</span>
                      <span className="mono" style={{fontSize:8,color:'#3a5a7a',marginLeft:6}}>{r.runs}×</span>
                    </td>
                    <td className="mono" style={{textAlign:'right',padding:'5px 10px',color:'#7ba3bd',fontSize:10}}>{fmt(r.input_tokens)}</td>
                    <td className="mono" style={{textAlign:'right',padding:'5px 10px',color:'#7ba3bd',fontSize:10}}>{fmt(r.output_tokens)}</td>
                    <td className="mono" style={{textAlign:'right',padding:'5px 10px',color:r.cached_tokens>0?'#4ade80':'#3a5a7a',fontSize:10}}>{fmt(r.cached_tokens)}</td>
                    <td className="mono" style={{textAlign:'right',padding:'5px 14px',color:'#fde047',fontSize:10}}>${r.cost.toFixed(3)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}



    </div>
  );
}

// ---------- Projects list view ----------
const PROJECT_STATUSES = [
  { value: 'planned',   label: 'Запланирован',  color: '#7ba3bd',  dot: '#4a6780' },
  { value: 'in_review', label: 'На ревью',       color: '#fde047',  dot: '#fde047' },
  { value: 'ready',     label: 'Готов',          color: '#86efac',  dot: '#86efac' },
  { value: 'archived',  label: 'Архив',          color: '#4a6780',  dot: '#4a6780' },
];

function ProjectStatusBadge({ status }) {
  const s = PROJECT_STATUSES.find(x => x.value === status) || PROJECT_STATUSES[0];
  return (
    <span className="chip" style={{ borderColor: s.color + '55', color: s.color, fontSize: 10 }}>
      <span style={{ display:'inline-block', width:6, height:6, borderRadius:'50%', background: s.dot, marginRight:4, verticalAlign:'middle' }}/>
      {s.label}
    </span>
  );
}

function ProjectStatusMenu({ project, onChanged }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const setStatus = async (val) => {
    setOpen(false);
    setBusy(true);
    try {
      if (val === 'archived') {
        await api.post(`/projects/${project.id}/archive`);
        toast(`"${project.name}" → архив`, 'warn');
      } else {
        if (project.project_status === 'archived') {
          await api.post(`/projects/${project.id}/unarchive`);
        }
        await api.patch(`/projects/${project.id}`, { project_status: val });
        toast(`статус обновлён`, 'info');
      }
      onChanged && onChanged();
    } catch (err) {
      toast('ошибка: ' + err.message, 'danger');
    } finally { setBusy(false); }
  };

  return (
    <span style={{ position:'relative' }} onClick={e=>e.stopPropagation()}>
      <button
        className="btn xs ghost"
        disabled={busy}
        title="Изменить статус"
        onClick={() => setOpen(o => !o)}
        style={{ fontSize: 10, padding: '2px 6px' }}>
        {busy ? <span className="spinner"/> : '▾'}
      </button>
      {open && (
        <div style={{
          position:'absolute', top:'100%', right:0, zIndex:200, marginTop:4,
          background:'#0a1628', border:'1px solid rgba(6,182,212,.25)',
          borderRadius:6, minWidth:140, boxShadow:'0 4px 16px rgba(0,0,0,.5)',
        }}>
          {PROJECT_STATUSES.map(s => (
            <div key={s.value}
              onClick={() => setStatus(s.value)}
              style={{
                padding:'7px 12px', cursor:'pointer', fontSize:12,
                color: project.project_status === s.value ? '#34D399' : s.color,
                background: project.project_status === s.value ? 'rgba(34,211,238,.07)' : 'transparent',
                display:'flex', alignItems:'center', gap:8,
              }}
              onMouseEnter={e=>e.currentTarget.style.background='rgba(34,211,238,.1)'}
              onMouseLeave={e=>e.currentTarget.style.background=project.project_status===s.value?'rgba(34,211,238,.07)':'transparent'}
            >
              <span style={{ width:8, height:8, borderRadius:'50%', background:s.dot, flexShrink:0 }}/>
              {s.label}
              {project.project_status === s.value && <span style={{marginLeft:'auto',color:'#34D399'}}>✓</span>}
            </div>
          ))}
        </div>
      )}
    </span>
  );
}

function ProjectsList({ projects, onOpen, onNew, onReload }) {
  const [showArchived, setShowArchived] = useState(false);
  const [viewMode, setViewMode] = useState(() => {
    try { return localStorage.getItem('helm_projects_view') || 'list'; } catch { return 'list'; }
  });
  const [dragOverKey, setDragOverKey] = useState(null);
  const setMode = (m) => {
    setViewMode(m);
    try { localStorage.setItem('helm_projects_view', m); } catch {}
  };

  const deleteProject = async (p) => {
    if (!confirm(`Переместить проект "${p.name}" в корзину?\n\nЗадачи останутся в БД, проект можно будет восстановить из КОРЗИНЫ.`)) return;
    try {
      await api.del(`/projects/${p.id}`);
      toast(`"${p.name}" → корзина`, 'warn');
      onReload && onReload();
    } catch (err) {
      toast('не удалось удалить: ' + err.message, 'danger');
    }
  };

  const setStatus = async (project, newStatus) => {
    const cur = project.project_status || 'planned';
    if (cur === newStatus) return;
    try {
      if (newStatus === 'archived') {
        await api.post(`/projects/${project.id}/archive`);
      } else if (cur === 'archived') {
        await api.post(`/projects/${project.id}/unarchive`);
        if (newStatus !== 'planned') {
          await api.patch(`/projects/${project.id}`, { project_status: newStatus });
        }
      } else {
        await api.patch(`/projects/${project.id}`, { project_status: newStatus });
      }
      const labelMap = { planned:'Запланировано', in_review:'На ревью', ready:'Готово', archived:'Архив' };
      toast(`"${project.name}" → ${labelMap[newStatus] || newStatus}`,
            newStatus==='archived' ? 'warn' : 'info');
      onReload && onReload();
    } catch (e) {
      toast('не удалось сменить статус: ' + e.message, 'danger');
    }
  };

  const activeProjects = projects.filter(p => !p.deleted_at && p.project_status !== 'archived');
  const archivedProjects = projects.filter(p => !p.deleted_at && p.project_status === 'archived');

  const groups = [
    { key: 'planned',   label: 'Запланированные', color: '#7ba3bd' },
    { key: 'in_review', label: 'На ревью',         color: '#fde047' },
    { key: 'ready',     label: 'Готовые',          color: '#86efac' },
  ];

  const kanbanCols = [
    { key: 'planned',   label: 'Запланировано', color: '#7ba3bd', accent: 'rgba(123,163,189,.4)' },
    { key: 'in_review', label: 'Нужно ревью',    color: '#fde047', accent: 'rgba(253,224,71,.45)' },
    { key: 'ready',     label: 'Готово',         color: '#86efac', accent: 'rgba(134,239,172,.45)' },
    { key: 'archived',  label: 'Архив',          color: '#4a6780', accent: 'rgba(74,103,128,.4)' },
  ];

  const renderCard = (p) => (
    <div key={p.id} className="panel p-5 clip-cyber cursor-pointer hover:neon-border-hot transition-all relative group"
         draggable
         onDragStart={e => {
           e.stopPropagation();
           e.dataTransfer.setData('text/plain', String(p.id));
           e.dataTransfer.effectAllowed = 'move';
         }}
         onClick={()=>onOpen(p.id)}>
      <div className="flex items-start justify-between mb-3 gap-2">
        <div className="min-w-0 flex-1">
          <div className="display text-lg tracking-wider truncate" style={{color:'#34D399'}}>{p.name}</div>
          <div className="mono text-[10px] mt-1" style={{color:'#4a6780'}}>#{p.id} · {p.run_mode||'autopilot'}</div>
        </div>
        <div className="flex items-center gap-1 flex-shrink-0">
          <span className={'chip ' + (p.active_task?'ok':'')}>
            <span className={'dot ' + (p.active_task?'live':'')}/>
            {p.active_task ? 'работает' : 'ожидание'}
          </span>
          <span className="flex items-center gap-1"
                onClick={e=>e.stopPropagation()}>
            <ProjectStatusMenu project={p} onChanged={onReload}/>
            {p.project_status !== 'archived' && (
              <button className="btn xs" title="В архив"
                      onClick={async e => { e.stopPropagation(); await api.post(`/projects/${p.id}/archive`); toast(`"${p.name}" → архив`, 'warn'); onReload && onReload(); }}>
                архив
              </button>
            )}
            {p.project_status === 'archived' && (
              <button className="btn xs primary" title="Разархивировать"
                      onClick={async e => { e.stopPropagation(); await api.post(`/projects/${p.id}/unarchive`); toast(`"${p.name}" из архива`); onReload && onReload(); }}>
                разархив
              </button>
            )}
            <LongPressBtn
              className="btn xs danger"
              title="держи 0.8с - в корзину"
              ms={800}
              onConfirm={() => deleteProject(p)}>
              <Icon path={icons.trash} className="w-3 h-3"/>
            </LongPressBtn>
          </span>
        </div>
      </div>
      <div className="text-xs mb-3 truncate" style={{color:'#7ba3bd'}}>
        {p.vision || <span style={{color:'#4a6780'}}>&gt; цель не задана</span>}
      </div>
      <div className="flex gap-2 flex-wrap items-center">
        <ProjectStatusBadge status={p.project_status || 'planned'}/>
        <span className="chip">задач: {p.stats ? (p.stats.backlog + p.stats.queued + p.stats.in_progress + p.stats.done + p.stats.failed) : (p.task_count ?? '-')}</span>
        {p.stats?.in_progress > 0 && <span className="chip ok">работает: {p.stats.in_progress}</span>}
        {p.stats?.done > 0 && <span className="chip">готово: {p.stats.done}</span>}
        {p.stats?.failed > 0 && <span className="chip" style={{color:'#ffbac8'}}>упало: {p.stats.failed}</span>}
        <span className="chip">итер: {p.iteration_count ?? 0}</span>
      </div>
    </div>
  );

  const renderKanban = () => {
    const allCards = [...activeProjects, ...archivedProjects];
    const handleDrop = async (e, colKey) => {
      e.preventDefault();
      setDragOverKey(null);
      const id = parseInt(e.dataTransfer.getData('text/plain'), 10);
      if (!id) return;
      const proj = allCards.find(p => p.id === id);
      if (!proj) return;
      await setStatus(proj, colKey);
    };
    return (
      <div className="grid gap-3" style={{gridTemplateColumns:'repeat(4, minmax(0,1fr))'}}>
        {kanbanCols.map(col => {
          const inCol = (col.key === 'archived' ? archivedProjects : activeProjects)
            .filter(p => (p.project_status || 'planned') === col.key);
          const isOver = dragOverKey === col.key;
          return (
            <div key={col.key}
                 onDragOver={e => { e.preventDefault(); e.dataTransfer.dropEffect='move'; setDragOverKey(col.key); }}
                 onDragLeave={() => setDragOverKey(d => d === col.key ? null : d)}
                 onDrop={e => handleDrop(e, col.key)}
                 className="panel p-3 flex flex-col"
                 style={{
                   minHeight: '60vh',
                   background: isOver ? 'rgba(34,211,238,.06)' : undefined,
                   borderColor: isOver ? '#34D399' : col.accent,
                   borderWidth: '1px',
                   borderStyle: 'solid',
                   transition: 'all .15s',
                 }}>
              <div className="flex items-center gap-2 mb-3 px-1">
                <span className="dot" style={{background: col.color, boxShadow:`0 0 6px ${col.color}`}}/>
                <div className="display text-sm tracking-widest" style={{color: col.color}}>{col.label}</div>
                <span className="chip ml-auto" style={{fontSize:10}}>{inCol.length}</span>
              </div>
              <div className="flex flex-col gap-3 flex-1 overflow-auto" style={{opacity: col.key==='archived'?0.7:1}}>
                {inCol.length === 0 ? (
                  <div className="mono text-[10px] text-center py-6" style={{color:'#4a6780'}}>
                    &gt; перетащи сюда
                  </div>
                ) : inCol.map(renderCard)}
              </div>
            </div>
          );
        })}
      </div>
    );
  };

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">ПРОЕКТЫ</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>
            &gt; все рабочие пространства · {viewMode==='kanban' ? 'перетаскивай карточки между колонками' : 'клик на карточку - открыть'}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {/* List / Kanban toggle */}
          <div className="flex" style={{border:'1px solid rgba(6,182,212,.25)', borderRadius:'3px', overflow:'hidden'}}>
            <button className={'btn xs ' + (viewMode==='list'?'primary':'')}
                    style={{borderRadius:0, borderRight:'1px solid rgba(6,182,212,.25)'}}
                    onClick={() => setMode('list')}>список</button>
            <button className={'btn xs ' + (viewMode==='kanban'?'primary':'')}
                    style={{borderRadius:0}}
                    onClick={() => setMode('kanban')}>канбан</button>
          </div>
          {viewMode === 'list' && (
            <button className={'btn sm ' + (showArchived ? 'primary' : '')}
                    onClick={() => setShowArchived(v => !v)}
                    title={archivedProjects.length === 0 ? 'Нет архивированных проектов' : 'Показать/скрыть архив'}>
              архив{archivedProjects.length > 0 ? ` (${archivedProjects.length})` : ''}
            </button>
          )}
          <button className="btn primary" onClick={onNew}><Icon path={icons.plus} className="w-4 h-4"/>НОВЫЙ ПРОЕКТ</button>
        </div>
      </div>

      {activeProjects.length === 0 && archivedProjects.length === 0 ? (
        <div className="panel p-12 text-center">
          <div className="display text-xl neon-yellow mb-2">&lt;ПУСТО&gt;</div>
          <div className="mono text-sm" style={{color:'#7ba3bd'}}>&gt; нет проектов. создай первый.</div>
        </div>
      ) : viewMode === 'kanban' ? renderKanban() : (
        <div className="space-y-6">
          {groups.map(group => {
            const groupProjects = activeProjects.filter(p => (p.project_status || 'planned') === group.key);
            if (groupProjects.length === 0) return null;
            return (
              <div key={group.key}>
                <div className="flex items-center gap-3 mb-3">
                  <div className="display text-sm tracking-widest" style={{color: group.color}}>{group.label}</div>
                  <span className="chip" style={{fontSize:10}}>{groupProjects.length}</span>
                  <div style={{flex:1, height:1, background:'rgba(6,182,212,.08)'}}/>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                  {groupProjects.map(renderCard)}
                </div>
              </div>
            );
          })}

          {showArchived && archivedProjects.length > 0 && (
            <div>
              <div className="flex items-center gap-3 mb-3">
                <div className="display text-sm tracking-widest" style={{color:'#4a6780'}}>Архивированные</div>
                <span className="chip" style={{fontSize:10}}>{archivedProjects.length}</span>
                <div style={{flex:1, height:1, background:'rgba(6,182,212,.08)'}}/>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4" style={{opacity:0.65}}>
                {archivedProjects.map(renderCard)}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ---------- Live feed view ----------
function LiveFeed({ events, projects }) {
  const [filter, setFilter] = useState('all'); // all | task | project | system
  const [paused, setPaused] = useState(false);
  const [displayed, setDisplayed] = useState([]);
  const bottomRef = useRef(null);
  const prevLenRef = useRef(0);
  const historicLoadedRef = useRef(false);

  // Загружаем историю при первом открытии, если SSE ещё не принёс события
  useEffect(() => {
    if (historicLoadedRef.current) return;
    historicLoadedRef.current = true;
    api.get('/events?limit=200').then(r => {
      if (!r || !r.length) return;
      // REST отдаёт DESC, переворачиваем чтобы новые были сверху после reverse в основном useEffect
      setDisplayed(prev => {
        if (prev.length > 0) return prev; // SSE уже что-то принёс
        return [...r]; // уже в порядке DESC - newest first
      });
    }).catch(() => {});
  }, []);

  // Map event type → {icon, label, color, detail-extractor}
  const EVENT_META = {
    'task.started':    { icon: '▶', label: 'задача запущена',   color: '#fde047' },
    'task.finished':   { icon: '✓', label: 'задача выполнена',  color: '#86efac' },
    'task.failed':     { icon: '✗', label: 'задача упала',      color: '#ff4d6d' },
    'task.created':    { icon: '+', label: 'задача создана',    color: '#34D399' },
    'task.updated':    { icon: '✎', label: 'задача обновлена',  color: '#7ba3bd' },
    'task.enqueued':   { icon: '→', label: 'задача в очередь',  color: '#34D399' },
    'task.cancelled':  { icon: '■', label: 'задача остановлена',color: '#ff7a90' },
    'worker.started':  { icon: '⚙', label: 'воркер стартовал', color: '#7ba3bd' },
    'pool.started':    { icon: '⚙', label: 'пул запущен',      color: '#7ba3bd' },
    'project.created': { icon: '📁', label: 'проект создан',   color: '#34D399' },
    'project.updated': { icon: '✎', label: 'проект изменён',   color: '#7ba3bd' },
    'project.deleted': { icon: '🗑', label: 'проект удалён',   color: '#ff4d6d' },
    'control.paused':  { icon: '⏸', label: 'пауза',           color: '#fde047' },
    'control.resumed': { icon: '▶', label: 'возобновлено',    color: '#86efac' },
    'control.restart': { icon: '↺', label: 'сервер перезапущен',color: '#fde047' },
    'directive.created':{ icon: '✎', label: 'директива добавлена', color: '#c4b5fd' },
    'tasks.ingested':  { icon: '↓', label: 'задачи загружены', color: '#34D399' },
    'rate_limit.hit':  { icon: '🚫', label: 'rate limit',     color: '#ff4d6d' },
  };

  const projectName = (id) => (projects||[]).find(p=>p.id===id)?.name || (id ? `#${id}` : null);

  const describe = (e) => {
    const kind = e.kind || e.type || '';
    const d = e.data || e.payload || {};
    if (kind === 'task.started' || kind === 'task.finished' || kind === 'task.failed') {
      return d.title || d.task_title || `задача #${d.task_id || e.task_id || '?'}`;
    }
    if (kind === 'task.created') return d.title || 'без названия';
    if (kind === 'project.created' || kind === 'project.updated') return d.name || '';
    if (kind === 'control.paused') return d.reason ? `причина: ${d.reason}` : '';
    if (kind === 'directive.created') return (d.text||'').slice(0,80);
    if (kind === 'tasks.ingested') return `${d.count || ''} задач`;
    if (kind === 'rate_limit.hit') return d.message || '';
    return e.message || (Object.keys(d).length ? JSON.stringify(d).slice(0,80) : '');
  };

  const typeGroup = (kind) => {
    if (!kind) return 'system';
    if (kind.startsWith('task')) return 'task';
    if (kind.startsWith('project')) return 'project';
    return 'system';
  };

  useEffect(() => {
    if (!paused) setDisplayed([...events].reverse()); // newest first
  }, [events, paused]);

  useEffect(() => {
    if (!paused && displayed.length > prevLenRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
    prevLenRef.current = displayed.length;
  }, [displayed]);

  const filtered = filter === 'all' ? displayed : displayed.filter(e => typeGroup(e.kind||e.type) === filter);

  const fmtTime = (ts) => {
    const d = new Date((ts||0)*1000);
    return d.toLocaleTimeString('ru-RU', {hour:'2-digit', minute:'2-digit', second:'2-digit'});
  };

  return (
    <div className="p-6 space-y-3">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">::LIVE-ЛЕНТА</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; события в реальном времени · {displayed.length} записей</div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {['all','task','project','system'].map(f => (
            <button key={f} className={'btn sm '+(filter===f?'primary':'')} onClick={()=>setFilter(f)}>
              {f==='all'?'все':f==='task'?'задачи':f==='project'?'проекты':'система'}
            </button>
          ))}
          <button className={'btn sm '+(paused?'primary':'')} onClick={()=>setPaused(v=>!v)}
            title={paused?'Возобновить обновление':'Заморозить ленту'}>
            {paused ? '▶ продолжить' : '⏸ стоп'}
          </button>
        </div>
      </div>

      <div className="panel" style={{maxHeight:'72vh', overflowY:'auto'}}>
        {filtered.length === 0 && (
          <div className="py-16 text-center mono text-sm" style={{color:'#4a6780'}}>&gt; событий нет · запусти проект</div>
        )}
        <div className="divide-y" style={{borderColor:'rgba(6,182,212,.05)'}}>
          {filtered.map((e, i) => {
            const kind = e.kind || e.type || '';
            const meta = EVENT_META[kind] || { icon: '·', label: kind || 'событие', color: '#4a6780' };
            const detail = describe(e);
            const projId = e.project_id;
            const pname = projId ? projectName(projId) : null;
            const isTask = kind.startsWith('task');
            const isDone = kind === 'task.finished';
            const isFail = kind === 'task.failed' || kind === 'rate_limit.hit';
            return (
              <div key={i} className="flex items-start gap-3 px-4 py-2"
                   style={{background: isFail ? 'rgba(255,77,109,.04)' : isDone ? 'rgba(134,239,172,.03)' : 'transparent'}}>
                <span className="mono text-[10px] flex-shrink-0 mt-0.5 w-[70px]" style={{color:'#4a6780'}}>
                  {fmtTime(e.ts || e.timestamp)}
                </span>
                <span className="flex-shrink-0 w-4 text-center text-sm">{meta.icon}</span>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="mono text-[11px]" style={{color: meta.color}}>{meta.label}</span>
                    {pname && <span className="chip" style={{fontSize:'10px', color:'#4a6780'}}>{pname}</span>}
                  </div>
                  {detail && (
                    <div className="text-xs mt-0.5 truncate" style={{color: isFail?'#ff7a90':'#d1fae5'}} title={detail}>
                      {detail}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        <div ref={bottomRef}/>
      </div>
    </div>
  );
}

// ---------- Activity Feed (модуль «Что произошло») ----------
// Отдельная вкладка сверху для ответа на вопрос «что Helm натворил пока меня не было».
// Объединяет task.done/failed (с авто-саммари), commits и events в единую ленту.
// Клик по элементу раскрывает саммари: что сделано, какие файлы тронуты, что сказал Claude.
function ActivityFeed({ projects }) {
  const [items, setItems] = useState([]);
  const [openId, setOpenId] = useState(null);
  const [filterProject, setFilterProject] = useState('all');
  const [filterType, setFilterType] = useState('all');  // all | task | commit | event
  const [busy, setBusy] = useState(false);

  const load = React.useCallback(() => {
    setBusy(true);
    const q = new URLSearchParams();
    q.set('limit', '100');
    if (filterProject !== 'all') q.set('project_id', filterProject);
    if (filterType !== 'all') q.set('types', filterType);
    api.get('/feed?' + q.toString())
      .then(r => setItems(r?.items || []))
      .catch(() => {})
      .finally(() => setBusy(false));
  }, [filterProject, filterType]);

  useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, [load]);

  const fmtTime = (ts) => {
    const d = new Date((ts || 0) * 1000);
    const now = new Date();
    const same = d.toDateString() === now.toDateString();
    const pad = n => n.toString().padStart(2,'0');
    if (same) return pad(d.getHours()) + ':' + pad(d.getMinutes());
    return pad(d.getDate()) + '.' + pad(d.getMonth()+1) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  };

  const kindChip = (kind) => {
    if (kind === 'task.done')   return <span className="chip ok">✓ done</span>;
    if (kind === 'task.failed') return <span className="chip danger">✗ fail</span>;
    if (kind === 'commit')      return <span className="chip" style={{borderColor:'#7c3aed', color:'#c4b5fd'}}>◆ commit</span>;
    return <span className="chip" style={{color:'#7ba3bd'}}>• event</span>;
  };

  const activeProjects = (projects || []).filter(p => !p.deleted_at);

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">::ЧТО ПРОИЗОШЛО</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>
            &gt; таски + коммиты + события - клик для саммари
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <select value={filterProject} onChange={e => setFilterProject(e.target.value)} style={{minWidth:180}}>
            <option value="all">все проекты</option>
            {activeProjects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <select value={filterType} onChange={e => setFilterType(e.target.value)}>
            <option value="all">всё</option>
            <option value="task">только задачи</option>
            <option value="task.done">только успехи</option>
            <option value="task.failed">только провалы</option>
            <option value="commit">коммиты</option>
            <option value="event">события</option>
          </select>
          <button className="btn" onClick={load} disabled={busy}>
            <Icon path={icons.refresh} className="w-4 h-4"/>
            {busy ? '…' : 'обновить'}
          </button>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head">
          <div className="display text-sm tracking-widest neon-teal">ЛЕНТА</div>
          <span className="chip">{items.length}</span>
        </div>
        <div className="divide-y" style={{borderColor:'rgba(6,182,212,.08)'}}>
          {items.length === 0 && !busy && (
            <div className="py-12 text-center mono text-sm" style={{color:'#4a6780'}}>&gt; пока пусто. дай воркерам поработать.</div>
          )}
          {items.map(it => {
            const expanded = openId === it.id;
            const canExpand = !!(it.summary || (it.meta?.files || []).length);
            return (
              <div key={it.id}>
                <div
                  className="grid grid-cols-[90px_100px_1fr_140px] gap-3 px-4 py-3 items-center"
                  style={{cursor: canExpand ? 'pointer' : 'default', background: expanded ? 'rgba(6,182,212,.05)' : 'transparent'}}
                  onClick={() => canExpand && setOpenId(expanded ? null : it.id)}
                >
                  <span className="mono text-xs" style={{color:'#4a6780'}}>{fmtTime(it.ts)}</span>
                  {kindChip(it.kind)}
                  <div className="min-w-0">
                    <div className="truncate text-sm">{it.title || it.subtitle || '-'}</div>
                    <div className="mono text-[10px] truncate" style={{color:'#4a6780'}}>
                      {it.project_name ? '[' + it.project_name + ']' : ''}
                      {it.task_title && it.title !== it.task_title ? ' · ' + it.task_title : ''}
                      {it.kind === 'task.done' && it.meta?.files_total ? ' · ' + it.meta.files_total + ' файлов' : ''}
                      {it.kind === 'commit' && it.meta?.files ? ' · ' + it.meta.files + ' files  +' + (it.meta.insertions||0) + '/-' + (it.meta.deletions||0) : ''}
                    </div>
                  </div>
                  <span className="mono text-[10px]" style={{color:'#4a6780'}}>
                    {canExpand ? (expanded ? '▲ скрыть' : '▼ подробнее') : ''}
                  </span>
                </div>
                {expanded && (
                  <div className="px-4 py-3 mono text-xs" style={{background:'rgba(3,6,14,.6)', color:'#c4d5e3', borderTop:'1px dashed rgba(6,182,212,.15)'}}>
                    {(it.meta?.files || []).length > 0 && (
                      <div className="mb-2">
                        <div className="neon-teal text-[10px] tracking-widest mb-1">FILES</div>
                        <div className="flex flex-wrap gap-1">
                          {(it.meta.files || []).map((f, i) => (
                            <span key={i} className="chip" style={{fontSize:'11px', color:'#7ba3bd'}}>{f}</span>
                          ))}
                          {it.meta.files_total > it.meta.files.length && (
                            <span className="chip" style={{fontSize:'11px'}}>…+{it.meta.files_total - it.meta.files.length}</span>
                          )}
                        </div>
                      </div>
                    )}
                    {it.meta?.commit_sha && (
                      <div className="mb-2">
                        <span className="neon-teal text-[10px] tracking-widest">COMMIT </span>
                        <code style={{color:'#c4b5fd'}}>{it.meta.commit_sha}</code>
                        {it.meta.commit_msg && <span style={{color:'#7ba3bd'}}> - {it.meta.commit_msg}</span>}
                      </div>
                    )}
                    {it.summary && (
                      <div style={{whiteSpace:'pre-wrap', lineHeight:1.5}}>{it.summary}</div>
                    )}
                    {!it.summary && !(it.meta?.files || []).length && (
                      <div style={{color:'#4a6780'}}>&gt; нет подробностей</div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

// ---------- Sessions ----------
function SessionsView({ projects }) {
  const [list, setList] = useState([]);
  const [busy, setBusy] = useState(false);
  const [openId, setOpenId] = useState(null);
  const [filterPid, setFilterPid] = useState('all');

  const load = () => {
    setBusy(true);
    api.get('/sessions?limit=50').then(r => setList(r || [])).catch(()=>{}).finally(()=>setBusy(false));
  };
  useEffect(() => { load(); const t = setInterval(load, 20000); return () => clearInterval(t); }, []);

  const projectName = (id) => (projects||[]).find(p=>p.id===id)?.name || (id ? `Проект #${id}` : 'неизвестен');

  const fmtDur = (s) => {
    if (!s) return null;
    if (s < 60) return `${s}с`;
    if (s < 3600) return `${Math.floor(s/60)}м ${s%60}с`;
    return `${Math.floor(s/3600)}ч ${Math.floor((s%3600)/60)}м`;
  };

  const fmtDate = (ts) => {
    if (!ts) return '-';
    const d = new Date(ts*1000);
    const now = new Date();
    const sameDay = d.toDateString() === now.toDateString();
    if (sameDay) return 'сегодня ' + d.toLocaleTimeString('ru-RU', {hour:'2-digit',minute:'2-digit'});
    return d.toLocaleDateString('ru-RU', {day:'2-digit',month:'short'}) + ' ' + d.toLocaleTimeString('ru-RU', {hour:'2-digit',minute:'2-digit'});
  };

  // Простой markdown → JSX: жирный, курсив, списки, заголовки
  const renderMd = (text) => {
    if (!text) return null;
    return text.split('\n').map((line, i) => {
      if (line.startsWith('## ')) return <div key={i} className="display text-sm neon-teal mb-1 mt-2">{line.slice(3)}</div>;
      if (line.startsWith('# '))  return <div key={i} className="display text-base neon-teal mb-1">{line.slice(2)}</div>;
      if (line.startsWith('**') && line.endsWith('**')) {
        return <div key={i} className="font-bold mt-1" style={{color:'#d1fae5'}}>{line.slice(2,-2)}</div>;
      }
      if (line.startsWith('- ')) {
        const content = line.slice(2).replace(/\*\*(.*?)\*\*/g, (_,m)=>m);
        return <div key={i} className="flex gap-2 py-0.5"><span style={{color:'#34D399', flexShrink:0}}>›</span><span>{content}</span></div>;
      }
      if (!line.trim()) return <div key={i} style={{height:'6px'}}/>;
      return <div key={i} className="py-0.5">{line.replace(/\*\*(.*?)\*\*/g, (_,m)=>m)}</div>;
    });
  };

  const allPids = [...new Set((list||[]).map(s=>s.project_id).filter(Boolean))];
  const visible = filterPid === 'all' ? list : list.filter(s => String(s.project_id) === String(filterPid));

  // Суммарная статистика
  const totalDone = list.reduce((a,s)=>a+(s.tasks_done||0),0);
  const totalFailed = list.reduce((a,s)=>a+(s.tasks_failed||0),0);
  const totalSec = list.reduce((a,s)=>a+(s.ended_at&&s.started_at ? s.ended_at-s.started_at : 0),0);

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">::СЕССИИ</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; история рабочих сессий · {list.length} сессий всего</div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <select value={filterPid} onChange={e=>setFilterPid(e.target.value)}
            style={{fontSize:'12px', padding:'4px 8px', background:'rgba(3,6,14,.9)', border:'1px solid rgba(34,211,238,.2)', color:'#7ba3bd', borderRadius:'3px'}}>
            <option value="all">все проекты</option>
            {allPids.map(id => <option key={id} value={id}>{projectName(id)}</option>)}
          </select>
          <button className="btn" onClick={load} disabled={busy}>
            <Icon path={icons.refresh} className="w-4 h-4"/>{busy?'…':'обновить'}
          </button>
        </div>
      </div>

      {/* Статистика */}
      <div className="grid grid-cols-3 gap-3">
        <div className="panel p-3 clip-cyber text-center">
          <div className="mono text-[10px] mb-1" style={{color:'#7ba3bd'}}>задач выполнено</div>
          <div className="display text-2xl neon-teal">{totalDone}</div>
        </div>
        <div className="panel p-3 clip-cyber text-center">
          <div className="mono text-[10px] mb-1" style={{color:'#7ba3bd'}}>упало</div>
          <div className="display text-2xl" style={{color: totalFailed>0?'#ff7a90':'#7ba3bd'}}>{totalFailed}</div>
        </div>
        <div className="panel p-3 clip-cyber text-center">
          <div className="mono text-[10px] mb-1" style={{color:'#7ba3bd'}}>всего времени</div>
          <div className="display text-2xl neon-teal">{fmtDur(Math.round(totalSec)) || '-'}</div>
        </div>
      </div>

      {/* Список сессий */}
      <div className="space-y-2">
        {visible.length === 0 && !busy && (
          <div className="panel py-12 text-center mono text-sm" style={{color:'#4a6780'}}>&gt; сессий нет</div>
        )}
        {visible.map(s => {
          const dur = s.ended_at && s.started_at ? Math.round(s.ended_at - s.started_at) : null;
          const expanded = openId === s.id;
          const hasSummary = !!(s.summary && s.summary.trim());
          const isActive = !s.ended_at;
          return (
            <div key={s.id} className="panel"
                 style={{border: isActive ? '1px solid rgba(253,224,71,.4)' : '1px solid rgba(6,182,212,.12)'}}>
              {/* Шапка карточки */}
              <div className="flex items-start gap-3 p-4 cursor-pointer"
                   onClick={() => setOpenId(expanded ? null : s.id)}>
                <div className="flex-shrink-0 text-center" style={{minWidth:'32px'}}>
                  {isActive
                    ? <span className="dot live" style={{display:'inline-block'}}/>
                    : <span className="mono text-[10px]" style={{color:'#4a6780'}}>#{s.id}</span>
                  }
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap mb-1">
                    <span className="display text-sm" style={{color: isActive?'#fde047':'#34D399'}}>
                      {isActive ? '● активная сессия' : projectName(s.project_id)}
                    </span>
                    {!isActive && <span className="mono text-[10px]" style={{color:'#4a6780'}}>{projectName(s.project_id)}</span>}
                    {isActive && <span className="chip" style={{borderColor:'rgba(253,224,71,.4)', color:'#fde047'}}>в процессе</span>}
                  </div>
                  {/* Первая строка саммари как превью */}
                  {hasSummary && !expanded && (
                    <div className="text-xs truncate" style={{color:'#7ba3bd'}}>
                      {s.summary.replace(/^#+\s*/,'').replace(/\*\*/g,'').split('\n')[0]}
                    </div>
                  )}
                  <div className="flex items-center gap-3 mt-1 flex-wrap">
                    <span className="mono text-[10px]" style={{color:'#4a6780'}}>{fmtDate(s.started_at)}</span>
                    {dur && <span className="mono text-[10px] neon-teal">{fmtDur(dur)}</span>}
                    {(s.tasks_done > 0) && <span className="chip ok">{s.tasks_done} выполнено</span>}
                    {(s.tasks_failed > 0) && <span className="chip" style={{borderColor:'rgba(255,77,109,.4)', color:'#ff7a90'}}>{s.tasks_failed} упало</span>}
                  </div>
                </div>
                <span className="mono text-[10px] flex-shrink-0" style={{color:'#4a6780'}}>
                  {expanded ? '▲' : '▼'}
                </span>
              </div>
              {/* Развёрнутое саммари */}
              {expanded && hasSummary && (
                <div className="px-4 pb-4 pt-0 mono text-xs space-y-0.5"
                     style={{color:'#c4d5e3', borderTop:'1px dashed rgba(6,182,212,.12)'}}>
                  <div className="pt-3">
                    {renderMd(s.summary)}
                  </div>
                </div>
              )}
              {expanded && !hasSummary && (
                <div className="px-4 pb-4 flex items-center gap-3"
                     style={{borderTop:'1px dashed rgba(6,182,212,.12)'}}>
                  <span className="mono text-xs" style={{color:'#4a6780'}}>&gt; саммари не сгенерировано</span>
                  {!isActive && (
                    <button className="btn sm primary" onClick={async e => {
                      e.stopPropagation();
                      try {
                        toast('генерирую саммари…');
                        await api.post(`/sessions/${s.id}/auto-summary`);
                        toast('саммари готово');
                        load();
                      } catch(err) { toast('ошибка: '+err.message, 'danger'); }
                    }}>
                      ✦ сгенерировать
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------- Directives ----------
function DirectivesView() {
  const [list, setList] = useState([]);
  const [text, setText] = useState('');
  const [priority, setPriority] = useState('steer');
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState('pending');
  const load = () => api.get('/directives?include_consumed=true&include_dismissed=true').then(r => setList(r || [])).catch(()=>{});
  useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, []);
  const submit = async () => {
    if (!text.trim()) return toast('напиши текст директивы', 'danger');
    setBusy(true);
    try { await api.post('/directives', { text, priority }); setText(''); toast('директива добавлена'); load(); }
    catch (e) { toast('ошибка: '+e.message, 'danger'); } finally { setBusy(false); }
  };
  const visible = list.filter(d => filter === 'all' || d.status === filter);
  const badge = (st) => st === 'pending' ? 'warn' : (st === 'consumed' ? 'ok' : 'danger');
  return (
    <div className="p-6 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">::ДИРЕКТИВЫ</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; живые инструкции для агента - вливаются в рабочий цикл на лету</div>
        </div>
        <div className="flex gap-2">
          {['pending','consumed','dismissed','all'].map(f => (
            <button key={f} className={'btn sm ' + (filter===f?'primary':'')} onClick={()=>setFilter(f)}>{f}</button>
          ))}
        </div>
      </div>
      <div className="panel p-4 mono text-xs space-y-1" style={{borderColor:'rgba(196,181,253,.2)', background:'rgba(196,181,253,.04)'}}>
        <div style={{color:'#c4b5fd', fontWeight:600}}>Что такое директивы?</div>
        <div style={{color:'#7ba3bd'}}>Директива - это сообщение агенту, которое он получит на следующей итерации рабочего цикла. Позволяет скорректировать курс без остановки работы.</div>
        <div className="flex gap-4 mt-1 flex-wrap">
          <span style={{color:'#7ba3bd'}}><span style={{color:'#c4b5fd'}}>steer</span> - мягкое указание направления</span>
          <span style={{color:'#7ba3bd'}}><span style={{color:'#fde047'}}>nudge</span> - приоритетное уточнение</span>
          <span style={{color:'#7ba3bd'}}><span style={{color:'#ff7a90'}}>hard</span> - жёсткое переопределение задачи</span>
        </div>
      </div>
      <div className="panel p-5">
        <div className="display text-sm tracking-widest neon-yellow mb-3">::НОВАЯ ДИРЕКТИВА</div>
        <textarea value={text} onChange={e=>setText(e.target.value)} rows="3" placeholder="&gt; например: сосредоточься на тестах, прежде чем добавлять фичи..." className="mb-3"/>
        <div className="flex gap-2 items-center">
          <label className="m-0 flex-shrink-0">priority</label>
          <select value={priority} onChange={e=>setPriority(e.target.value)} style={{ width: 140 }}>
            <option value="steer">steer</option>
            <option value="nudge">nudge</option>
            <option value="hard">hard</option>
          </select>
          <div className="flex-1"/>
          <button className="btn primary" disabled={busy} onClick={submit}>
            {busy ? <span className="spinner"/> : <Icon path={icons.plus} className="w-4 h-4"/>}
            send
          </button>
        </div>
      </div>
      <div className="panel">
        <div className="panel-head">
          <div className="display text-sm tracking-widest neon-teal">QUEUE</div>
          <span className="chip">{visible.length}</span>
        </div>
        <div className="divide-y" style={{borderColor:'rgba(6,182,212,.08)'}}>
          {visible.length === 0 && (
            <div className="py-12 text-center mono text-sm" style={{color:'#4a6780'}}>&gt; empty</div>
          )}
          {visible.map(d => (
            <div key={d.id} className="px-4 py-3 flex items-start gap-3">
              <span className={'chip ' + badge(d.status)}>{d.status}</span>
              <span className="chip warn">{d.priority}</span>
              <div className="flex-1 min-w-0">
                <div className="text-sm">{d.text}</div>
                <div className="mono text-[10px] mt-1" style={{color:'#4a6780'}}>
                  {d.project_id ? `proj #${d.project_id}` : 'global'}
                  {d.created_at && ` · ${new Date(d.created_at*1000).toLocaleString('ru-RU')}`}
                </div>
              </div>
              {d.status === 'pending' && (
                <button className="btn sm" onClick={async () => { await api.post(`/directives/${d.id}/dismiss`); load(); }}>
                  dismiss
                </button>
              )}
              <button className="btn sm danger" onClick={async () => {
                if (!confirm('Delete directive?')) return;
                await api.del(`/directives/${d.id}`); load();
              }}>
                <Icon path={icons.trash} className="w-3 h-3"/>
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ---------- Profiles ----------
function ProfilesView() {
  const [list, setList] = useState([]);
  const [active, setActive] = useState(null);
  const load = () => api.get('/profiles').then(r => setList(r || [])).catch(()=>{});
  useEffect(() => { load(); }, []);
  const apply = async (name) => {
    if (!confirm(`Apply profile "${name}"?`)) return;
    try { await api.post('/profiles/apply', { profile: name }); setActive(name); toast(`profile "${name}" applied`); }
    catch (e) { toast('ошибка: '+e.message, 'danger'); }
  };
  return (
    <div className="p-6 space-y-4">
      <div>
        <div className="display text-2xl font-bold tracking-widest neon-teal">::ПРОФИЛИ И ДИРЕКТИВЫ</div>
        <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; пресеты настроек рабочего цикла - применяются в один клик</div>
      </div>
      <div className="panel p-4 mono text-xs space-y-1" style={{borderColor:'rgba(253,224,71,.2)', background:'rgba(253,224,71,.03)'}}>
        <div style={{color:'#fde047', fontWeight:600}}>Что такое профили?</div>
        <div style={{color:'#7ba3bd'}}>Профиль - это именованный набор параметров рабочего цикла (лимиты итераций, режим работы и т.д.). Кнопка «apply» мгновенно применяет весь набор, заменяя текущие настройки. Удобно переключаться между режимами «агрессивный», «консервативный», «ревью».</div>
        <div style={{color:'#4a6780', marginTop:4}}>Профили создаются вручную через настройки сервера. Здесь только отображение и применение.</div>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {list.map(p => (
          <div key={p.name} className={'panel p-5 clip-cyber ' + (active===p.name?'neon-border-hot':'')}>
            <div className="flex items-start justify-between mb-3">
              <div>
                <div className="display text-lg tracking-wider neon-yellow">{p.name}</div>
                <div className="mono text-[10px] mt-1" style={{color:'#4a6780'}}>preset</div>
              </div>
              <span className="chip">{Object.keys(p.settings||{}).length} keys</span>
            </div>
            <div className="text-xs mb-3" style={{color:'#7ba3bd'}}>{p.description || <span style={{color:'#4a6780'}}>&gt; no description</span>}</div>
            <div className="mono text-[11px] space-y-1 mb-4 max-h-[140px] overflow-auto">
              {Object.entries(p.settings||{}).map(([k,v]) => (
                <div key={k} className="flex justify-between">
                  <span style={{color:'#7ba3bd'}}>{k}</span>
                  <span className="neon-teal">{String(v)}</span>
                </div>
              ))}
            </div>
            <button className="btn primary w-full" onClick={()=>apply(p.name)}>apply</button>
          </div>
        ))}
        {list.length === 0 && (
          <div className="panel p-10 text-center mono text-sm col-span-full" style={{color:'#4a6780'}}>&gt; no profiles defined</div>
        )}
      </div>
    </div>
  );
}

// ---------- History ----------
function HistoryView() {
  const [events, setEvents] = useState([]);
  const [filter, setFilter] = useState('');
  const [kindFilter, setKindFilter] = useState('all');
  const load = () => api.get('/events?limit=500').then(r => setEvents((r || []).map(normEvent))).catch(()=>{});
  useEffect(() => { load(); }, []);
  const kinds = useMemo(() => {
    const set = new Set(events.map(e => (e.kind||'log').split('.')[0]));
    return ['all', ...Array.from(set).sort()];
  }, [events]);
  const visible = events.filter(e => {
    if (kindFilter !== 'all' && !(e.kind || '').startsWith(kindFilter)) return false;
    if (filter && !JSON.stringify(e).toLowerCase().includes(filter.toLowerCase())) return false;
    return true;
  });
  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between gap-4">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">::ИСТОРИЯ</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; full event log (last 500)</div>
        </div>
        <button className="btn" onClick={load}><Icon path={icons.refresh} className="w-4 h-4"/>refresh</button>
      </div>
      <div className="panel p-3 flex gap-2 flex-wrap">
        <input placeholder="&gt; filter..." value={filter} onChange={e=>setFilter(e.target.value)} style={{ flex: 1, minWidth: 200 }}/>
        <select value={kindFilter} onChange={e=>setKindFilter(e.target.value)} style={{ width: 160 }}>
          {kinds.map(k => <option key={k} value={k}>{k}</option>)}
        </select>
      </div>
      <div className="panel">
        <div className="panel-head">
          <div className="display text-sm tracking-widest neon-teal">EVENTS</div>
          <span className="chip">{visible.length}</span>
        </div>
        <div className="p-4 mono text-xs max-h-[70vh] overflow-auto space-y-1" style={{color:'#7ba3bd'}}>
          {visible.length === 0 && <div className="text-center py-12" style={{color:'#4a6780'}}>&gt; no events</div>}
          {visible.map((e, i) => (
            <div key={e.id ?? i} className="grid grid-cols-[100px_140px_70px_1fr] gap-3 py-1 border-b" style={{borderColor:'rgba(6,182,212,.05)'}}>
              <span style={{color:'#4a6780'}}>{new Date((e.ts||0)*1000).toLocaleTimeString('en-GB')}</span>
              <span className="neon-teal truncate">[{e.kind||'log'}]</span>
              <span className="mono text-[10px]" style={{color:'#4a6780'}}>{e.project_id ? `p#${e.project_id}` : ''}</span>
              <span className="truncate">{e.message || JSON.stringify(e.data||{})}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ---------- Trash ----------
function ArchiveView({ onChanged, onOpen }) {
  const [list, setList] = useState([]);
  const load = () => api.get('/projects').then(r => setList((r||[]).filter(p => !p.deleted_at && p.project_status === 'archived'))).catch(()=>{});
  useEffect(() => { load(); }, []);
  const unarchive = async (id, name) => {
    try { await api.post(`/projects/${id}/unarchive`); toast(`"${name}" из архива`); load(); onChanged && onChanged(); }
    catch (e) { toast('не удалось: '+e.message, 'danger'); }
  };
  const trash = async (p) => {
    if (!confirm(`Переместить проект "${p.name}" в корзину?\n\nЗадачи останутся в БД, проект можно будет восстановить из КОРЗИНЫ.`)) return;
    try { await api.del(`/projects/${p.id}`); toast(`"${p.name}" → корзина`, 'warn'); load(); onChanged && onChanged(); }
    catch (e) { toast('не удалось: '+e.message, 'danger'); }
  };
  return (
    <div className="p-6 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">::АРХИВ</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; завершённые проекты · клик чтобы открыть · «разархив» вернёт в работу</div>
        </div>
        <button className="btn sm" onClick={load}>
          <Icon path={icons.refresh} className="w-3 h-3"/>обновить
        </button>
      </div>
      {list.length === 0 ? (
        <div className="panel p-12 text-center">
          <div className="display text-xl neon-yellow mb-2">&lt;ПУСТО&gt;</div>
          <div className="mono text-sm" style={{color:'#7ba3bd'}}>&gt; нет архивных проектов · кнопка «архив» на карточке отправит сюда</div>
        </div>
      ) : (
        <div className="panel">
          <div className="divide-y" style={{borderColor:'rgba(6,182,212,.08)'}}>
            {list.map(p => {
              const taskTotal = p.stats ? (p.stats.backlog + p.stats.queued + p.stats.in_progress + p.stats.done + p.stats.failed) : (p.task_count ?? 0);
              return (
                <div key={p.id} className="px-4 py-3 flex items-center gap-3 hover:bg-[rgba(34,211,238,.04)]"
                     style={{cursor: onOpen ? 'pointer' : 'default'}}
                     onClick={()=>onOpen && onOpen(p.id)}>
                  <Icon path={icons.folder} className="w-4 h-4" />
                  <div className="flex-1 min-w-0">
                    <div className="text-sm truncate" style={{color:'#34D399'}}>{p.name}</div>
                    <div className="mono text-[10px]" style={{color:'#4a6780'}}>
                      #{p.id} · задач: {taskTotal}
                      {p.stats?.done > 0 ? ` · готово: ${p.stats.done}` : ''}
                      {p.stats?.failed > 0 ? ` · упало: ${p.stats.failed}` : ''}
                    </div>
                  </div>
                  <button className="btn sm primary" onClick={e=>{e.stopPropagation(); unarchive(p.id, p.name);}}>
                    <Icon path={icons.refresh} className="w-3 h-3"/>разархив
                  </button>
                  <button className="btn sm danger" onClick={e=>{e.stopPropagation(); trash(p);}}>
                    <Icon path={icons.trash} className="w-3 h-3"/>в корзину
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

function TrashView({ onRestore }) {
  const [list, setList] = useState([]);
  const load = () => api.get('/projects?include_deleted=true').then(r => setList((r||[]).filter(p => p.deleted_at))).catch(()=>{});
  useEffect(() => { load(); }, []);
  const restore = async (id) => {
    try { await api.post(`/projects/${id}/restore`); toast('восстановлено'); load(); onRestore && onRestore(); }
    catch (e) { toast('не удалось: '+e.message, 'danger'); }
  };
  const purge = async (id, name) => {
    if (!confirm(`Удалить проект "${name}" НАВСЕГДА?\n\nЭто действие нельзя отменить. Задачи, события и коммиты - всё будет стёрто.`)) return;
    try { await api.del(`/projects/${id}/purge`); toast('удалено навсегда', 'warn'); load(); }
    catch (e) { toast('не удалось: '+e.message, 'danger'); }
  };
  const purgeAll = async () => {
    if (list.length === 0) return;
    if (!confirm(`Удалить ВСЕ ${list.length} проектов из корзины НАВСЕГДА?\n\nЭто действие нельзя отменить.`)) return;
    let ok = 0, fail = 0;
    for (const p of list) {
      try { await api.del(`/projects/${p.id}/purge`); ok++; }
      catch { fail++; }
    }
    toast(fail > 0 ? `удалено ${ok}, ошибок: ${fail}` : `удалено ${ok} проектов`, fail > 0 ? 'warn' : 'info');
    load();
  };
  return (
    <div className="p-6 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">::КОРЗИНА</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; удалённые проекты · восстанови или сотри навсегда</div>
        </div>
        {list.length > 0 && (
          <button className="btn sm danger" onClick={purgeAll}>
            <Icon path={icons.trash} className="w-3 h-3"/>удалить все ({list.length})
          </button>
        )}
      </div>
      {list.length === 0 ? (
        <div className="panel p-12 text-center">
          <div className="display text-xl neon-yellow mb-2">&lt;ПУСТО&gt;</div>
          <div className="mono text-sm" style={{color:'#7ba3bd'}}>&gt; корзина чиста</div>
        </div>
      ) : (
        <div className="panel">
          <div className="divide-y" style={{borderColor:'rgba(6,182,212,.08)'}}>
            {list.map(p => (
              <div key={p.id} className="px-4 py-3 flex items-center gap-3">
                <Icon path={icons.trash} className="w-4 h-4" />
                <div className="flex-1 min-w-0">
                  <div className="text-sm truncate">{p.name}</div>
                  <div className="mono text-[10px]" style={{color:'#4a6780'}}>
                    #{p.id} · удалён {p.deleted_at ? new Date(p.deleted_at*1000).toLocaleString('ru-RU') : '-'}
                  </div>
                </div>
                <button className="btn sm primary" onClick={()=>restore(p.id)}><Icon path={icons.refresh} className="w-3 h-3"/>восстановить</button>
                <button className="btn sm danger" onClick={()=>purge(p.id, p.name)}><Icon path={icons.trash} className="w-3 h-3"/>стереть</button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------- Tasks (global view) ----------
function TasksView({ projects }) {
  const [tasks, setTasks] = useState([]);
  const [busy, setBusy] = useState(false);
  const [statusFilter, setStatusFilter] = useState('all');
  const [pidFilter, setPidFilter] = useState('all');

  const load = () => {
    setBusy(true);
    api.get('/tasks?limit=500').then(r => setTasks(r || [])).catch(()=>{}).finally(()=>setBusy(false));
  };
  useEffect(() => { load(); }, []);

  const projectName = (id) => (projects||[]).find(p=>p.id===id)?.name || (id ? `#${id}` : '-');

  const STATUS_COLORS = {
    backlog: '#4a6780', queued: '#34D399', in_progress: '#fde047',
    done: '#86efac', failed: '#ff4d6d', cancelled: '#7ba3bd',
  };
  const STATUS_LABELS = {
    backlog: 'бэклог', queued: 'в очереди', in_progress: 'в работе',
    done: 'выполнено', failed: 'упало', cancelled: 'отменено',
  };

  const allPids = [...new Set((tasks||[]).map(t=>t.project_id).filter(Boolean))];
  const filtered = tasks.filter(t => {
    if (statusFilter !== 'all' && t.status !== statusFilter) return false;
    if (pidFilter !== 'all' && String(t.project_id) !== String(pidFilter)) return false;
    return true;
  });

  const counts = {};
  for (const t of tasks) counts[t.status] = (counts[t.status]||0) + 1;

  const fmtDate = (ts) => {
    if (!ts) return null;
    const d = new Date(ts*1000);
    return d.toLocaleDateString('ru-RU', {day:'2-digit',month:'short'}) + ' ' + d.toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
  };

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="display text-2xl font-bold tracking-widest neon-teal">::ЗАДАЧИ</div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; все задачи по всем проектам · {tasks.length} всего</div>
        </div>
        <button className="btn sm" onClick={load} disabled={busy}>
          <Icon path={icons.refresh} className="w-4 h-4"/>{busy?'…':'обновить'}
        </button>
      </div>

      {/* Счётчики по статусам */}
      <div className="flex gap-2 flex-wrap">
        <button className={'btn sm ' + (statusFilter==='all'?'primary':'')} onClick={()=>setStatusFilter('all')}>
          все ({tasks.length})
        </button>
        {Object.entries(STATUS_LABELS).map(([st, label]) => counts[st] > 0 && (
          <button key={st} className={'btn sm ' + (statusFilter===st?'primary':'')}
                  style={{borderColor: STATUS_COLORS[st]+'55', color: statusFilter===st?undefined:STATUS_COLORS[st]}}
                  onClick={()=>setStatusFilter(st)}>
            {label} ({counts[st]})
          </button>
        ))}
      </div>

      {/* Фильтр по проекту */}
      {allPids.length > 1 && (
        <select value={pidFilter} onChange={e=>setPidFilter(e.target.value)}
          style={{fontSize:'12px', padding:'4px 8px', background:'rgba(3,6,14,.9)', border:'1px solid rgba(34,211,238,.2)', color:'#7ba3bd', borderRadius:'3px', width:'auto'}}>
          <option value="all">все проекты</option>
          {allPids.map(id => <option key={id} value={id}>{projectName(id)}</option>)}
        </select>
      )}

      <div className="panel">
        {filtered.length === 0 && !busy && (
          <div className="py-12 text-center mono text-sm" style={{color:'#4a6780'}}>&gt; задач нет</div>
        )}
        <div className="divide-y" style={{borderColor:'rgba(6,182,212,.05)'}}>
          {filtered.map(t => {
            const color = STATUS_COLORS[t.status] || '#4a6780';
            return (
              <div key={t.id} className="px-4 py-3 flex items-start gap-3">
                <span className="mono text-[10px] flex-shrink-0 mt-0.5 w-[20px] text-right" style={{color:'#4a6780'}}>#{t.id}</span>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap mb-0.5">
                    <span className="text-sm truncate" style={{color: t.status==='in_progress'?'#fde047':undefined}}>{t.title}</span>
                    {t.status==='in_progress' && <span className="dot live" style={{display:'inline-block'}}/>}
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="chip" style={{fontSize:10, borderColor:color+'55', color}}>{STATUS_LABELS[t.status]||t.status}</span>
                    <span className="mono text-[10px]" style={{color:'#4a6780'}}>{projectName(t.project_id)}</span>
                    {t.priority && t.priority !== 'medium' && <span className="chip" style={{fontSize:10}}>{t.priority}</span>}
                    {t.created_at && <span className="mono text-[10px]" style={{color:'#4a6780'}}>{fmtDate(t.created_at)}</span>}
                  </div>
                  {t.description && (
                    <div className="text-xs mt-1 truncate" style={{color:'#4a6780'}}>{t.description.slice(0,120)}</div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

// ---------- Bugs (failed tasks view) ----------
function BugsView({ projects }) {
  const [tasks, setTasks] = useState([]);
  const [tgBugs, setTgBugs] = useState([]);
  const [busy, setBusy] = useState(false);
  const [importing, setImporting] = useState(false);
  const [pidFilter, setPidFilter] = useState('all');
  const [tab, setTab] = useState('tg'); // tg | failed

  const load = () => {
    setBusy(true);
    Promise.allSettled([
      api.get('/tasks?limit=500').then(r => setTasks((r||[]).filter(t => t.status === 'failed'))),
      api.get('/tgbot/bugs').then(r => setTgBugs(r?.bugs || [])),
    ]).finally(()=>setBusy(false));
  };
  useEffect(() => { load(); }, []);

  const projectName = (id) => (projects||[]).find(p=>p.id===id)?.name || (id ? `#${id}` : '-');
  const allPids = [...new Set((tasks||[]).map(t=>t.project_id).filter(Boolean))];
  const filtered = pidFilter === 'all' ? tasks : tasks.filter(t => String(t.project_id) === String(pidFilter));

  const fmtDate = (ts) => {
    if (!ts) return null;
    const d = new Date(ts*1000);
    return d.toLocaleDateString('ru-RU', {day:'2-digit',month:'short'}) + ' ' + d.toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
  };

  const retry = async (id) => {
    try {
      await api.patch(`/tasks/${id}`, { status: 'queued' });
      toast('задача поставлена в очередь повторно');
      load();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
  };

  const importAllFailed = async () => {
    if (!confirm(`Импортировать все ${tasks.length} упавших задач в Telegram-бот как баги?\n\nДубли (по helm_project_id) пропускаются.`)) return;
    setImporting(true);
    try {
      const r = await api.post('/tgbot/import-failed', {});
      toast(`📤 в TG: добавлено ${r.inserted}, пропущено ${r.skipped}`,
            r.inserted > 0 ? 'info' : 'warn');
      load();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
    finally { setImporting(false); }
  };

  const deleteTgBug = async (bug) => {
    if (!confirm(`Удалить баг #${bug.id} «${bug.title.slice(0,60)}» из Telegram-бота?`)) return;
    try {
      const r = await api.del(`/tgbot/bugs/${bug.id}`);
      if (r.ok) {
        toast(`баг #${bug.id} удалён из TG`, 'warn');
        load();
      } else {
        toast('не удалось: ' + (r.detail||''), 'danger');
      }
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
  };

  const helmStatusChip = (b) => {
    if (!b.helm_project_id) return <span className="chip" style={{fontSize:10, color:'#4a6780'}}>не в Helm</span>;
    if (b.helm_deleted) return <span className="chip" style={{fontSize:10, color:'#ff7a90'}}>удалён</span>;
    const s = b.helm_status || 'planned';
    const labels = { planned:'запланирован', in_review:'на ревью', ready:'готов', archived:'архив' };
    const colors = { planned:'#7ba3bd', in_review:'#fde047', ready:'#86efac', archived:'#4a6780' };
    return <span className="chip" style={{fontSize:10, color: colors[s]||'#7ba3bd'}}>{labels[s] || s}</span>;
  };

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="display text-2xl font-bold tracking-widest" style={{color:'#ff4d6d', textShadow:'0 0 10px rgba(255,77,109,.4)'}}>
            ::БАГИ
          </div>
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>
            &gt; TG-баги: <b style={{color:'#fde047'}}>{tgBugs.length}</b> · упавшие задачи: <b style={{color:'#ff7a90'}}>{tasks.length}</b>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {tab === 'failed' && tasks.length > 0 && (
            <button className="btn sm" disabled={importing}
                    style={{borderColor:'rgba(253,224,71,.5)', color:'#fde047'}}
                    onClick={importAllFailed}
                    title="Все упавшие задачи → как баги в Telegram-бот">
              📤 импорт всех в TG
            </button>
          )}
          <button className="btn sm" onClick={load} disabled={busy}>
            <Icon path={icons.refresh} className="w-4 h-4"/>{busy?'…':'обновить'}
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex" style={{borderBottom:'1px solid rgba(6,182,212,.15)'}}>
        <button className="btn sm" onClick={()=>setTab('tg')}
                style={{borderRadius:0, borderBottom: tab==='tg'?'2px solid #fde047':'2px solid transparent',
                        color: tab==='tg'?'#fde047':undefined}}>
          🤖 Из Telegram-бота {tgBugs.length>0 && <span className="chip" style={{fontSize:10, marginLeft:6}}>{tgBugs.length}</span>}
        </button>
        <button className="btn sm" onClick={()=>setTab('failed')}
                style={{borderRadius:0, borderBottom: tab==='failed'?'2px solid #ff7a90':'2px solid transparent',
                        color: tab==='failed'?'#ff7a90':undefined}}>
          💥 Упавшие задачи {tasks.length>0 && <span className="chip" style={{fontSize:10, marginLeft:6}}>{tasks.length}</span>}
        </button>
      </div>

      {/* TG bugs section */}
      {tab === 'tg' && (
        tgBugs.length === 0 ? (
          <div className="panel p-12 text-center">
            <div className="display text-xl neon-yellow mb-2">&lt;ПУСТО&gt;</div>
            <div className="mono text-sm" style={{color:'#7ba3bd'}}>&gt; в боте нет открытых багов</div>
          </div>
        ) : (
          <div className="panel">
            <div className="divide-y" style={{borderColor:'rgba(253,224,71,.08)'}}>
              {tgBugs.map(b => (
                <div key={b.id} className="px-4 py-3 flex items-start gap-3"
                     style={{background: b.helm_status==='ready' || b.helm_status==='archived'
                                          ? 'rgba(134,239,172,.05)'
                                          : 'rgba(253,224,71,.03)'}}>
                  <span className="mono text-[10px] flex-shrink-0 mt-0.5 w-[24px] text-right" style={{color:'#4a6780'}}>#{b.id}</span>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm mb-0.5" style={{color:'#fde047'}}>{b.title}</div>
                    <div className="flex items-center gap-2 flex-wrap">
                      {helmStatusChip(b)}
                      {b.helm_name && <span className="mono text-[10px]" style={{color:'#7ba3bd'}}>→ {b.helm_name}</span>}
                      {b.priority && b.priority !== 'medium' && <span className="chip" style={{fontSize:10}}>{b.priority}</span>}
                    </div>
                    {b.description && (
                      <div className="text-xs mt-1 truncate" style={{color:'#4a6780'}}>{b.description.slice(0,140)}</div>
                    )}
                  </div>
                  <div className="flex flex-col gap-1 flex-shrink-0">
                    <button className="btn sm danger" onClick={()=>deleteTgBug(b)}
                            title="Удалить баг из bot.db (баг закрыт)">
                      🗑 удалить
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )
      )}

      {/* Failed tasks section */}
      {tab === 'failed' && (
        <>
          {allPids.length > 1 && (
            <select value={pidFilter} onChange={e=>setPidFilter(e.target.value)}
              style={{fontSize:'12px', padding:'4px 8px', background:'rgba(3,6,14,.9)', border:'1px solid rgba(34,211,238,.2)', color:'#7ba3bd', borderRadius:'3px', width:'auto'}}>
              <option value="all">все проекты</option>
              {allPids.map(id => <option key={id} value={id}>{projectName(id)}</option>)}
            </select>
          )}

          {filtered.length === 0 && !busy && (
            <div className="panel p-12 text-center">
              <div className="display text-xl neon-yellow mb-2">&lt;ЧИСТО&gt;</div>
              <div className="mono text-sm" style={{color:'#7ba3bd'}}>&gt; упавших задач нет</div>
            </div>
          )}

          {filtered.length > 0 && (
            <div className="panel">
              <div className="divide-y" style={{borderColor:'rgba(255,77,109,.08)'}}>
                {filtered.map(t => (
                  <div key={t.id} className="px-4 py-3 flex items-start gap-3"
                       style={{background:'rgba(255,77,109,.03)'}}>
                    <span className="mono text-[10px] flex-shrink-0 mt-0.5 w-[20px] text-right" style={{color:'#4a6780'}}>#{t.id}</span>
                    <div className="flex-1 min-w-0">
                      <div className="text-sm mb-0.5" style={{color:'#ff7a90'}}>{t.title}</div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="mono text-[10px]" style={{color:'#4a6780'}}>{projectName(t.project_id)}</span>
                        {t.completed_at && <span className="mono text-[10px]" style={{color:'#4a6780'}}>{fmtDate(t.completed_at)}</span>}
                        {t.priority && t.priority !== 'medium' && <span className="chip" style={{fontSize:10}}>{t.priority}</span>}
                      </div>
                      {t.description && (
                        <div className="text-xs mt-1 truncate" style={{color:'#4a6780'}}>{t.description.slice(0,120)}</div>
                      )}
                    </div>
                    <button className="btn sm yellow flex-shrink-0" onClick={()=>retry(t.id)} title="Поставить в очередь повторно">
                      ↩ retry
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

// ---------- START-popover: выбор режима + effort ----------
function StartPopover({ pid, detail, busy, onStart, onSaved }) {
  const [open, setOpen] = useState(false);
  // Локальные черновики, инициализируются при открытии поповера
  const curMode = detail?.run_mode || 'autopilot';
  const curEvery = detail?.review_every ?? 10;
  const curEffortMode = detail?.effort_mode || 'auto';
  const curEffortFixed = detail?.effort_fixed || 'medium';
  const [mode, setMode] = useState(curMode);
  const [every, setEvery] = useState(curEvery);
  const [effortMode, setEffortMode] = useState(curEffortMode);
  const [effortFixed, setEffortFixed] = useState(curEffortFixed);
  const [saving, setSaving] = useState(false);
  const [pauseOnFail, setPauseOnFail_] = useState(() => {
    try { return !!JSON.parse(localStorage.getItem(`helm_smart_pause_${pid}`)||'{}').pauseOnFail; } catch { return false; }
  });
  const [pauseOnLong, setPauseOnLong_] = useState(() => {
    try { return !!JSON.parse(localStorage.getItem(`helm_smart_pause_${pid}`)||'{}').pauseOnLong; } catch { return false; }
  });
  const savePause = (pof, pol) => {
    try { localStorage.setItem(`helm_smart_pause_${pid}`, JSON.stringify({ pauseOnFail: pof, pauseOnLong: pol })); } catch {}
  };

  useEffect(() => {
    if (!open) return;
    setMode(detail?.run_mode || 'autopilot');
    setEvery(detail?.review_every ?? 10);
    setEffortMode(detail?.effort_mode || 'auto');
    setEffortFixed(detail?.effort_fixed || 'medium');
  }, [open, detail]);

  const dirty = (
    mode !== curMode ||
    Number(every) !== Number(curEvery) ||
    effortMode !== curEffortMode ||
    effortFixed !== curEffortFixed
  );

  const save = async () => {
    setSaving(true);
    try {
      await api.patch(`/projects/${pid}`, {
        run_mode: mode,
        review_every: Math.max(1, Math.min(500, Number(every) | 0)),
        effort_mode: effortMode,
        effort_fixed: effortFixed,
      });
      toast('настройки сохранены');
      onSaved && onSaved();
    } catch (e) {
      toast('не удалось сохранить: ' + e.message, 'danger');
    } finally { setSaving(false); }
  };

  const saveAndStart = async () => {
    if (dirty) { await save(); }
    setOpen(false);
    onStart && onStart();
  };

  return (
    <div className="popover-wrap">
      <div className="split-btn">
        <button
          className="btn sm primary"
          disabled={busy}
          onClick={() => onStart && onStart()}
          data-tooltip="Поставить backlog в очередь · пул подхватит"
        >
          <Icon path={icons.play} className="w-3 h-3"/>СТАРТ
        </button>
        <button
          className="btn sm primary"
          disabled={busy}
          onClick={() => setOpen(o => !o)}
          data-tooltip="Настройки запуска"
          style={{ padding: '0 8px' }}
        >
          ▾
        </button>
      </div>
      {open && <div className="popover-bg" onClick={()=>setOpen(false)}/>}
      {open && (
        <div className="popover" onClick={e=>e.stopPropagation()}>
          <div className="row">
            <div className="row-title">::РЕЖИМ ЗАПУСКА</div>
            <div className="opt" style={{flexDirection:'column', alignItems:'flex-start'}} onClick={()=>setMode('autopilot')}>
              <div className="flex items-center gap-2 w-full">
                <span className={mode==='autopilot'?'dot':'dot'} style={mode==='autopilot'?{background:'#34D399', boxShadow:'0 0 8px #34D399'}:{}}/>
                <span className="title">Автопилот</span>
              </div>
              <span className="desc">Простой режим. Очередь крутится пока не опустеет.</span>
            </div>
            <div className="opt" style={{flexDirection:'column', alignItems:'flex-start'}} onClick={()=>setMode('review')}>
              <div className="flex items-center gap-2 w-full">
                <span className="dot" style={mode==='review'?{background:'#34D399', boxShadow:'0 0 8px #34D399'}:{}}/>
                <span className="title">С обзором каждые N задач</span>
              </div>
              <span className="desc">Сделаем N задач, потом пауза и ждём решения куда двигаться.</span>
              {mode === 'review' && (
                <div className="mt-2 w-full flex items-center gap-2">
                  <span className="mono text-[10px]" style={{color:'#7ba3bd'}}>N =</span>
                  <input type="number" min="1" max="500" value={every}
                    onChange={e=>setEvery(e.target.value)}
                    style={{maxWidth:'80px'}}
                  />
                  <span className="mono text-[10px]" style={{color:'#7ba3bd'}}>задач до обзора</span>
                </div>
              )}
            </div>
            <div className="opt" style={{flexDirection:'column', alignItems:'flex-start'}} onClick={()=>setMode('full')}>
              <div className="flex items-center gap-2 w-full">
                <span className="dot" style={mode==='full'?{background:'#fde047', boxShadow:'0 0 8px #fde047'}:{}}/>
                <span className="title" style={{color:'#fde047'}}>Фулл-автопилот</span>
              </div>
              <span className="desc">Без пауз и обзоров. Крутится до победы или до пустой очереди.</span>
            </div>
          </div>

          <div className="row">
            <div className="row-title">::БЮДЖЕТ УСИЛИЙ (токены)</div>
            <div className="opt" onClick={()=>setEffortMode('auto')}>
              <span className="dot" style={effortMode==='auto'?{background:'#34D399', boxShadow:'0 0 8px #34D399'}:{}}/>
              <div>
                <div className="title">АИ сам</div>
                <div className="desc">Claude решает по задаче · меньше контроля, гибче</div>
              </div>
            </div>
            <div className="opt" style={{flexDirection:'column', alignItems:'flex-start'}} onClick={()=>setEffortMode('fixed')}>
              <div className="flex items-center gap-2 w-full">
                <span className="dot" style={effortMode==='fixed'?{background:'#34D399', boxShadow:'0 0 8px #34D399'}:{}}/>
                <div>
                  <div className="title">Фиксированный</div>
                  <div className="desc">Один уровень на все задачи · экономит токены</div>
                </div>
              </div>
              {effortMode === 'fixed' && (
                <div className="mt-2 w-full">
                  <select value={effortFixed} onChange={e=>setEffortFixed(e.target.value)}>
                    <option value="low">LOW - минимум, экономный</option>
                    <option value="medium">MEDIUM - баланс</option>
                    <option value="high">HIGH - глубокий разбор</option>
                  </select>
                </div>
              )}
            </div>
          </div>

          {/* Smart Pause Rules (C) */}
          <div className="row">
            <div className="row-title">::АВТОПАУЗЫ</div>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={pauseOnFail} onChange={e=>{setPauseOnFail_(e.target.checked); savePause(e.target.checked, pauseOnLong);}} style={{accentColor:'#34D399'}}/>
              <span className="mono text-[11px]">пауза после 2 провалов подряд</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={pauseOnLong} onChange={e=>{setPauseOnLong_(e.target.checked); savePause(pauseOnFail, e.target.checked);}} style={{accentColor:'#34D399'}}/>
              <span className="mono text-[11px]">пауза если задача идёт &gt;30 мин</span>
            </label>
          </div>

          <div className="flex gap-2 mt-3">
            <button className="btn sm" disabled={saving || !dirty} onClick={save} data-tooltip="Сохранить, не запускать">
              {saving ? <><span className="spinner"/>сохраняю</> : 'СОХРАНИТЬ'}
            </button>
            <button className="btn sm primary flex-1" disabled={saving || busy} onClick={saveAndStart}>
              <Icon path={icons.play} className="w-3 h-3"/>{dirty ? 'СОХРАНИТЬ И СТАРТ' : 'СТАРТ'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// ---------- Project detail ----------
// ==========================================================
// Desktop Sort - UI для сортировки рабочего стола
// ==========================================================
