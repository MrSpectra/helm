// ── views/project.jsx ─────────────────────────────────────────
// Авто-сгенерировано из index.html рефакторингом.
// Работает в global script scope (НЕ ESM), доступны useState/useEffect/api/icons.

function IngestModal({ pid, onClose, onDone }) {
  const [text, setText] = useState('');
  const [smart, setSmart] = useState(true);
  const [loading, setLoading] = useState(false);

  const submit = async () => {
    if (!text.trim()) return;
    setLoading(true);
    try {
      const res = await api.post('/ingest', {
        project_id: pid,
        text: text.trim(),
        smart_split: smart,
        use_planner: smart,
      });
      toast(`создано задач: ${res.created?.length ?? '?'}`);
      onDone && onDone();
      onClose();
    } catch(e) {
      toast('ошибка: ' + e.message, 'danger');
    } finally { setLoading(false); }
  };

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" style={{minWidth:'520px',maxWidth:'640px'}} onClick={e=>e.stopPropagation()}>
        <div className="flex items-center justify-between mb-4">
          <div className="display text-sm neon-teal tracking-widest">::ЗАГРУЗИТЬ_ЗАДАЧУ</div>
          <button className="btn xs ghost" onClick={onClose}>✕</button>
        </div>
        <div className="space-y-3">
          <div>
            <label>Опиши что нужно сделать</label>
            <textarea value={text} onChange={e=>setText(e.target.value)} rows={6}
              style={{resize:'vertical'}} placeholder="Добавить авторизацию через JWT..."/>
          </div>
          <label style={{display:'flex',alignItems:'center',gap:'8px',cursor:'pointer'}}>
            <input type="checkbox" checked={smart} onChange={e=>setSmart(e.target.checked)}/>
            Умное планирование GSD (Claude разобьёт на задачи)
          </label>
          <div className="flex gap-2 justify-end pt-2">
            <button className="btn ghost" onClick={onClose}>отмена</button>
            <button className="btn primary" onClick={submit} disabled={loading||!text.trim()}>
              {loading ? <><span className="spinner"/>планируем…</> : '⚡ создать задачи'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function TaskEditModal({ task, onClose, onSaved }) {
  const [title, setTitle] = useState(task.title || '');
  const [desc, setDesc] = useState(task.description || '');
  const [priority, setPriority] = useState(task.priority ?? 3);
  const [mode, setMode] = useState(task.mode || 'hybrid');
  const [skillHint, setSkillHint] = useState(task.skill_hint || 'implement');
  const [acceptance, setAcceptance] = useState(task.acceptance || '');
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    try {
      await api.patch(`/tasks/${task.id}`, { title, description: desc, priority: Number(priority), mode, acceptance, skill_hint: skillHint });
      toast('задача обновлена');
      onSaved && onSaved();
      onClose();
    } catch(e) {
      toast('ошибка: ' + e.message, 'danger');
    } finally { setSaving(false); }
  };

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" style={{minWidth:'520px', maxWidth:'640px'}} onClick={e=>e.stopPropagation()}>
        <div className="flex items-center justify-between mb-4">
          <div className="display text-sm neon-teal tracking-widest">::РЕДАКТИРОВАНИЕ_ЗАДАЧИ_#{task.id}</div>
          <button className="btn xs ghost" onClick={onClose}>✕</button>
        </div>
        <div className="space-y-3">
          <div>
            <label>Заголовок</label>
            <input type="text" value={title} onChange={e=>setTitle(e.target.value)} placeholder="Что нужно сделать?" autoFocus/>
          </div>
          <div>
            <label>Описание / контекст</label>
            <textarea value={desc} onChange={e=>setDesc(e.target.value)} rows={5} style={{resize:'vertical'}} placeholder="Подробности, условия, ограничения..."/>
          </div>
          <div>
            <label>Критерий принятия (acceptance)</label>
            <textarea value={acceptance} onChange={e=>setAcceptance(e.target.value)} rows={2} style={{resize:'vertical'}} placeholder="Как понять что задача выполнена..."/>
          </div>
          <div className="flex gap-3">
            <div className="flex-1">
              <label>Приоритет (1=высший)</label>
              <input type="number" min="1" max="9" value={priority} onChange={e=>setPriority(e.target.value)}/>
            </div>
            <div className="flex-1">
              <label>Режим выполнения</label>
              <select value={mode} onChange={e=>setMode(e.target.value)}>
                <option value="hybrid">hybrid</option>
                <option value="code">code</option>
                <option value="plan">plan</option>
                <option value="research">research</option>
                <option value="review">review</option>
              </select>
            </div>
            <div className="flex-1">
              <label>Superpowers скилл</label>
              <select value={skillHint} onChange={e=>setSkillHint(e.target.value)}>
                <option value="implement">implement (TDD)</option>
                <option value="design">design (brainstorming)</option>
                <option value="debug">debug (systematic)</option>
                <option value="verify">verify (verification)</option>
                <option value="refactor">refactor (brainstorming)</option>
              </select>
            </div>
          </div>
          <div className="flex gap-2 justify-end pt-2">
            <button className="btn ghost" onClick={onClose}>отмена</button>
            <button className="btn primary" onClick={save} disabled={saving}>
              {saving ? <><span className="spinner"/>сохраняем…</> : '💾 сохранить'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ==========================================================
// LiveLogPanel - вывод лога текущей задачи в реальном времени
// ==========================================================
function LiveLogPanel({ task, onClose }) {
  const [lines, setLines] = useState([]);
  const [exists, setExists] = useState(false);
  const bottomRef = useRef(null);
  const tid = task?.id;

  useEffect(() => {
    if (!tid) return;
    let active = true;
    const poll = async () => {
      try {
        const r = await api.get(`/tasks/${tid}/log?tail=300`);
        if (!active) return;
        setLines(r.lines || []);
        setExists(r.exists || false);
      } catch {}
    };
    poll();
    const iv = setInterval(poll, 2000);
    return () => { active = false; clearInterval(iv); };
  }, [tid]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [lines]);

  if (!task) return null;

  return (
    <div className="panel scanline" style={{position:'relative'}}>
      <div className="panel-head">
        <div className="flex items-center gap-2">
          <span className="dot live radar"/>
          <span className="display text-xs tracking-widest neon-teal">::LIVE_LOG</span>
          <span className="chip">{task.title?.slice(0,40) || `#${task.id}`}</span>
        </div>
        <button className="btn xs ghost" onClick={onClose}>✕</button>
      </div>
      <div className="p-3 mono text-[11px] max-h-[30vh] overflow-auto" style={{color:'#7ba3bd', background:'rgba(3,6,14,.7)'}}>
        {!exists && <div className="py-4 text-center" style={{color:'#4a6780'}}>&gt; лог ещё не создан - задача только начала выполняться…</div>}
        {lines.length === 0 && exists && <div className="py-4 text-center" style={{color:'#4a6780'}}>&gt; empty - ждём вывода Claude…</div>}
        {lines.map((l, i) => {
          const isHeader = l.startsWith('===') || l.startsWith('---');
          const isTool = l.startsWith('[Tool:');
          const isHelm = l.startsWith('[helm]');
          const color = isHeader ? '#4a6780' : isTool ? '#fde047' : isHelm ? '#22c55e' : '#d1fae5';
          return <div key={i} style={{color, lineHeight:1.5, whiteSpace:'pre-wrap', wordBreak:'break-all'}}>{l}</div>;
        })}
        <div ref={bottomRef}/>
      </div>
    </div>
  );
}

// ==========================================================
// ReviewDigestBanner - показывается когда проект на паузе
// по review_requested, показывает что сделано + ждёт реакции
// ==========================================================
function ReviewDigestBanner({ pid, events, tasks, onResume, onClose, onShowReport }) {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(false);
  const [resuming, setResuming] = useState(false);

  // Найти последнее review_requested событие
  const reviewEv = (events || []).find(e => (e.type || e.kind) === 'project.review_requested');
  if (!reviewEv) return null;

  const payload = reviewEv.payload || reviewEv.data || {};
  const doneSince = payload.tasks_since_last_review || payload.threshold || '?';
  const threshold = payload.threshold || '?';
  const ts = reviewEv.ts || reviewEv.timestamp || 0;

  // Задачи завершённые после последнего review (используем completed_at как приближение)
  const recentDone = (tasks || []).filter(t => t.status === 'done').slice(-threshold);

  const generateSummary = async () => {
    setLoading(true);
    try {
      // Попробуем auto-summary через session или просто соберём из задач
      const txt = recentDone.map(t => `• ${t.title}${t.summary ? ': '+t.summary.slice(0,100) : ''}`).join('\n') || '- нет данных';
      setSummary(txt);
    } catch(e) {
      setSummary('Не удалось сгенерировать сводку.');
    } finally { setLoading(false); }
  };

  useEffect(() => { generateSummary(); }, [pid]);

  const resume = async () => {
    setResuming(true);
    try {
      await api.post('/control/resume', { project_id: pid });
      toast('продолжаем работу!');
      onResume && onResume();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
    finally { setResuming(false); }
  };

  return (
    <div className="panel neon-border-hot scanline" style={{background:'linear-gradient(135deg,rgba(11,18,36,.98),rgba(7,12,26,.98))', borderColor:'rgba(253,224,71,.6)'}}>
      <div className="panel-head" style={{borderColor:'rgba(253,224,71,.25)'}}>
        <div className="flex items-center gap-3">
          <span className="dot warn radar"/>
          <span className="display text-sm tracking-widest neon-yellow">::ОБЗОР_БАТЧА</span>
          <span className="chip warn">⏸ ждём решения</span>
        </div>
        <button className="btn xs ghost" onClick={onClose}>✕</button>
      </div>
      <div className="p-4 space-y-4">
        <div className="mono text-xs" style={{color:'#7ba3bd'}}>
          Выполнено <span className="neon-yellow">{doneSince}</span> задач из {threshold} запланированных в этом батче.
          {ts > 0 && <span style={{color:'#4a6780'}}> · {new Date(ts*1000).toLocaleTimeString('ru-RU')}</span>}
        </div>

        {/* Что сделано */}
        <div>
          <div className="display text-xs tracking-widest mb-2" style={{color:'#7ba3bd'}}>::ЧТО СДЕЛАНО</div>
          <div className="space-y-1 max-h-[20vh] overflow-auto">
            {loading && <div className="mono text-xs" style={{color:'#4a6780'}}>генерируем сводку…</div>}
            {!loading && recentDone.length === 0 && <div className="mono text-xs" style={{color:'#4a6780'}}>данные о задачах не найдены</div>}
            {!loading && recentDone.map(t => (
              <div key={t.id} className="mono text-xs py-1 px-2" style={{background:'rgba(34,211,238,.04)', border:'1px solid rgba(34,211,238,.1)', color:'#d1fae5'}}>
                <span className="neon-teal">✓</span> {t.title}
                {t.summary && <div style={{color:'#7ba3bd', marginTop:2, fontSize:10}}>{t.summary.slice(0,120)}</div>}
              </div>
            ))}
          </div>
        </div>

        {/* Действия */}
        <div className="flex gap-3 flex-wrap pt-1">
          <button className="btn primary" onClick={resume} disabled={resuming}>
            {resuming ? <><span className="spinner"/>запускаем…</> : '▶ продолжить'}
          </button>
          <button className="btn yellow" onClick={() => {
            // Предложить добавить задачи или изменить существующие
            toast('отредактируй задачи в канбане, затем нажми «продолжить»', 'warn');
          }}>
            ✏️ разобраться с задачами
          </button>
          <button className="btn ghost" onClick={onClose}>скрыть баннер</button>
          {onShowReport && <button className="btn ghost" onClick={onShowReport}>Подробнее →</button>}
        </div>
      </div>
    </div>
  );
}

// ==========================================================
// WorkerSlotsPanel - показывает воркеры проекта как слоты
// ==========================================================
function WorkerSlotsPanel({ workers, tasks, pid, onShowLog }) {
  const allWorkers = (workers?.workers || []).filter(w => w.project_id === pid);
  const [now, setNow] = useState(() => Date.now()/1000);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()/1000), 1000);
    return () => clearInterval(t);
  }, []);
  if (!allWorkers.length) return null;
  return (
    <div className="panel p-3">
      <div className="display text-xs tracking-widest mb-2" style={{color:'#7ba3bd'}}>::WORKERS</div>
      <div className="flex flex-wrap gap-2">
        {allWorkers.map(w => {
          const isBusy = w.status === 'busy';
          const currentTask = isBusy && w.current_task_id ? (tasks||[]).find(t => t.id === w.current_task_id) : null;
          const elapsed = currentTask?.started_at ? fmtDuration(now - currentTask.started_at) : null;
          return (
            <div key={w.id} className={'worker-slot ' + (isBusy ? 'busy' : '')}
                 style={{minWidth:220, cursor: isBusy ? 'pointer' : 'default'}}
                 onClick={() => isBusy && currentTask && onShowLog && onShowLog(currentTask)}>
              <span className={'dot ' + (isBusy ? 'live radar' : w.status === 'stopped' ? 'bad' : '')}/>
              <div className="flex-1 min-w-0">
                <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>worker #{w.id}</div>
                {isBusy && currentTask && (
                  <div className="mono text-[11px] truncate" style={{color:'#fde047'}}>{currentTask.title?.slice(0,30) || `task #${w.current_task_id}`}</div>
                )}
                {!isBusy && <div className="mono text-[11px]" style={{color:'#4a6780'}}>{w.status}</div>}
              </div>
              {isBusy && elapsed && <span className="mono text-[10px]" style={{color:'#7ba3bd', flexShrink:0}}>{elapsed}</span>}
              {isBusy && (
                <button className="btn xs danger" style={{padding:'1px 6px', fontSize:'9px', flexShrink:0}}
                  onClick={async e => { e.stopPropagation(); if(currentTask){ if(!confirm('Остановить?')) return; try { await api.post('/tasks/'+currentTask.id+'/cancel'); } catch{} } }}>
                  ■
                </button>
              )}
              {isBusy && <div className="w-bar" style={{width: elapsed ? '100%' : '0%'}}/>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ==========================================================
// TimelineView - упрощённый Gantt по задачам проекта
// ==========================================================
function TimelineView({ tasks }) {
  const sorted = [...(tasks||[])].filter(t => t.started_at).sort((a,b) => a.started_at - b.started_at);
  if (!sorted.length) return <div className="mono text-xs py-8 text-center" style={{color:'#4a6780'}}>&gt; нет данных о времени выполнения</div>;
  const minT = Math.min(...sorted.map(t=>t.started_at));
  const maxT = Math.max(...sorted.map(t=>(t.completed_at||Date.now()/1000)));
  const totalSpan = Math.max(maxT - minT, 1);
  const statusColor = {in_progress:'#fde047',done:'#22c55e',failed:'#ff4d6d',queued:'#34D399',backlog:'#4a6780',blocked:'#ff7a90'};
  return (
    <div className="panel p-3">
      <div className="display text-xs tracking-widest mb-3" style={{color:'#7ba3bd'}}>::TIMELINE</div>
      <div className="space-y-2">
        {sorted.map(t => {
          const left = (t.started_at - minT) / totalSpan * 100;
          const width = Math.max(0.5, ((t.completed_at || Date.now()/1000) - t.started_at) / totalSpan * 100);
          const color = statusColor[t.status] || '#4a6780';
          const dur = t.completed_at ? fmtDuration(t.completed_at - t.started_at) : (t.started_at ? fmtDuration(Date.now()/1000 - t.started_at)+'…' : '');
          return (
            <div key={t.id} className="flex items-center gap-3">
              <div className="mono text-[10px] truncate" style={{width:160, color:'#7ba3bd', flexShrink:0}}>{t.title?.slice(0,24)||`#${t.id}`}</div>
              <div style={{flex:1, height:18, background:'rgba(34,211,238,.06)', borderRadius:3, position:'relative'}}>
                <div style={{
                  position:'absolute', left:left+'%', width:Math.min(100-left,width)+'%',
                  height:'100%', background:color, borderRadius:3, opacity:.8,
                  boxShadow:`0 0 6px ${color}55`
                }}/>
              </div>
              <div className="mono text-[10px]" style={{color:'#4a6780', width:60, textAlign:'right', flexShrink:0}}>{dur}</div>
            </div>
          );
        })}
      </div>
      <div className="flex justify-between mt-2 mono text-[9px]" style={{color:'#4a6780'}}>
        <span>{new Date(minT*1000).toLocaleTimeString('ru-RU', {hour:'2-digit',minute:'2-digit'})}</span>
        <span>{new Date(maxT*1000).toLocaleTimeString('ru-RU', {hour:'2-digit',minute:'2-digit'})}</span>
      </div>
    </div>
  );
}

// ==========================================================
// SessionReportModal - расширенный отчёт батча
// ==========================================================
function SessionReportModal({ pid, onResume, onClose }) {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [resuming, setResuming] = useState(false);

  useEffect(() => {
    setLoading(true);
    api.get(`/projects/${pid}/session-report`)
      .then(r => { setReport(r); setLoading(false); })
      .catch(() => setLoading(false));
  }, [pid]);

  const resume = async () => {
    setResuming(true);
    try {
      await api.post('/control/resume', { project_id: pid });
      toast('продолжаем работу!');
      onResume && onResume();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
    finally { setResuming(false); }
  };

  const doneTasks = report?.tasks?.filter(t => t.status === 'done') || [];
  const failedTasks = report?.tasks?.filter(t => t.status === 'failed') || [];

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" style={{minWidth:580, maxWidth:740, maxHeight:'85vh', overflow:'auto'}} onClick={e=>e.stopPropagation()}>
        <div className="flex items-center justify-between mb-4">
          <span className="display text-sm tracking-widest neon-yellow">::ОТЧЁТ_БАТЧА</span>
          <button className="btn xs ghost" onClick={onClose}>✕</button>
        </div>

        {loading && <div className="mono text-xs text-center py-8" style={{color:'#4a6780'}}><span className="spinner"/> загружаем отчёт…</div>}

        {!loading && report && (
          <div className="space-y-4">
            {/* Stats row */}
            <div className="grid grid-cols-3 gap-3">
              <div className="panel p-3 clip-cyber text-center">
                <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>выполнено</div>
                <div className="display text-2xl neon-teal">{report.done_count}</div>
              </div>
              <div className="panel p-3 clip-cyber text-center">
                <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>провалы</div>
                <div className="display text-2xl" style={{color: report.failed_count > 0 ? '#ff4d6d' : '#22c55e'}}>{report.failed_count}</div>
              </div>
              <div className="panel p-3 clip-cyber text-center">
                <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>стоимость</div>
                <div className="display text-2xl neon-yellow">${report.cost_usd > 0 ? report.cost_usd.toFixed(3) : '-'}</div>
              </div>
            </div>

            {/* Done tasks */}
            <div>
              <div className="display text-xs tracking-widest mb-2" style={{color:'#7ba3bd'}}>::ЧТО СДЕЛАНО</div>
              <div className="space-y-1 max-h-[22vh] overflow-auto">
                {doneTasks.map(t => (
                  <div key={t.id} className="mono text-xs px-2 py-1" style={{background:'rgba(34,211,238,.04)', border:'1px solid rgba(34,211,238,.1)'}}>
                    <span className="neon-teal">✓</span> {t.title}
                    {t.summary && <div style={{color:'#7ba3bd', fontSize:10, marginTop:2}}>{t.summary.slice(0,150)}</div>}
                    {t.commit_sha && <div style={{fontSize:10, color:'#c4b5fd', marginTop:2}}>commit: {t.commit_sha.slice(0,8)} {t.commit_msg ? '- '+t.commit_msg : ''}</div>}
                  </div>
                ))}
                {doneTasks.length === 0 && <div className="mono text-xs py-2" style={{color:'#4a6780'}}>- нет завершённых задач в этом батче</div>}
              </div>
            </div>

            {/* Changed files */}
            {report.changed_files?.length > 0 && (
              <div>
                <div className="display text-xs tracking-widest mb-2" style={{color:'#7ba3bd'}}>::ИЗМЕНЁННЫЕ ФАЙЛЫ ({report.changed_files.length})</div>
                <div className="flex flex-wrap gap-1 max-h-[12vh] overflow-auto">
                  {report.changed_files.map((f,i) => <span key={i} className="chip" style={{fontSize:'10px',color:'#7ba3bd'}}>{f}</span>)}
                </div>
              </div>
            )}

            {/* Failed */}
            {failedTasks.length > 0 && (
              <div>
                <div className="display text-xs tracking-widest mb-2" style={{color:'#ff7a90'}}>::ПРОВАЛЫ</div>
                <div className="space-y-1">
                  {failedTasks.map(t => (
                    <div key={t.id} className="mono text-xs px-2 py-1" style={{background:'rgba(255,77,109,.04)', border:'1px solid rgba(255,77,109,.2)'}}>
                      <span style={{color:'#ff4d6d'}}>✗</span> {t.title}
                      {t.error && <div style={{color:'#ff7a90', fontSize:10, marginTop:2}}>{t.error.slice(0,120)}</div>}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Token stats */}
            {(report.input_tokens > 0 || report.output_tokens > 0) && (
              <div className="mono text-[10px]" style={{color:'#4a6780'}}>
                токены: in={report.input_tokens.toLocaleString()} out={report.output_tokens.toLocaleString()}
              </div>
            )}

            {/* Actions */}
            <div className="flex gap-3 flex-wrap pt-2">
              <button className="btn primary" onClick={resume} disabled={resuming}>
                {resuming ? <><span className="spinner"/>запускаем…</> : '▶ продолжить'}
              </button>
              <button className="btn yellow" onClick={() => { toast('отредактируй задачи в канбане, затем нажми «продолжить»', 'warn'); onClose(); }}>
                ✏ разобраться с задачами
              </button>
              <button className="btn ghost" onClick={onClose}>скрыть</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// ==========================================================
// Export to Yandex.Disk - кнопка + поллер в карточке проекта
// ==========================================================

function ExportToYadiskButton({ pid, projectName }) {
  const [open, setOpen] = useState(false);
  const [share, setShare] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  // Прогресс/poller
  useEffect(() => {
    if (!share || !share.id) return;
    if (share.status === 'done' || share.status === 'failed') return;
    const t = setInterval(async () => {
      try {
        const s = await api.get(`/shares/${share.id}`);
        setShare(s);
      } catch (e) {
        setErr('Не могу получить статус: ' + e.message);
      }
    }, 1500);
    return () => clearInterval(t);
  }, [share?.id, share?.status]);

  // Авто-копия ссылки в буфер когда готово
  useEffect(() => {
    if (share?.status === 'done' && share.url) {
      try {
        navigator.clipboard.writeText(share.url);
        toast('✓ Ссылка скопирована в буфер');
      } catch {}
    }
  }, [share?.status, share?.url]);

  const start = async () => {
    setBusy(true); setErr(''); setShare(null);
    try {
      // notify=true - Helm дополнительно пришлёт сообщение в TG
      const r = await api.post(`/projects/${pid}/share?notify=true`, {});
      setShare({ id: r.share_id, status: r.status || 'pending', progress: 0 });
    } catch (e) {
      setErr(e.message);
      toast('ошибка: ' + e.message, 'danger');
    } finally {
      setBusy(false);
    }
  };

  const close = () => {
    setOpen(false);
    setShare(null);
    setErr('');
  };

  const copy = (url) => {
    navigator.clipboard.writeText(url).then(() => toast('✓ скопировано'));
  };

  return (
    <>
      <button className="btn sm"
              title="Зипнуть проект и опубликовать на Яндекс.Диске. Ссылка прилетит в Telegram + появится здесь"
              onClick={() => { setOpen(true); start(); }}>
        📤 Я.Диск
      </button>

      {open && (
        <div className="modal-bg" onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
          <div className="modal clip-cyber" style={{ minWidth: 520, maxWidth: 640 }}>
            <div className="display text-lg tracking-widest neon-teal mb-1">::EXPORT_TO_YADISK</div>
            <div className="mono text-xs mb-4" style={{color:'#7ba3bd'}}>
              &gt; <b>{projectName}</b> - zip → Яндекс.Диск → ссылка
            </div>

            {err && (
              <div className="mb-3" style={{padding:'10px 12px', background:'rgba(255,77,109,.1)',
                                              border:'1px solid rgba(255,77,109,.4)', borderRadius:3,
                                              color:'#ff4d6d', fontFamily:'monospace', fontSize:11}}>
                ❌ {err}
              </div>
            )}

            {!share && busy && (
              <div className="mb-3" style={{padding:'20px', textAlign:'center'}}>
                <span className="spinner"/> запускаю...
              </div>
            )}

            {share && share.status !== 'done' && share.status !== 'failed' && (
              <div className="mb-3">
                <div style={{height:6, background:'rgba(6,182,212,.15)', borderRadius:3,
                              overflow:'hidden', marginBottom:8}}>
                  <div style={{width:`${share.progress||0}%`, height:'100%',
                                background:'linear-gradient(90deg, #10B981, #34D399)',
                                transition:'width .4s ease'}}/>
                </div>
                <div className="mono text-xs" style={{color:'#34D399'}}>
                  {share.progress_msg || 'в работе...'} · {share.progress || 0}%
                </div>
              </div>
            )}

            {share && share.status === 'done' && share.url && (
              <div className="mb-3">
                <div className="mb-2" style={{fontSize:12, color:'#86efac'}}>
                  ✅ <b>Готово!</b>
                  {share.zip_size > 0 && <span style={{color:'#7ba3bd', marginLeft:8}}>
                    ({Math.round(share.zip_size/1024/1024*10)/10} МБ)
                  </span>}
                </div>
                <div className="flex gap-2 items-center mb-3">
                  <input readOnly value={share.url}
                         onClick={e => e.target.select()}
                         style={{flex:1, fontSize:11, padding:'6px 10px',
                                  background:'rgba(3,6,14,.7)', border:'1px solid rgba(6,182,212,.3)',
                                  color:'#34D399', fontFamily:'monospace', borderRadius:2}}/>
                  <button className="btn sm" onClick={() => copy(share.url)}>📋</button>
                  <a className="btn sm" href={share.url} target="_blank" rel="noreferrer">🌐</a>
                </div>
                <div className="mono text-[10px]" style={{color:'#4a6780'}}>
                  Ссылка скопирована в буфер автоматически. Также пришла в Telegram.
                </div>
              </div>
            )}

            {share && share.status === 'failed' && (
              <div className="mb-3" style={{padding:'10px 12px', background:'rgba(255,77,109,.1)',
                                              border:'1px solid rgba(255,77,109,.4)', borderRadius:3}}>
                <div style={{color:'#ff4d6d', fontWeight:'bold', marginBottom:4}}>❌ Не удалось</div>
                <div className="mono text-xs" style={{color:'#ff4d6d'}}>
                  {share.error || 'неизвестная ошибка'}
                </div>
              </div>
            )}

            <div className="flex justify-end gap-2 mt-4">
              {share && (share.status === 'done' || share.status === 'failed') && (
                <button className="btn" onClick={start} disabled={busy}>
                  ↻ ещё раз
                </button>
              )}
              <button className="btn primary" onClick={close}>
                {share?.status === 'done' ? 'готово' : 'закрыть'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}


// ==========================================================
// Auto-Improve - боковая панель в ProjectView
// ==========================================================
const IMPROVE_ALL_CATS = ['automation', 'ux', 'refactor', 'test', 'docs', 'perf', 'security', 'other'];

function ImprovePanel({ pid, onClose }) {
  const [latest, setLatest] = useState({ run: null, items: [] });
  const [runs, setRuns] = useState([]);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState('controlled');
  const [maxCycles, setMaxCycles] = useState(1);
  const [userNote, setUserNote] = useState({});
  const [filterCat, setFilterCat] = useState('all');
  const [sortBy, setSortBy] = useState('default');
  const [filterText, setFilterText] = useState('');
  const [expandedIds, setExpandedIds] = useState(new Set());
  const [showOnlyPending, setShowOnlyPending] = useState(false);
  // Focus
  const [focusHint, setFocusHint] = useState('');
  const [focusCats, setFocusCats] = useState([]);
  const [showFocus, setShowFocus] = useState(false);
  // History browsing
  const [viewRun, setViewRun] = useState(null);
  const [viewItems, setViewItems] = useState([]);
  // Stats
  const [stats, setStats] = useState(null);
  // Inline edit
  const [editId, setEditId] = useState(null);
  const [editFields, setEditFields] = useState({});

  const catColor = (c) => ({
    automation: '#34D399', ux: '#86efac', refactor: '#fde047',
    test: '#c4b5fd', docs: '#7ba3bd', perf: '#ffbc3a',
    security: '#ff4d6d', other: '#4a6780',
  })[c] || '#7ba3bd';

  const load = async () => {
    try {
      const [l, r] = await Promise.all([
        api.get(`/projects/${pid}/improve/latest`),
        api.get(`/projects/${pid}/improve/runs?limit=20`),
      ]);
      setLatest(l || { run: null, items: [] });
      setRuns(r?.runs || []);
    } catch {}
  };
  const loadStats = async () => {
    try { const s = await api.get(`/projects/${pid}/improve/stats`); setStats(s); } catch {}
  };
  const loadRunItems = async (r) => {
    if (viewRun?.id === r.id) { setViewRun(null); setViewItems([]); return; }
    try {
      const res = await api.get(`/projects/${pid}/improve/proposals?run_id=${r.id}`);
      setViewItems(res?.items || []);
      setViewRun(r);
    } catch {}
  };

  useEffect(() => {
    load(); loadStats();
    const t1 = setInterval(load, 5000);
    const t2 = setInterval(loadStats, 30000);
    return () => { clearInterval(t1); clearInterval(t2); };
  }, [pid]);

  const start = async () => {
    setBusy(true);
    try {
      await api.post(`/projects/${pid}/improve/start`, {
        mode, max_cycles: maxCycles,
        focus_hint: focusHint,
        focus_categories: focusCats,
      });
      toast('цикл улучшения запущен · Claude анализирует проект');
      load();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
    finally { setBusy(false); }
  };
  const stop = async () => {
    try { await api.post(`/projects/${pid}/improve/stop`); toast('остановлено','warn'); load(); }
    catch(e) { toast('ошибка: '+e.message, 'danger'); }
  };
  const approve = async (iid) => {
    try {
      if (userNote[iid]) await api.patch(`/improve/${iid}`, { user_note: userNote[iid] });
      await api.post(`/improve/${iid}/approve`);
      load();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
  };
  const reject = async (iid) => {
    try { await api.post(`/improve/${iid}/reject`); load(); }
    catch(e) { toast('ошибка: '+e.message, 'danger'); }
  };
  const defer = async (iid) => {
    try { await api.post(`/improve/${iid}/defer`); load(); }
    catch(e) { toast('ошибка: '+e.message, 'danger'); }
  };
  const applyApproved = async (continueCycle) => {
    if (!latest.run) return;
    setBusy(true);
    try {
      const r = await api.post(`/projects/${pid}/improve/apply`, {
        run_id: latest.run.id, approved_ids: [], rejected_ids: [],
        continue_cycle: !!continueCycle,
      });
      toast(`создано задач: ${(r.task_ids||[]).length}` + (r.next_cycle_started?' · следующий цикл запущен':''));
      await loadStats();
      load();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
    finally { setBusy(false); }
  };
  const bulkApproveAll = async () => {
    const proposed = (latest.items||[]).filter(i => i.status==='proposed');
    if (!proposed.length) return;
    setBusy(true);
    try {
      await Promise.all(proposed.map(i => api.post(`/improve/${i.id}/approve`)));
      toast(`одобрено ${proposed.length} предложений`);
      load();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
    finally { setBusy(false); }
  };
  const bulkRejectAll = async () => {
    const proposed = (latest.items||[]).filter(i => i.status==='proposed');
    if (!proposed.length) return;
    setBusy(true);
    try {
      await Promise.all(proposed.map(i => api.post(`/improve/${i.id}/reject`)));
      toast(`отклонено ${proposed.length} предложений`, 'warn');
      load();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
    finally { setBusy(false); }
  };
  const toggleExpand = (id) => setExpandedIds(s => {
    const next = new Set(s); next.has(id) ? next.delete(id) : next.add(id); return next;
  });
  const startEdit = (it) => {
    setEditId(it.id);
    setEditFields({ title: it.title, description: it.description, category: it.category });
  };
  const saveEdit = async () => {
    if (!editId) return;
    try {
      await api.patch(`/improve/${editId}`, editFields);
      setEditId(null); setEditFields({});
      load(); toast('сохранено');
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
  };
  const toggleFocusCat = (cat) => setFocusCats(cs =>
    cs.includes(cat) ? cs.filter(c => c !== cat) : [...cs, cat]
  );
  const itemBorderColor = (it) => {
    if (it.status === 'approved' || it.status === 'applied') return '#86efac';
    if (it.status === 'rejected') return '#ff4d6d';
    if (it.status === 'deferred') return '#ffbc3a';
    return it.picked ? '#fde047' : catColor(it.category);
  };

  const run = latest.run;
  const isAwaiting = run?.status === 'awaiting_review';
  const isRunning = run?.status === 'running' || run?.status === 'applying';
  const allItems = latest.items || [];
  const approvedCount = allItems.filter(i => i.status === 'approved').length;
  const proposedCount = allItems.filter(i => i.status === 'proposed').length;
  const rejectedCount = allItems.filter(i => i.status === 'rejected').length;
  const appliedCount  = allItems.filter(i => i.status === 'applied').length;
  const deferredCount = allItems.filter(i => i.status === 'deferred').length;
  const total = allItems.length;

  const availableCats = useMemo(() => {
    const cats = new Set(allItems.map(i => i.category).filter(Boolean));
    return ['all', ...Array.from(cats)];
  }, [allItems]);

  const visibleItems = useMemo(() => {
    let items = allItems;
    if (showOnlyPending) items = items.filter(i => i.status === 'proposed');
    if (filterCat !== 'all') items = items.filter(i => i.category === filterCat);
    if (filterText.trim()) {
      const q = filterText.toLowerCase();
      items = items.filter(i =>
        (i.title||'').toLowerCase().includes(q) ||
        (i.description||'').toLowerCase().includes(q)
      );
    }
    if (sortBy === 'impact')  items = [...items].sort((a,b) => (b.impact||0) - (a.impact||0));
    if (sortBy === 'effort')  items = [...items].sort((a,b) => (a.effort||5) - (b.effort||5));
    if (sortBy === 'ratio')   items = [...items].sort((a,b) => {
      const ra = (b.impact||1) / Math.max(b.effort||1, 1);
      const rb = (a.impact||1) / Math.max(a.effort||1, 1);
      return ra - rb;
    });
    return items;
  }, [allItems, filterCat, filterText, sortBy, showOnlyPending]);

  const impactColor = (v) => v >= 4 ? '#86efac' : v >= 3 ? '#fde047' : '#7ba3bd';
  const effortColor = (v) => v <= 2 ? '#86efac' : v <= 3 ? '#fde047' : '#ff7a90';
  const statusColor = (s) => ({
    awaiting_review: '#fde047', done: '#86efac', failed: '#ff4d6d',
    rate_limited: '#ff7a90', running: '#34D399', applying: '#34D399', stopped: '#4a6780',
  })[s] || '#34D399';
  const runModeLabel = (m) => m === 'auto' ? 'авто' : 'контроль';
  const hasFocus = focusHint.trim() || focusCats.length > 0;

  return (
    <div className="panel" style={{position:'sticky', top:'12px', maxHeight:'calc(100vh - 24px)', overflow:'auto'}}>
      {/* ── Шапка ── */}
      <div className="panel-head" style={{position:'sticky', top:0, background:'rgba(7,12,26,.95)', backdropFilter:'blur(8px)', zIndex:2}}>
        <span className="display text-sm tracking-widest neon-teal">::АВТОУЛУЧШЕНИЯ</span>
        <div className="flex items-center gap-1">
          {proposedCount > 0 && (
            <span className="chip" style={{color:'#fde047', borderColor:'rgba(253,224,71,.5)', fontSize:'9px'}}>
              {proposedCount} ждут
            </span>
          )}
          <button className="btn sm" onClick={onClose} title="Закрыть">×</button>
        </div>
      </div>

      <div className="p-3 space-y-3">
        {/* ── Режим + Циклы ── */}
        <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>режим</div>
        <div className="flex gap-1">
          <button className={'btn sm ' + (mode==='controlled'?'primary':'')} onClick={()=>setMode('controlled')}
                  title="Один цикл - вы проверяете предложения вручную">контроль</button>
          <button className={'btn sm ' + (mode==='auto'?'primary':'')} onClick={()=>setMode('auto')}
                  title="Автоматически применяет выбранные предложения">авто</button>
        </div>
        <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>циклы</div>
        <div className="flex gap-1 flex-wrap">
          {[1, 3, 5, -1].map(n => (
            <button key={n} className={'btn sm ' + (maxCycles===n?'primary':'')} onClick={()=>setMaxCycles(n)}>
              {n === -1 ? '∞' : n}
            </button>
          ))}
        </div>

        {/* ── Фокус-настройки ── */}
        <div>
          <button className="btn sm ghost" style={{fontSize:'9px', width:'100%', textAlign:'left', display:'flex', alignItems:'center', gap:4}}
                  onClick={()=>setShowFocus(v=>!v)}>
            <span>{showFocus ? '▲' : '▼'}</span>
            <span>фокус</span>
            {hasFocus && <span style={{color:'#34D399', fontSize:'8px'}}>●</span>}
            {hasFocus && <span style={{color:'#34D399', opacity:.7, fontSize:'9px', marginLeft:2}}>
              {[focusHint.trim() ? `"${focusHint.trim().slice(0,20)}…"` : null, focusCats.length ? focusCats.join(', ') : null].filter(Boolean).join(' · ')}
            </span>}
          </button>
          {showFocus && (
            <div className="mt-2 space-y-2 p-2 rounded" style={{background:'rgba(3,6,14,.5)', border:'1px solid rgba(34,211,238,.1)'}}>
              <input type="text"
                     placeholder="задание Claude (напр: «улучши тесты», «упрости архитектуру»)"
                     value={focusHint} onChange={e => setFocusHint(e.target.value)}
                     style={{background:'rgba(3,6,14,.6)', border:'1px solid rgba(34,211,238,.15)',
                             color:'#c4d5e3', fontSize:'10px', borderRadius:3, padding:'4px 7px',
                             width:'100%', boxSizing:'border-box', outline:'none'}}/>
              <div className="mono text-[9px]" style={{color:'#4a6780'}}>акцент категорий (пусто = все):</div>
              <div className="flex gap-1 flex-wrap">
                {IMPROVE_ALL_CATS.map(cat => (
                  <button key={cat}
                    className={'btn sm ' + (focusCats.includes(cat) ? '' : 'ghost')}
                    style={focusCats.includes(cat) ? {
                      background: catColor(cat)+'22', borderColor: catColor(cat),
                      color: catColor(cat), fontSize:'9px',
                    } : {color:'#4a6780', fontSize:'9px'}}
                    onClick={()=>toggleFocusCat(cat)}>{cat}</button>
                ))}
              </div>
              {hasFocus && (
                <button className="btn sm ghost" style={{fontSize:'9px', color:'#4a6780'}}
                        onClick={()=>{setFocusHint('');setFocusCats([]);}}>× сбросить фокус</button>
              )}
            </div>
          )}
        </div>

        {/* ── Кнопки запуска ── */}
        <div className="flex gap-1">
          <button className="btn sm primary flex-1" onClick={start} disabled={busy || isRunning}>
            <Icon path={icons.spark} className="w-3 h-3"/>
            {isRunning ? 'анализ…' : 'старт'}
          </button>
          {(isRunning || isAwaiting) && (
            <button className="btn sm" onClick={stop} disabled={busy} title="Остановить текущий цикл">стоп</button>
          )}
          <button className="btn sm ghost" onClick={load} title="Обновить данные" disabled={busy}>
            <Icon path={icons.refresh} className="w-3 h-3"/>
          </button>
        </div>

        {/* ── Статус текущего run ── */}
        {run && (
          <div className="mono text-[10px] p-2 rounded" style={{background:'rgba(3,6,14,.6)', color:'#7ba3bd'}}>
            <div className="flex items-center justify-between">
              <span>run #{run.id} · цикл {run.cycle_num}/{run.max_cycles<0?'∞':run.max_cycles} · {runModeLabel(run.mode)}</span>
              <span style={{color: statusColor(run.status)}}>{run.status}</span>
            </div>
            {run.focus_hint && (
              <div className="mt-0.5 truncate" style={{color:'#34D399', opacity:.7, fontSize:'9px'}}>
                ⚡ {run.focus_hint}
              </div>
            )}
            {run.generated_count > 0 && (
              <div className="mt-1" style={{color:'#34D399'}}>
                сгенерировано: {run.generated_count} · выбрано: {run.picked_count}
              </div>
            )}
            {isRunning && (
              <div className="mt-1" style={{height:2, background:'rgba(34,211,238,.1)', borderRadius:1}}>
                <div style={{height:'100%', width:'60%', background:'#34D399',
                  borderRadius:1, animation:'pulse 1.5s ease-in-out infinite',
                  boxShadow:'0 0 8px rgba(34,211,238,.6)'}}/>
              </div>
            )}
          </div>
        )}

        {/* ── Статистика предложений текущего run ── */}
        {total > 0 && (
          <div className="p-2 rounded" style={{background:'rgba(3,6,14,.5)', border:'1px solid rgba(34,211,238,.08)'}}>
            <div className="mono text-[10px] mb-1 flex gap-3 flex-wrap">
              {proposedCount > 0 && <span style={{color:'#fde047'}}>⏳ {proposedCount} ждут</span>}
              {approvedCount > 0 && <span style={{color:'#86efac'}}>✓ {approvedCount} одобрено</span>}
              {deferredCount > 0 && <span style={{color:'#ffbc3a'}}>⏸ {deferredCount} отложено</span>}
              {rejectedCount > 0 && <span style={{color:'#ff4d6d', opacity:.7}}>✕ {rejectedCount} откл.</span>}
              {appliedCount  > 0 && <span style={{color:'#34D399'}}>⚡ {appliedCount} создано</span>}
            </div>
            <div className="flex rounded overflow-hidden" style={{height:4, gap:1}}>
              {appliedCount  > 0 && <div style={{flex:appliedCount,  background:'#34D399'}}/>}
              {approvedCount > 0 && <div style={{flex:approvedCount, background:'#86efac'}}/>}
              {proposedCount > 0 && <div style={{flex:proposedCount, background:'rgba(253,224,71,.5)'}}/>}
              {deferredCount > 0 && <div style={{flex:deferredCount, background:'rgba(255,188,58,.4)'}}/>}
              {rejectedCount > 0 && <div style={{flex:rejectedCount, background:'rgba(255,77,109,.3)'}}/>}
            </div>
          </div>
        )}

        {/* ── Применить / продолжить (controlled, awaiting) ── */}
        {isAwaiting && (
          <div className="panel p-2 space-y-2" style={{border:'1px solid rgba(253,224,71,.2)', background:'rgba(253,224,71,.03)'}}>
            <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>
              одобрено: <strong className="neon-teal">{approvedCount}</strong>
              {' · '}ожидают: <strong style={{color:'#fde047'}}>{proposedCount}</strong>
              {deferredCount > 0 && <span style={{color:'#ffbc3a'}}>{' · '}отложено: {deferredCount}</span>}
            </div>
            {proposedCount > 0 && (
              <div className="flex gap-1">
                <button className="btn sm primary flex-1" onClick={bulkApproveAll} disabled={busy}
                        title="Одобрить все нерассмотренные">✓ все</button>
                <button className="btn sm danger flex-1" onClick={bulkRejectAll} disabled={busy}
                        title="Отклонить все нерассмотренные">✕ все</button>
              </div>
            )}
            <div className="flex gap-1">
              <button className="btn sm primary flex-1" onClick={() => applyApproved(false)}
                      disabled={busy || !approvedCount}>
                создать {approvedCount} задач
              </button>
              <button className="btn sm yellow" onClick={() => applyApproved(true)}
                      disabled={busy || !approvedCount} title="Применить и запустить следующий цикл">
                + цикл
              </button>
            </div>
          </div>
        )}

        {/* ── Статистика проекта (всё время) ── */}
        {stats && stats.total_runs > 0 && (
          <div className="p-2 rounded" style={{background:'rgba(3,6,14,.45)', border:'1px solid rgba(34,211,238,.06)'}}>
            <div className="mono text-[10px] mb-1" style={{color:'#4a6780'}}>
              циклов: {stats.total_runs}
              {stats.total_applied > 0 && (
                <span> · применено: <span style={{color:'#34D399', fontWeight:600}}>{stats.total_applied}</span></span>
              )}
              {stats.total_deferred > 0 && (
                <span style={{color:'#ffbc3a'}}> · отложено: {stats.total_deferred}</span>
              )}
            </div>
            {stats.by_category?.filter(c => c.applied > 0).length > 0 && (
              <div className="flex gap-1 flex-wrap">
                {stats.by_category.filter(c => c.applied > 0).map(c => (
                  <span key={c.category} className="chip"
                        style={{fontSize:'9px', color: catColor(c.category), borderColor: catColor(c.category)+'44'}}>
                    {c.category} ×{c.applied}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {/* ── Фильтры и сортировка ── */}
        {total > 0 && (
          <div className="space-y-2">
            <div className="flex items-center gap-1" style={{background:'rgba(3,6,14,.5)', border:'1px solid rgba(34,211,238,.12)', borderRadius:4, padding:'3px 6px'}}>
              <Icon path={icons.search} className="w-3 h-3" style={{color:'#4a6780', flexShrink:0}}/>
              <input type="text" placeholder="поиск предложений…" value={filterText}
                     onChange={e => setFilterText(e.target.value)}
                     style={{background:'transparent', border:'none', outline:'none', fontSize:'11px', color:'#c4d5e3', width:'100%', padding:0}}/>
              {filterText && (
                <button onClick={()=>setFilterText('')}
                        style={{background:'none',border:'none',color:'#4a6780',cursor:'pointer',padding:'0 2px',fontSize:'12px'}}>×</button>
              )}
            </div>
            {availableCats.length > 2 && (
              <div className="flex gap-1 flex-wrap">
                {availableCats.map(cat => (
                  <button key={cat}
                    className={'btn sm ' + (filterCat===cat ? '' : 'ghost')}
                    style={filterCat===cat ? {
                      background: cat==='all' ? 'rgba(34,211,238,.2)' : catColor(cat)+'33',
                      borderColor: cat==='all' ? '#34D399' : catColor(cat),
                      color: cat==='all' ? '#34D399' : catColor(cat),
                    } : {color:'#4a6780', fontSize:'9px'}}
                    onClick={()=>setFilterCat(cat)}>
                    {cat === 'all' ? 'все' : cat}
                  </button>
                ))}
              </div>
            )}
            <div className="flex gap-1 items-center flex-wrap">
              <span className="mono text-[9px]" style={{color:'#4a6780'}}>сорт:</span>
              {[['default','AI'], ['impact','impact↓'], ['effort','effort↑'], ['ratio','★ ratio']].map(([k,l]) => (
                <button key={k} className={'btn sm ' + (sortBy===k?'primary':'ghost')}
                        style={{fontSize:'9px'}} onClick={()=>setSortBy(k)}>{l}</button>
              ))}
              <button className={'btn sm ' + (showOnlyPending ? 'yellow' : 'ghost')}
                      style={{fontSize:'9px', marginLeft:'auto'}}
                      onClick={()=>setShowOnlyPending(v=>!v)} title="Показать только нерассмотренные">
                ⏳ pending
              </button>
            </div>
          </div>
        )}

        {/* ── Список предложений ── */}
        {allItems.length === 0 && run?.status !== 'running' && (
          <div className="mono text-[11px] py-4 text-center" style={{color:'#4a6780'}}>
            &gt; пока ничего. нажми "старт".
          </div>
        )}
        {allItems.length > 0 && visibleItems.length === 0 && (
          <div className="mono text-[11px] py-3 text-center" style={{color:'#4a6780'}}>
            &gt; нет совпадений для фильтра
          </div>
        )}

        {visibleItems.map(it => {
          const isProp = it.status === 'proposed';
          const isAppr = it.status === 'approved';
          const isRej  = it.status === 'rejected';
          const isAppl = it.status === 'applied';
          const isDef  = it.status === 'deferred';
          const expanded = expandedIds.has(it.id);
          const ratio = it.effort > 0 ? (it.impact / it.effort).toFixed(1) : '-';
          const isEditing = editId === it.id;
          return (
            <div key={it.id} className="task-card" style={{
              opacity: isRej ? 0.45 : isDef ? 0.65 : 1,
              borderLeft: '2px solid ' + itemBorderColor(it),
              transition: 'opacity .2s',
            }}>
              {/* Заголовок + категория */}
              {isEditing ? (
                <div className="space-y-1.5">
                  <input value={editFields.title||''} onChange={e=>setEditFields(f=>({...f,title:e.target.value}))}
                         style={{background:'rgba(3,6,14,.6)', border:'1px solid rgba(34,211,238,.2)', color:'#c4d5e3',
                                 fontSize:'11px', borderRadius:3, padding:'3px 6px', width:'100%', boxSizing:'border-box', outline:'none'}}/>
                  <textarea value={editFields.description||''} onChange={e=>setEditFields(f=>({...f,description:e.target.value}))}
                            rows={3} style={{background:'rgba(3,6,14,.6)', border:'1px solid rgba(34,211,238,.2)', color:'#c4d5e3',
                                    fontSize:'10px', borderRadius:3, padding:'3px 6px', width:'100%', boxSizing:'border-box',
                                    outline:'none', resize:'vertical', minHeight:56, fontFamily:'inherit'}}/>
                  <div className="flex gap-1 items-center flex-wrap">
                    <span className="mono text-[9px]" style={{color:'#4a6780'}}>кат:</span>
                    <select value={editFields.category||'other'} onChange={e=>setEditFields(f=>({...f,category:e.target.value}))}
                            style={{background:'rgba(3,6,14,.8)', border:'1px solid rgba(34,211,238,.2)',
                                    color:'#c4d5e3', fontSize:'10px', borderRadius:3, padding:'2px 4px', outline:'none'}}>
                      {IMPROVE_ALL_CATS.map(c => <option key={c} value={c}>{c}</option>)}
                    </select>
                    <button className="btn sm primary" style={{fontSize:'9px'}} onClick={saveEdit}>сохр</button>
                    <button className="btn sm ghost" style={{fontSize:'9px'}}
                            onClick={()=>{setEditId(null);setEditFields({});}}>отм</button>
                  </div>
                </div>
              ) : (
                <div className="text-xs flex items-start gap-2">
                  <span className="flex-1" style={{fontWeight: it.picked ? 700 : 400, lineHeight:1.35}}>
                    {it.picked && <span style={{color:'#fde047'}}>★ </span>}
                    {it.title}
                  </span>
                  <div className="flex items-center gap-1 flex-shrink-0">
                    <span className="chip" style={{fontSize:'9px', color: catColor(it.category), borderColor: catColor(it.category)+'55'}}>
                      {it.category}
                    </span>
                    {!isAppl && (
                      <button onClick={()=>startEdit(it)} title="Редактировать"
                              style={{background:'none',border:'none',color:'#4a6780',cursor:'pointer',
                                      fontSize:'11px',padding:'0 1px',lineHeight:1,opacity:.7}}>✏</button>
                    )}
                  </div>
                </div>
              )}

              {/* Impact / Effort / Ratio badges */}
              {!isEditing && (
                <div className="mono text-[10px] mt-1 flex gap-2 items-center flex-wrap" style={{color:'#4a6780'}}>
                  <span title="Ожидаемая польза (1-5)">
                    impact <span style={{color: impactColor(it.impact), fontWeight:600}}>{it.impact}</span>/5
                  </span>
                  <span title="Трудозатраты (1-5, меньше = лучше)">
                    effort <span style={{color: effortColor(it.effort), fontWeight:600}}>{it.effort}</span>/5
                  </span>
                  <span title="Коэффициент (impact/effort)" style={{color:'#34D399', opacity:.8}}>★{ratio}</span>
                  {isAppl && <span style={{color:'#86efac'}}>· task #{it.task_id}</span>}
                  {isAppr && !isAppl && <span className="chip" style={{color:'#86efac', borderColor:'rgba(134,239,172,.3)', fontSize:'9px'}}>одобрено</span>}
                  {isRej  && <span className="chip" style={{color:'#ff4d6d', borderColor:'rgba(255,77,109,.3)', fontSize:'9px'}}>отклонено</span>}
                  {isDef  && <span className="chip" style={{color:'#ffbc3a', borderColor:'rgba(255,188,58,.3)', fontSize:'9px'}}>отложено</span>}
                </div>
              )}

              {/* Описание - раскрываемое */}
              {!isEditing && it.description && (
                <div className="mt-1">
                  <div className="text-[11px]" style={{color:'#c4d5e3', lineHeight:1.4}}>
                    {expanded || it.description.length <= 180
                      ? it.description
                      : it.description.slice(0, 180) + '…'}
                  </div>
                  {it.description.length > 180 && (
                    <button onClick={() => toggleExpand(it.id)} className="mono text-[9px] mt-0.5"
                            style={{background:'none', border:'none', color:'#34D399', cursor:'pointer', padding:0}}>
                      {expanded ? '▲ свернуть' : '▼ подробнее'}
                    </button>
                  )}
                </div>
              )}

              {/* Действия для предложенных */}
              {isProp && !isEditing && (
                <div className="mt-2 space-y-1">
                  <input type="text" placeholder="уточнение / правка (опц)"
                         className="search-bar" style={{padding:'4px 8px', fontSize:'10px', width:'100%'}}
                         value={userNote[it.id] || ''}
                         onChange={e => setUserNote(s => ({...s, [it.id]: e.target.value}))}/>
                  <div className="flex gap-1">
                    <button className="btn sm primary flex-1" onClick={() => approve(it.id)} disabled={busy}>
                      <Icon path={icons.check} className="w-3 h-3"/>ок
                    </button>
                    <button disabled={busy} onClick={() => defer(it.id)}
                            title="Отложить - Claude может предложить снова позже"
                            style={{background:'rgba(255,188,58,.06)', border:'1px solid rgba(255,188,58,.35)',
                                    color:'#ffbc3a', borderRadius:4, padding:'3px 8px', cursor:'pointer', fontSize:'13px',
                                    lineHeight:1, display:'flex', alignItems:'center'}}>⏸</button>
                    <button className="btn sm danger flex-1" onClick={() => reject(it.id)} disabled={busy}>
                      <Icon path={icons.x} className="w-3 h-3"/>нет
                    </button>
                  </div>
                </div>
              )}

              {/* Действия для одобренных (не applied) */}
              {isAppr && !isAppl && !isEditing && (
                <div className="mt-1 flex gap-1">
                  <button className="btn sm ghost" style={{fontSize:'9px'}} onClick={() => defer(it.id)}>⏸ отложить</button>
                  <button className="btn sm ghost" style={{fontSize:'9px'}} onClick={() => reject(it.id)}>✕ отклонить</button>
                </div>
              )}

              {/* Одобрить / отложить отклонённое */}
              {isRej && !isEditing && (
                <div className="mt-1 flex gap-1">
                  <button className="btn sm ghost" style={{fontSize:'9px'}} onClick={() => approve(it.id)}>✓ одобрить</button>
                  <button className="btn sm ghost" style={{fontSize:'9px'}} onClick={() => defer(it.id)}>⏸ отложить</button>
                </div>
              )}

              {/* Действия для отложенных */}
              {isDef && !isEditing && (
                <div className="mt-1 flex gap-1">
                  <button className="btn sm ghost" style={{fontSize:'9px'}} onClick={() => approve(it.id)}>✓ одобрить</button>
                  <button className="btn sm ghost" style={{fontSize:'9px'}} onClick={() => reject(it.id)}>✕ отклонить</button>
                </div>
              )}
            </div>
          );
        })}

        {/* ── История циклов ── */}
        {runs.length > 0 && (
          <details>
            <summary className="mono text-[10px]" style={{color:'#4a6780', cursor:'pointer', userSelect:'none'}}>
              <Icon path={icons.history} className="w-3 h-3" style={{display:'inline', verticalAlign:'middle', marginRight:4}}/>
              история циклов ({runs.length})
            </summary>
            <div className="mt-2 space-y-1">
              {runs.map(r => (
                <div key={r.id}
                     className="mono text-[10px] p-1.5 rounded flex items-center gap-2 flex-wrap cursor-pointer"
                     style={{
                       background: viewRun?.id === r.id ? 'rgba(34,211,238,.07)' : 'rgba(3,6,14,.4)',
                       color: '#7ba3bd',
                       border: viewRun?.id === r.id ? '1px solid rgba(34,211,238,.2)' : '1px solid transparent',
                       transition: 'background .15s',
                     }}
                     onClick={() => loadRunItems(r)}>
                  <span style={{color:'#4a6780'}}>#{r.id}</span>
                  <span>цикл {r.cycle_num}/{r.max_cycles<0?'∞':r.max_cycles}</span>
                  <span style={{color:'#4a6780'}}>{runModeLabel(r.mode)}</span>
                  <span className="chip" style={{fontSize:'8px', padding:'1px 5px',
                    color: statusColor(r.status), borderColor: statusColor(r.status)+'44'}}>
                    {r.status}
                  </span>
                  {r.picked_count > 0 && <span style={{color:'#86efac'}}>★{r.picked_count}</span>}
                  {r.focus_hint && (
                    <span style={{color:'#34D399', opacity:.55, fontSize:'9px', maxWidth:80,
                                  overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}
                          title={r.focus_hint}>⚡{r.focus_hint.slice(0,20)}</span>
                  )}
                  <span style={{color:'#34D399', opacity:.4, marginLeft:'auto', fontSize:'9px'}}>
                    {viewRun?.id === r.id ? '▲' : '▼'}
                  </span>
                </div>
              ))}
            </div>
          </details>
        )}

        {/* ── Просмотр исторического run ── */}
        {viewRun && viewItems.length > 0 && (
          <div className="space-y-1.5">
            <div className="mono text-[10px] flex items-center gap-2 flex-wrap" style={{color:'#4a6780'}}>
              <span>run #{viewRun.id} · цикл {viewRun.cycle_num} · {runModeLabel(viewRun.mode)}</span>
              <span className="chip" style={{fontSize:'8px', color: statusColor(viewRun.status), borderColor: statusColor(viewRun.status)+'44'}}>
                {viewRun.status}
              </span>
              {viewRun.focus_hint && (
                <span style={{color:'#34D399', opacity:.7, fontSize:'9px'}} title={viewRun.focus_hint}>
                  ⚡ {viewRun.focus_hint.slice(0,40)}{viewRun.focus_hint.length>40?'…':''}
                </span>
              )}
            </div>
            {viewItems.map(it => (
              <div key={it.id} className="task-card" style={{
                opacity: it.status==='rejected' ? 0.4 : it.status==='deferred' ? 0.6 : 1,
                borderLeft: '2px solid ' + itemBorderColor(it),
              }}>
                <div className="text-xs flex items-start gap-2">
                  <span className="flex-1" style={{fontWeight: it.picked?700:400, lineHeight:1.3}}>
                    {it.picked && <span style={{color:'#fde047'}}>★ </span>}{it.title}
                  </span>
                  <span className="chip flex-shrink-0" style={{fontSize:'9px', color: catColor(it.category), borderColor: catColor(it.category)+'55'}}>
                    {it.category}
                  </span>
                </div>
                <div className="mono text-[10px] mt-0.5 flex gap-2 flex-wrap items-center" style={{color:'#4a6780'}}>
                  <span>impact <span style={{color: impactColor(it.impact)}}>{it.impact}</span></span>
                  <span>effort <span style={{color: effortColor(it.effort)}}>{it.effort}</span></span>
                  <span style={{fontSize:'9px', padding:'1px 5px', borderRadius:3,
                    background:'rgba(255,255,255,.04)',
                    color: it.status==='applied'?'#34D399':it.status==='approved'?'#86efac':
                           it.status==='rejected'?'#ff4d6d':it.status==='deferred'?'#ffbc3a':'#fde047'}}>
                    {it.status}
                  </span>
                  {it.task_id && <span style={{color:'#86efac'}}>→ task #{it.task_id}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ==========================================================
// ProjectDirectionPanel - панель корректировки курса проекта
// ==========================================================
function ProjectDirectionPanel({ pid, health, onPauseResume }) {
  const [directives, setDirectives] = useState([]);
  const [text, setText] = useState('');
  const [priority, setPriority] = useState('steer');
  const [busy, setBusy] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  const load = () =>
    api.get(`/directives?project_id=${pid}&include_global=false`)
       .then(r => setDirectives(r || []))
       .catch(() => {});

  useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, [pid]);

  const send = async (pauseFirst) => {
    const t = text.trim();
    if (!t) return;
    setBusy(true);
    try {
      if (pauseFirst) {
        await api.post('/control/pause', { reason: 'ручная правка курса' });
      }
      await api.post('/directives', { text: t, project_id: pid, priority });
      setText('');
      load();
      toast(pauseFirst ? '⏸ пауза + директива отправлена' : 'директива отправлена');
      onPauseResume && onPauseResume();
    } catch (e) { toast('ошибка: ' + e.message, 'danger'); }
    finally { setBusy(false); }
  };

  const dismiss = async (id) => {
    try { await api.post(`/directives/${id}/dismiss`); load(); }
    catch (e) { toast('ошибка: ' + e.message, 'danger'); }
  };

  const priorityLabel = { steer: 'направление', nudge: 'подсказка', hard_stop: 'жёсткое требование' };
  const priorityColor = { steer: '#34D399', nudge: '#7ba3bd', hard_stop: '#ff4d6d' };

  return (
    <div className="panel" style={{border:'1px solid rgba(253,224,71,.25)', background:'rgba(253,224,71,.03)'}}>
      <div className="panel-head" style={{cursor:'pointer'}} onClick={()=>setCollapsed(v=>!v)}>
        <div className="display text-sm tracking-widest" style={{color:'#fde047'}}>
          ✎ КОРРЕКТИРОВКА КУРСА
        </div>
        <span className="chip" style={{borderColor:'rgba(253,224,71,.4)', color:'#fde047'}}>
          {directives.length > 0 ? `${directives.length} активных` : 'нет директив'}
          {' '}{collapsed ? '▸' : '▾'}
        </span>
      </div>
      {!collapsed && (
        <div className="p-4 space-y-3">
          {/* Активные директивы проекта */}
          {directives.length > 0 && (
            <div className="space-y-2">
              <div className="mono text-[10px] tracking-widest" style={{color:'#4a6780'}}>АКТИВНЫЕ ДИРЕКТИВЫ ПРОЕКТА</div>
              {directives.map(d => (
                <div key={d.id} className="flex items-start gap-2 p-2 rounded"
                     style={{background:'rgba(6,182,212,.06)', border:'1px dashed rgba(6,182,212,.15)'}}>
                  <span className="mono text-[10px] flex-shrink-0 mt-0.5" style={{color: priorityColor[d.priority]||'#34D399'}}>
                    [{d.priority}]
                  </span>
                  <span className="text-xs flex-1" style={{color:'#d1fae5'}}>{d.text}</span>
                  <button className="btn xs ghost flex-shrink-0" style={{fontSize:'10px', padding:'1px 5px'}}
                    onClick={() => dismiss(d.id)} title="Отклонить директиву">✕</button>
                </div>
              ))}
            </div>
          )}
          {/* Ввод новой директивы */}
          <div>
            <div className="mono text-[10px] tracking-widest mb-2" style={{color:'#4a6780'}}>НОВАЯ ПРАВКА / НАПРАВЛЕНИЕ</div>
            <textarea
              value={text}
              onChange={e => setText(e.target.value)}
              placeholder="Напиши куда двигаться дальше, что изменить, на что обратить внимание..."
              rows={3}
              style={{
                width:'100%', resize:'vertical', fontSize:'12px', padding:'8px',
                background:'rgba(3,6,14,.8)', border:'1px solid rgba(34,211,238,.2)',
                borderRadius:'4px', color:'#d1fae5', outline:'none', fontFamily:'monospace',
              }}
            />
            <div className="flex items-center gap-2 mt-2 flex-wrap">
              <select value={priority} onChange={e=>setPriority(e.target.value)}
                style={{fontSize:'11px', padding:'3px 6px', background:'rgba(3,6,14,.9)',
                        border:'1px solid rgba(34,211,238,.2)', color:'#7ba3bd', borderRadius:'3px'}}>
                <option value="nudge">подсказка</option>
                <option value="steer">направление</option>
                <option value="hard_stop">жёсткое требование</option>
              </select>
              <button className="btn sm" disabled={busy || !text.trim()}
                onClick={() => send(false)}
                title="Отправить директиву - Helm учтёт на следующей итерации">
                ↗ отправить
              </button>
              <button className="btn sm danger" disabled={busy || !text.trim()}
                onClick={() => send(true)}
                title="Поставить на паузу и отправить правку">
                ⏸ пауза + правка
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ──────────────────────────────────────────────────────────
//  VersionsPanel - git log прямо из папки проекта.
//  Показывает последние N коммитов + кнопку «открыть папку».
//  Отличается от panel коммитов из БД тем, что видит ручные правки
//  и rebase - читаем реальный git log.
// ──────────────────────────────────────────────────────────
function VersionsPanel({ pid, project }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.get(`/projects/${pid}/git-log?limit=15`);
      setData(r);
      setErr(r && r.ok === false ? (r.error || '') : '');
    } catch(e) {
      setErr(e.message || String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [pid]);

  const openFolder = async () => {
    try {
      const r = await api.post(`/projects/${pid}/open-folder`, {});
      if (r && r.ok) toast('папка проекта открыта');
      else toast('не удалось открыть: ' + (r.error || ''), 'warn');
    } catch(e) { toast('ошибка: ' + e.message, 'danger'); }
  };

  const commits = (data && data.commits) || [];
  const hasRepo = data && data.ok;

  return (
    <div className="panel">
      <div className="panel-head">
        <div className="display text-sm tracking-widest neon-teal">::VERSIONS</div>
        <div className="flex items-center gap-2">
          {hasRepo && data.branch && (
            <span className="chip" style={{borderColor:'rgba(134,239,172,.5)', color:'#86efac'}}>⎇ {data.branch}</span>
          )}
          <span className="chip">{commits.length}</span>
          <button className="btn xs" onClick={load} disabled={loading} title="Обновить">↻</button>
          <button className="btn xs" onClick={openFolder} title="Открыть папку проекта">📁</button>
        </div>
      </div>
      <div className="p-4 mono text-xs max-h-[40vh] overflow-auto">
        {loading && <div style={{color:'#4a6780'}}>&gt; читаю git log...</div>}
        {!loading && err && (
          <div style={{color:'#7ba3bd'}}>
            <div className="mb-1">{err}</div>
            {project?.path && (
              <div style={{color:'#4a6780', fontSize:'10px'}}>
                путь: {project.path}
              </div>
            )}
          </div>
        )}
        {!loading && !err && commits.length === 0 && (
          <div className="text-center py-4" style={{color:'#4a6780'}}>&gt; коммитов нет</div>
        )}
        {!loading && commits.map((c) => (
          <div key={c.sha} className="grid grid-cols-[70px_100px_1fr] gap-3 py-1 border-b"
               style={{borderColor:'rgba(6,182,212,.05)'}}>
            <span className="neon-yellow truncate" title={c.sha}>{c.short}</span>
            <span style={{color:'#7ba3bd'}} title={new Date(c.ts*1000).toLocaleString('ru-RU')}>
              {c.ts ? new Date(c.ts*1000).toLocaleString('ru-RU', {month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit'}) : '-'}
            </span>
            <span className="truncate" title={c.message} style={{color:'#d1fae5'}}>
              {c.message}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────
//  DemoPanel - показывает demo артефакт проекта (mp4/gif/html/png), если есть.
//  Авто-генерация demo идёт отдельным шагом - здесь только preview существующего.
// ─────────────────────────────────────────────────────────────────────────
function DemoPanel({ pid }) {
  const [info, setInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [collapsed, setCollapsed] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.get(`/projects/${pid}/demo`);
      setInfo(r);
    } catch (e) {
      setInfo({ exists: false, error: e.message });
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { load(); }, [pid]);

  const exists = info && info.exists;
  const kind = info?.kind || '';
  const url = info?.url || '';

  return (
    <div className="panel">
      <div className="panel-head" style={{cursor:'pointer'}} onClick={()=>setCollapsed(v=>!v)}>
        <div className="display text-sm tracking-widest neon-teal">::DEMO</div>
        <div className="flex items-center gap-2">
          {exists && <span className="chip" style={{color:'#86efac', borderColor:'rgba(134,239,172,.5)'}}>✓ {kind}</span>}
          {!exists && !loading && <span className="chip" style={{color:'#7ba3bd'}}>нет demo</span>}
          <button className="btn xs ghost" onClick={(e)=>{e.stopPropagation(); load();}} title="Обновить">↻</button>
          <span style={{color:'#4a6780'}}>{collapsed?'▸':'▾'}</span>
        </div>
      </div>
      {!collapsed && (
        <div className="p-4 mono text-xs">
          {loading && <div style={{color:'#4a6780'}}>&gt; ищу demo артефакт...</div>}
          {!loading && !exists && (
            <div style={{color:'#7ba3bd'}}>
              <div className="mb-2">В папке проекта пока нет файла demo.</div>
              <div style={{color:'#4a6780', fontSize:'11px'}}>
                Положи в корень проекта один из файлов:
                <br/>{(info?.candidates || []).join(', ')}
                <br/>(в будущем тут будет автогенерация - кнопка "🎬 Сгенерить")
              </div>
            </div>
          )}
          {!loading && exists && (
            <div>
              <div className="mb-2" style={{color:'#86efac'}}>
                {info.rel} · {Math.round((info.size||0)/1024)} KB
              </div>
              {(kind === 'mp4' || kind === 'webm') && (
                <video src={url} controls style={{maxWidth:'100%', maxHeight:'420px', background:'#000'}}/>
              )}
              {(kind === 'gif' || kind === 'png' || kind === 'jpg' || kind === 'jpeg') && (
                <img src={url} alt="demo" style={{maxWidth:'100%', maxHeight:'420px', display:'block'}}/>
              )}
              {kind === 'html' && (
                <iframe src={url} style={{width:'100%', height:'420px', border:'1px solid rgba(6,182,212,.2)', background:'#fff'}}/>
              )}
              {!['mp4','webm','gif','png','jpg','jpeg','html'].includes(kind) && (
                <a href={url} target="_blank" rel="noopener noreferrer" style={{color:'#34D399'}}>
                  открыть demo ({kind})
                </a>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}


// ─────────────────────────────────────────────────────────────────────────
//  ReviewsPanel - issue-tracker правок прямо в карточке проекта.
//  Кнопки на каждой правке: 🤖 Поручить Claude / ✅ Применить / ❌ Откатить /
//  ✏ Запросить изменения. Diff показывается inline.
// ─────────────────────────────────────────────────────────────────────────
const REVIEW_STATUS_COLOR = {
  open:            { fg: '#7ba3bd', bg: 'rgba(123,163,189,.08)', label: 'открыта' },
  in_progress:     { fg: '#fde047', bg: 'rgba(253,224,71,.10)',  label: '🤖 Claude работает' },
  awaiting_review: { fg: '#34D399', bg: 'rgba(34,211,238,.10)',  label: 'ждёт ревью' },
  applied:         { fg: '#86efac', bg: 'rgba(134,239,172,.10)', label: '✅ применено' },
  rejected:        { fg: '#a3a3a3', bg: 'rgba(163,163,163,.08)', label: '✕ отклонено' },
  failed:          { fg: '#ff7a90', bg: 'rgba(255,122,144,.10)', label: '⚠ ошибка' },
};

function ReviewDiffViewer({ diff }) {
  if (!diff) return <div style={{color:'#4a6780', fontSize:'11px'}}>diff пустой</div>;
  const lines = diff.split('\n');
  const colorFor = (line) => {
    if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('===')) return '#fde047';
    if (line.startsWith('@@'))  return '#34D399';
    if (line.startsWith('+'))   return '#86efac';
    if (line.startsWith('-'))   return '#ff7a90';
    return '#7ba3bd';
  };
  return (
    <pre className="mono text-[11px] p-2 overflow-auto"
         style={{background:'rgba(3,6,14,.85)', maxHeight:'400px', border:'1px dashed rgba(6,182,212,.2)'}}>
      {lines.slice(0, 800).map((ln, i) => (
        <div key={i} style={{color: colorFor(ln), whiteSpace:'pre'}}>{ln || ' '}</div>
      ))}
      {lines.length > 800 && <div style={{color:'#4a6780'}}>... +{lines.length-800} строк</div>}
    </pre>
  );
}

function ReviewItem({ review, onChanged }) {
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [extraOpen, setExtraOpen] = useState(false);
  const [extraText, setExtraText] = useState('');
  const [detail, setDetail] = useState(null);

  const sty = REVIEW_STATUS_COLOR[review.status] || REVIEW_STATUS_COLOR.open;

  const fetchDetail = async () => {
    try {
      const r = await api.get(`/reviews/${review.id}`);
      setDetail(r);
    } catch (e) { /* ignore */ }
  };

  // когда открыли - подтянуть diff/log
  useEffect(() => { if (expanded) fetchDetail(); }, [expanded, review.updated_at]);

  // pollить пока in_progress
  useEffect(() => {
    if (!expanded) return;
    if (review.status !== 'in_progress' && !review.is_running) return;
    const t = setInterval(fetchDetail, 3000);
    return () => clearInterval(t);
  }, [expanded, review.status, review.is_running]);

  const runClaude = async (extra = '') => {
    setBusy(true);
    try {
      await api.post(`/reviews/${review.id}/run-claude`, { extra_instruction: extra });
      toast('🤖 Claude взялся за правку');
      setExtraOpen(false); setExtraText('');
      onChanged && onChanged();
      setExpanded(true);
    } catch (e) { toast('не запустилось: ' + e.message, 'danger'); }
    finally { setBusy(false); }
  };

  const applyReview = async () => {
    if (!confirm('Применить diff (git commit)?')) return;
    setBusy(true);
    try {
      const r = await api.post(`/reviews/${review.id}/apply`, {});
      if (r.ok) toast('✅ применено' + (r.commit_sha ? ' · ' + r.commit_sha : ''));
      else toast('не применилось: ' + (r.error || ''), 'danger');
      onChanged && onChanged();
    } catch (e) { toast('ошибка: ' + e.message, 'danger'); }
    finally { setBusy(false); }
  };

  const rejectReview = async () => {
    if (!confirm('Откатить все изменения (git checkout + clean)?')) return;
    setBusy(true);
    try {
      const r = await api.post(`/reviews/${review.id}/reject`, {});
      if (r.ok) toast('✕ откачено', 'warn');
      else toast('не откатилось: ' + (r.error || ''), 'danger');
      onChanged && onChanged();
    } catch (e) { toast('ошибка: ' + e.message, 'danger'); }
    finally { setBusy(false); }
  };

  const removeReview = async () => {
    if (!confirm(`Удалить правку #${review.id}?`)) return;
    try {
      await api.del(`/reviews/${review.id}`);
      toast('правка удалена', 'warn');
      onChanged && onChanged();
    } catch (e) { toast('не удалось: ' + e.message, 'danger'); }
  };

  const cancelRun = async () => {
    try {
      await api.post(`/reviews/${review.id}/cancel`, {});
      toast('запуск отменён', 'warn');
      onChanged && onChanged();
    } catch {}
  };

  return (
    <div className="rounded p-3" style={{background: sty.bg, border:`1px solid ${sty.fg}33`}}>
      <div className="flex items-start gap-2">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="mono text-[10px]" style={{color:'#4a6780'}}>#{review.id}</span>
            <span className="chip" style={{color: sty.fg, borderColor: `${sty.fg}66`}}>{sty.label}</span>
            {review.title && <span style={{color:'#d1fae5', fontWeight:600}}>{review.title}</span>}
            {review.commit_sha && (
              <span className="mono text-[10px]" style={{color:'#86efac'}}>⎇ {review.commit_sha}</span>
            )}
            {review.cost_usd > 0 && (
              <span className="mono text-[10px]" style={{color:'#7ba3bd'}}>${review.cost_usd.toFixed(4)}</span>
            )}
          </div>
          <div className="mono text-[12px] mt-1" style={{color:'#d1fae5', whiteSpace:'pre-wrap'}}>
            {review.body}
          </div>
          {review.error && (
            <div className="mono text-[11px] mt-2" style={{color:'#ff7a90'}}>⚠ {review.error}</div>
          )}
        </div>
        <div className="flex flex-col gap-1 items-end">
          <button className="btn xs ghost" onClick={()=>setExpanded(v=>!v)}>
            {expanded ? '▴' : '▾'} {expanded ? 'свернуть' : 'детали'}
          </button>
          {(review.status === 'open' || review.status === 'rejected') && !review.is_running && (
            <button className="btn xs primary" disabled={busy} onClick={()=>runClaude('')}>
              🤖 Claude
            </button>
          )}
          {review.is_running || review.status === 'in_progress' ? (
            <button className="btn xs danger" onClick={cancelRun}>■ стоп</button>
          ) : null}
          {review.status === 'awaiting_review' && (
            <>
              <button className="btn xs ok" disabled={busy} onClick={applyReview}>✅ применить</button>
              <button className="btn xs danger" disabled={busy} onClick={rejectReview}>❌ откатить</button>
              <button className="btn xs" disabled={busy} onClick={()=>setExtraOpen(v=>!v)}>✏ изменить запрос</button>
            </>
          )}
          {review.status === 'failed' && (
            <button className="btn xs primary" disabled={busy} onClick={()=>runClaude('')}>↻ retry</button>
          )}
          {!review.is_running && (review.status==='open' || review.status==='rejected' || review.status==='applied' || review.status==='failed') && (
            <button className="btn xs ghost" style={{color:'#ff7a90'}} onClick={removeReview}>✕</button>
          )}
        </div>
      </div>

      {extraOpen && (
        <div className="mt-2 p-2 rounded" style={{background:'rgba(34,211,238,.05)', border:'1px dashed rgba(34,211,238,.3)'}}>
          <textarea
            value={extraText}
            onChange={e=>setExtraText(e.target.value)}
            placeholder="что нужно поправить в работе Claude (например: 'добавь обработку ошибок' / 'верни старый дизайн')"
            rows={3}
            className="w-full mono text-[12px] p-2"
            style={{background:'#070d18', border:'1px solid rgba(34,211,238,.3)', color:'#d1fae5'}}
          />
          <div className="flex gap-2 mt-1">
            <button className="btn xs primary" disabled={busy || !extraText.trim()}
                    onClick={()=>runClaude(extraText.trim())}>🤖 запустить с уточнением</button>
            <button className="btn xs ghost" onClick={()=>{setExtraOpen(false); setExtraText('');}}>отмена</button>
          </div>
        </div>
      )}

      {expanded && (
        <div className="mt-3 space-y-2">
          {(detail?.diff || review.diff_lines>0) && (
            <div>
              <div className="text-[10px] tracking-widest mb-1" style={{color:'#4a6780'}}>::DIFF</div>
              <ReviewDiffViewer diff={detail?.diff || ''}/>
            </div>
          )}
          {detail?.log_tail && (
            <details>
              <summary className="text-[10px] tracking-widest cursor-pointer" style={{color:'#4a6780'}}>
                ::CLAUDE LOG (хвост)
              </summary>
              <pre className="mono text-[10px] p-2 mt-1 overflow-auto"
                   style={{background:'rgba(3,6,14,.85)', maxHeight:'300px', color:'#7ba3bd', whiteSpace:'pre-wrap'}}>
                {detail.log_tail}
              </pre>
            </details>
          )}
        </div>
      )}
    </div>
  );
}

function ReviewsPanel({ pid }) {
  const [reviews, setReviews] = useState([]);
  const [loading, setLoading] = useState(false);
  const [adding, setAdding] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newBody, setNewBody] = useState('');
  const [autoRun, setAutoRun] = useState(false);
  const [filter, setFilter] = useState('all');
  const [collapsed, setCollapsed] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.get(`/projects/${pid}/reviews?limit=200`);
      setReviews(Array.isArray(r) ? r : []);
    } catch (e) { toast('не загрузились правки: ' + e.message, 'danger'); }
    finally { setLoading(false); }
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [pid]);

  const create = async () => {
    if (!newBody.trim()) { toast('введи текст правки', 'warn'); return; }
    try {
      await api.post(`/projects/${pid}/reviews`, {
        title: newTitle.trim(),
        body: newBody.trim(),
        auto_run: autoRun,
      });
      toast('+ правка добавлена' + (autoRun ? ' · 🤖 Claude взялся' : ''));
      setNewTitle(''); setNewBody(''); setAutoRun(false); setAdding(false);
      load();
    } catch (e) { toast('не добавилось: ' + e.message, 'danger'); }
  };

  const filtered = filter === 'all'
    ? reviews
    : reviews.filter(r => r.status === filter);

  const stats = useMemo(() => {
    const s = { open:0, in_progress:0, awaiting_review:0, applied:0, rejected:0, failed:0 };
    reviews.forEach(r => { if (s[r.status] !== undefined) s[r.status]++; });
    return s;
  }, [reviews]);

  return (
    <div className="panel">
      <div className="panel-head" style={{cursor:'pointer'}} onClick={()=>setCollapsed(v=>!v)}>
        <div className="display text-sm tracking-widest neon-teal">::ПРАВКИ / REVIEWS</div>
        <div className="flex items-center gap-2 flex-wrap">
          {stats.in_progress > 0 && <span className="chip" style={{color:'#fde047', borderColor:'rgba(253,224,71,.5)'}}>🤖 {stats.in_progress}</span>}
          {stats.awaiting_review > 0 && <span className="chip" style={{color:'#34D399', borderColor:'rgba(34,211,238,.5)'}}>⏳ {stats.awaiting_review}</span>}
          {stats.failed > 0 && <span className="chip" style={{color:'#ff7a90', borderColor:'rgba(255,122,144,.5)'}}>⚠ {stats.failed}</span>}
          <span className="chip">{reviews.length}</span>
          <button className="btn xs ghost" onClick={(e)=>{e.stopPropagation(); load();}}>↻</button>
          <button className="btn xs primary" onClick={(e)=>{e.stopPropagation(); setAdding(v=>!v); setCollapsed(false);}}>
            {adding ? '✕' : '+ правка'}
          </button>
          <span style={{color:'#4a6780'}}>{collapsed?'▸':'▾'}</span>
        </div>
      </div>
      {!collapsed && (
        <div className="p-4 space-y-3">
          {adding && (
            <div className="rounded p-3" style={{background:'rgba(34,211,238,.05)', border:'1px dashed rgba(34,211,238,.4)'}}>
              <input
                type="text" value={newTitle} onChange={e=>setNewTitle(e.target.value)}
                placeholder="заголовок (опц.)"
                className="w-full mono text-[12px] p-2 mb-2"
                style={{background:'#070d18', border:'1px solid rgba(34,211,238,.3)', color:'#d1fae5'}}
              />
              <textarea
                value={newBody} onChange={e=>setNewBody(e.target.value)}
                placeholder="что не так / что поправить (можно многострочно, конкретные имена файлов и строк помогают Claude)"
                rows={4}
                className="w-full mono text-[12px] p-2"
                style={{background:'#070d18', border:'1px solid rgba(34,211,238,.3)', color:'#d1fae5'}}
              />
              <div className="flex items-center gap-3 mt-2">
                <label className="text-[11px] flex items-center gap-1" style={{color:'#7ba3bd'}}>
                  <input type="checkbox" checked={autoRun} onChange={e=>setAutoRun(e.target.checked)} style={{accentColor:'#34D399'}}/>
                  сразу запустить Claude
                </label>
                <button className="btn xs primary" onClick={create}>добавить</button>
                <button className="btn xs ghost" onClick={()=>{setAdding(false); setNewTitle(''); setNewBody('');}}>отмена</button>
              </div>
            </div>
          )}

          {reviews.length > 0 && (
            <div className="flex gap-1 flex-wrap text-[10px]">
              {[
                ['all', `все (${reviews.length})`],
                ['open', `открытые (${stats.open})`],
                ['in_progress', `🤖 (${stats.in_progress})`],
                ['awaiting_review', `⏳ ждут (${stats.awaiting_review})`],
                ['applied', `✅ (${stats.applied})`],
                ['failed', `⚠ (${stats.failed})`],
              ].map(([k, label]) => (
                <button key={k}
                        className={'btn xs ' + (filter === k ? 'primary' : 'ghost')}
                        onClick={()=>setFilter(k)}>{label}</button>
              ))}
            </div>
          )}

          {loading && reviews.length === 0 && <div className="text-[12px]" style={{color:'#4a6780'}}>&gt; загружаю...</div>}
          {!loading && reviews.length === 0 && (
            <div className="text-center py-6" style={{color:'#4a6780'}}>
              <div className="text-[12px] mb-2">правок ещё нет</div>
              <div className="text-[10px]">Жми «+ правка» чтобы создать первую. Claude может её исполнить.</div>
            </div>
          )}
          {filtered.map(r => (
            <ReviewItem key={r.id} review={r} onChanged={load}/>
          ))}
        </div>
      )}
    </div>
  );
}


function ProjectView({ project, onBack }) {
  const [detail, setDetail] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [events, setEvents] = useState([]);
  const [workers, setWorkers] = useState(null);
  const [busy, setBusy] = useState(false);
  const [recap, setRecap] = useState('');
  const [recapLoading, setRecapLoading] = useState(false);
  const [launching, setLaunching] = useState(false);
  const [openedTaskId, setOpenedTaskId] = useState(null);
  const [radial, setRadial] = useState(null); // {x,y,task}
  const seenIdsRef = useRef(new Set());
  const [buildIds, setBuildIds] = useState(() => new Set());
  useEffect(() => {
    const newly = [];
    (tasks||[]).forEach(t => { if (!seenIdsRef.current.has(t.id)) { seenIdsRef.current.add(t.id); newly.push(t.id); } });
    if (newly.length) {
      setBuildIds(x => { const nx = new Set(x); newly.forEach(id => nx.add(id)); return nx; });
      setTimeout(() => {
        setBuildIds(x => { const nx = new Set(x); newly.forEach(id => nx.delete(id)); return nx; });
      }, 1500);
    }
  }, [tasks]);
  const pid = project.id;
  const [showImprove, setShowImprove] = useState(false);
  const [hideDone, setHideDone] = useState(() => localStorage.getItem('helm_hide_done')==='1');
  const [editTask, setEditTask] = useState(null);       // задача открытая в редакторе
  const [liveTask, setLiveTask] = useState(null);       // задача чей лог показываем
  const [showReview, setShowReview] = useState(true);   // показывать ли review digest
  const [showSessionReport, setShowSessionReport] = useState(false);
  const [showIngest, setShowIngest] = useState(false);
  const [paused, setPaused] = useState(false);
  const [ctrlBusy, setCtrlBusy] = useState(false);
  const [milestoneSeen, setMilestoneSeen] = useState(() => {
    try { return parseInt(localStorage.getItem(`helm_milestone_seen_${project.id}`) || '0', 10); } catch { return 0; }
  });
  const [showAdd, setShowAdd] = useState(null);         // inline add: title of lane
  const [inlineEdit, setInlineEdit] = useState(null);  // {id, value}
  const [selected, setSelected] = useState(new Set()); // bulk selection
  const [splitView, setSplitView] = useState(false);
  const [viewMode, setViewMode] = useState('kanban');  // 'kanban' | 'timeline'
  const [focusMode, setFocusMode] = useState(false);
  // Smart pause rules from localStorage
  const [pauseOnFail, setPauseOnFail] = useState(() => {
    try { const s = JSON.parse(localStorage.getItem(`helm_smart_pause_${pid}`) || '{}'); return !!s.pauseOnFail; } catch { return false; }
  });
  const [pauseOnLong, setPauseOnLong] = useState(() => {
    try { const s = JSON.parse(localStorage.getItem(`helm_smart_pause_${pid}`) || '{}'); return !!s.pauseOnLong; } catch { return false; }
  });
  useEffect(() => {
    try { localStorage.setItem(`helm_smart_pause_${pid}`, JSON.stringify({ pauseOnFail, pauseOnLong })); } catch {}
  }, [pauseOnFail, pauseOnLong, pid]);
  useEffect(() => { localStorage.setItem('helm_hide_done', hideDone ? '1' : '0'); }, [hideDone]);
  const limit = (detail?.parallel_limit ?? project.parallel_limit ?? 1);
  const load = () => {
    api.get(`/projects/${pid}`).then(setDetail).catch(()=>{});
    api.get(`/tasks?project_id=${pid}`).then(r => setTasks(r || [])).catch(()=>{});
    api.get(`/events?project_id=${pid}&limit=60`).then(r => setEvents((r || []).map(normEvent))).catch(()=>{});
    api.get(`/workers`).then(setWorkers).catch(()=>{});
    api.get('/health').then(h => setPaused(!!h.paused)).catch(()=>{});
  };
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [pid]);

  const loadRecap = useCallback(async () => {
    setRecapLoading(true);
    try {
      const r = await api.get(`/projects/${pid}/recap`);
      setRecap(r.recap || '');
    } catch { setRecap('Не удалось загрузить рекап'); }
    finally { setRecapLoading(false); }
  }, [pid]);
  useEffect(() => { loadRecap(); }, [loadRecap]);

  const actPause = async () => {
    setCtrlBusy(true);
    try { await api.post('/control/pause', { reason: 'ручная пауза' }); setPaused(true); toast('⏸ пауза'); }
    catch(e) { toast('ошибка: '+e.message,'danger'); }
    finally { setCtrlBusy(false); }
  };
  const actResume = async () => {
    setCtrlBusy(true);
    try { await api.post('/control/resume', {}); setPaused(false); toast('▶ возобновлено'); load(); }
    catch(e) { toast('ошибка: '+e.message,'danger'); }
    finally { setCtrlBusy(false); }
  };

  const actStart = async () => {
    setBusy(true);
    try {
      // Queue any backlog items so the embedded pool picks them up.
      await api.post(`/projects/${pid}/queue-backlog`);
      toast('задачи поставлены в очередь · пул возьмёт автоматически');
      load();
    } catch(e){ toast('ошибка: '+e.message,'danger'); }
    finally{ setBusy(false); }
  };
  const actBootstrap = async () => { setBusy(true); try { await api.post(`/projects/${pid}/bootstrap`); toast('проект проинициализирован'); load(); } catch(e){toast('ошибка: '+e.message,'danger');} finally{setBusy(false);} };
  const actSyncTemplate = async () => { setBusy(true); try { await api.post(`/projects/${pid}/sync-template`); toast('шаблон синхронизирован'); load(); } catch(e){toast('ошибка: '+e.message,'danger');} finally{setBusy(false);} };
  const actQueueBacklog = async () => { setBusy(true); try { await api.post(`/projects/${pid}/queue-backlog`); toast('backlog поставлен в очередь'); load(); } catch(e){toast('ошибка: '+e.message,'danger');} finally{setBusy(false);} };
  const setParallelLimit = async (n) => {
    setBusy(true);
    try {
      await api.patch(`/projects/${pid}`, { parallel_limit: Math.max(1, Math.min(8, n|0)) });
      toast(`parallel limit = ${n}`);
      load();
    } catch(e){ toast('ошибка: '+e.message,'danger'); }
    finally{ setBusy(false); }
  };
  const workersForProject = (workers?.workers || []).filter(w => w.project_id === pid && w.status === 'busy');
  const byStatus = useMemo(() => {
    // БД: backlog|queued|in_progress|done|failed|blocked
    // UI-колонки: backlog|queued|running|done|blocked|failed
    const buckets = { backlog: [], queued: [], running: [], done: [], blocked: [], failed: [] };
    (tasks || []).forEach(t => {
      const raw = t.status || 'backlog';
      const k = raw === 'in_progress' ? 'running' : raw;
      (buckets[k] ?? (buckets[k] = [])).push(t);
    });
    return buckets;
  }, [tasks]);
  const cancelTask = async (t, e) => {
    e.stopPropagation();
    if (!confirm(`Остановить задачу #${t.id} «${t.title}»?`)) return;
    try {
      await api.post(`/tasks/${t.id}/cancel`);
      toast('задача остановлена, возвращена в очередь', 'warn');
      if (liveTask?.id === t.id) setLiveTask(null);
      load();
    } catch(err) { toast('не удалось: ' + err.message, 'danger'); }
  };

  const createTask = async (title, laneName) => {
    const status = laneName === 'BACKLOG' ? 'backlog' : laneName === 'QUEUED' ? 'queued' : 'backlog';
    try {
      await api.post('/tasks', { project_id: pid, title, status });
      toast('задача создана');
      load();
    } catch(e) { toast('ошибка: '+e.message, 'danger'); }
  };

  const bulkAction = async (status) => {
    const ids = [...selected];
    await Promise.all(ids.map(id => api.patch('/tasks/'+id, { status }).catch(()=>{})));
    toast(`${ids.length} задач → ${status}`);
    setSelected(new Set());
    load();
  };

  const bulkDelete = async () => {
    const ids = [...selected];
    if (!confirm(`Удалить ${ids.length} задач?`)) return;
    await Promise.all(ids.map(id => api.del('/tasks/'+id).catch(()=>{})));
    toast(`${ids.length} задач удалено`, 'warn');
    setSelected(new Set());
    load();
  };

  const runningTasks = (tasks||[]).filter(t => t.status === 'in_progress');

  // Ctrl+N → быстрое добавление задачи в backlog
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey||e.metaKey) && e.key === 'n') {
        e.preventDefault();
        setShowAdd('BACKLOG');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const PRIO_COLOR = ['#ff4d6d','#fde047','#34D399','#7ba3bd'];
  const todayStart = new Date(); todayStart.setHours(0,0,0,0);
  const todayTs = todayStart.getTime() / 1000;

  // Drag-and-drop state
  const dragTaskRef = useRef(null);
  const [dragOver, setDragOver] = useState(null); // lane title being hovered

  const LANE_STATUS = { 'BACKLOG':'backlog','QUEUED':'queued','RUNNING':'in_progress','DONE':'done','BLOCKED':'blocked','FAILED':'failed' };

  const onDragStart = (t) => { dragTaskRef.current = t; };
  const onDropLane = async (laneTitle) => {
    const t = dragTaskRef.current;
    if (!t) return;
    const newStatus = LANE_STATUS[laneTitle];
    if (!newStatus || newStatus === t.status) { setDragOver(null); return; }
    try { await api.patch('/tasks/'+t.id, { status: newStatus }); load(); toast(`→ ${laneTitle.toLowerCase()}`); }
    catch(e) { toast('ошибка: '+e.message,'danger'); }
    setDragOver(null);
    dragTaskRef.current = null;
  };

  const [nowTick, setNowTick] = useState(()=>Date.now()/1000);
  useEffect(()=>{ const iv=setInterval(()=>setNowTick(Date.now()/1000),5000); return()=>clearInterval(iv); },[]);

  const lane = (title, items, color) => {
    // Для колонки DONE - разбить на сегодня и раньше
    let doneToday = [], doneOld = [];
    if (title === 'DONE') {
      doneToday = items.filter(t => (t.completed_at || t.updated_at || 0) >= todayTs);
      doneOld   = items.filter(t => (t.completed_at || t.updated_at || 0) < todayTs);
      items = doneToday; // в колонке показываем только свежие
    }
    const isDragTarget = dragOver === title;
    return (
    <div className="panel flex-1 min-w-[200px]"
         style={{outline: isDragTarget ? '2px solid rgba(253,224,71,.6)' : undefined, transition:'outline .1s'}}
         onDragOver={e=>{e.preventDefault(); setDragOver(title);}}
         onDragLeave={()=>setDragOver(null)}
         onDrop={()=>onDropLane(title)}>
      <div className="lane-head" style={{ color }}>
        <span>{title}</span>
        <div className="flex items-center gap-1">
          {title==='DONE' && doneOld.length>0 && (
            <span className="mono text-[9px]" style={{color:'#4a6780'}}>+{doneOld.length} ран.</span>
          )}
          <span className="chip">{items.length}</span>
        </div>
      </div>
      <div className="p-2 space-y-2 max-h-[40vh] overflow-auto">
        {items.length === 0 && <div className="mono text-[11px] py-4 text-center" style={{color: isDragTarget?color:'#4a6780'}}>
          {isDragTarget ? '↓ отпусти здесь' : '> empty'}
        </div>}
        {items.map(t => {
          const hasSummary = !!(t.summary || t.changed_files);
          const expanded = openedTaskId === t.id;
          let files = [];
          try { files = t.changed_files ? JSON.parse(t.changed_files) : []; } catch {}
          const isRunning = t.status === 'in_progress';
          const isLive = liveTask?.id === t.id;
          const isFailed = t.status === 'failed';
          const prio = t.priority ?? 2;
          const prioColor = PRIO_COLOR[Math.min(prio, 3)];
          const elapsedSec = isRunning && t.started_at ? Math.round(nowTick - t.started_at) : 0;
          const elapsedStr = elapsedSec > 60 ? `${Math.floor(elapsedSec/60)}м ${elapsedSec%60}с` : elapsedSec > 0 ? `${elapsedSec}с` : null;
          return (
            <div key={t.id}>
              <div className={'task-card group' + (buildIds.has(t.id) ? ' pixel-build' : '')}
                   draggable
                   onDragStart={()=>onDragStart(t)}
                   onDragEnd={()=>{dragTaskRef.current=null; setDragOver(null);}}
                   style={{cursor:'grab', background: expanded ? 'rgba(6,182,212,.12)' : isLive ? 'rgba(34,211,238,.06)' : isFailed ? 'rgba(255,77,109,.04)' : undefined}}
                   onClick={() => { if (hasSummary) setOpenedTaskId(expanded ? null : t.id); }}
                   onContextMenu={(e) => { e.preventDefault(); setRadial({ x: e.clientX, y: e.clientY, task: t }); }}>
                <div className="text-xs flex items-center gap-2">
                  <input type="checkbox" checked={selected.has(t.id)}
                    onChange={e=>{e.stopPropagation(); setSelected(prev=>{const n=new Set(prev); e.target.checked?n.add(t.id):n.delete(t.id); return n;})}}
                    onClick={e=>e.stopPropagation()}
                    style={{accentColor:'#34D399', flexShrink:0, opacity: selected.size>0?1:0, transition:'opacity .15s'}}
                    className="group-hover:opacity-100"
                  />
                  {isRunning && <span className="dot live radar"/>}
                  {/* Приоритет */}
                  <span className="mono text-[9px] flex-shrink-0 font-bold" style={{color:prioColor}}>P{prio}</span>
                  {inlineEdit?.id === t.id ? (
                    <input autoFocus value={inlineEdit.value}
                      onChange={e=>setInlineEdit({...inlineEdit, value:e.target.value})}
                      onKeyDown={async e => {
                        if (e.key==='Enter') { await api.patch(`/tasks/${t.id}`, {title: inlineEdit.value}); setInlineEdit(null); load(); }
                        if (e.key==='Escape') setInlineEdit(null);
                      }}
                      onBlur={()=>setInlineEdit(null)}
                      style={{fontSize:'12px', background:'transparent', border:'none', borderBottom:'1px solid #34D399', color:'#d1fae5', flex:1, outline:'none'}}
                      onClick={e=>e.stopPropagation()}
                    />
                  ) : (
                    <span className="flex-1 truncate" onDoubleClick={e=>{e.stopPropagation(); setInlineEdit({id:t.id, value:t.title||''});}}>{t.title || `task #${t.id}`}</span>
                  )}
                  <span className="flex gap-1 opacity-0 group-hover:opacity-100 flex-shrink-0" style={{opacity: isRunning ? 1 : undefined}}>
                    {isRunning && <button className="btn xs danger" style={{padding:'1px 6px', fontSize:'10px'}} onClick={e=>cancelTask(t,e)}>■</button>}
                    {isRunning && <button className="btn xs" style={{padding:'1px 6px', fontSize:'10px', borderColor: isLive?'#34D399':undefined}} onClick={e=>{e.stopPropagation(); setLiveTask(isLive?null:t);}}>{isLive?'▪':'▶'}</button>}
                    <button className="btn xs ghost" style={{padding:'1px 6px', fontSize:'10px'}} onClick={e=>{e.stopPropagation(); setEditTask(t);}}>✏</button>
                  </span>
                </div>
                <div className="mono text-[10px] mt-1 flex items-center gap-2 flex-wrap" style={{color:'#4a6780'}}>
                  <span>#{t.id}</span>
                  {elapsedStr && <span style={{color:'#fde047'}}>⏱ {elapsedStr}</span>}
                  {hasSummary && <span style={{color:'#34D399'}}>{expanded?'▲':'▸'} {files.length?files.length+' файлов':'саммари'}</span>}
                  {isFailed && t.error && <span className="truncate" style={{color:'#ff7a90', maxWidth:'120px'}} title={t.error}>{t.error.split('\n')[0].slice(0,40)}</span>}
                </div>
                {isRunning && <div className="progress-stripe mt-2"/>}
              </div>
              {expanded && hasSummary && (
                <div className="mono text-[11px] p-3 rounded mt-1"
                     style={{background:'rgba(3,6,14,.8)', color:'#c4d5e3', border:'1px dashed rgba(6,182,212,.2)'}}>
                  {files.length > 0 && (
                    <div className="mb-2">
                      <div className="neon-teal text-[10px] tracking-widest mb-1">FILES</div>
                      <div className="flex flex-wrap gap-1">
                        {files.slice(0, 15).map((f, i) => (
                          <span key={i} className="chip" style={{fontSize:'10px', color:'#7ba3bd'}}>{f}</span>
                        ))}
                        {files.length > 15 && <span className="chip" style={{fontSize:'10px'}}>…+{files.length - 15}</span>}
                      </div>
                    </div>
                  )}
                  {t.commit_sha && (
                    <div className="mb-2">
                      <span className="neon-teal text-[10px] tracking-widest">COMMIT </span>
                      <code style={{color:'#c4b5fd'}}>{t.commit_sha}</code>
                      {t.commit_msg && <span style={{color:'#7ba3bd'}}> - {t.commit_msg}</span>}
                    </div>
                  )}
                  {t.summary && (
                    <div style={{whiteSpace:'pre-wrap', lineHeight:1.5}}>{t.summary}</div>
                  )}
                </div>
              )}
            </div>
          );
        })}
        {/* Inline add (A) */}
        {showAdd === title && (
          <div className="mt-1">
            <input autoFocus placeholder="Заголовок задачи..." onKeyDown={e => {
              if (e.key==='Enter' && e.target.value.trim()) {
                createTask(e.target.value.trim(), title); setShowAdd(null);
              }
              if (e.key==='Escape') setShowAdd(null);
            }} onBlur={()=>setShowAdd(null)} style={{fontSize:'12px', padding:'4px 8px'}}/>
          </div>
        )}
        {showAdd !== title && (
          <button className="btn xs ghost w-full mt-1" style={{opacity:.5}} onClick={()=>setShowAdd(title)}>+ добавить</button>
        )}
      </div>
    </div>
  );
  };
  // Milestone banner: показываем когда done пересёк кратное review_every
  const doneCount = byStatus.done.length;
  const reviewEvery = detail?.review_every ?? 10;
  const currentMilestone = doneCount > 0 ? Math.floor(doneCount / reviewEvery) * reviewEvery : 0;
  const showMilestoneBanner = currentMilestone > 0 && currentMilestone > milestoneSeen;

  return (
    <div className="p-6" style={{display:'grid', gridTemplateColumns: showImprove ? 'minmax(0,1fr) 380px' : '1fr', gap:'16px', alignItems:'start'}}>
  
      <div className="space-y-4 min-w-0">

      {/* ── Шапка проекта ── */}
      <div className="panel p-4" style={{border: paused ? '1px solid rgba(253,224,71,.4)' : '1px solid rgba(6,182,212,.15)'}}>
        <div className="flex items-start gap-3 flex-wrap">
          <button className="btn sm" onClick={onBack}>← назад</button>
          <div className="flex-1 min-w-0">
            <div className="display text-xl font-bold tracking-widest neon-teal truncate">::{project.name.toUpperCase()}</div>
            <div className="mono text-[11px] mt-1 flex flex-wrap gap-3" style={{color:'#7ba3bd'}}>
              <span>#{pid}</span>
              <span>режим: <span style={{color: (detail?.run_mode==='review')?'#fde047':'#34D399'}}>{detail?.run_mode || 'autopilot'}</span></span>
              {detail?.run_mode==='review' && <span style={{color:'#fde047'}}>⏸ каждые {reviewEvery} задач</span>}
              <span>усилие: {detail?.effort_mode === 'fixed' ? (detail?.effort_fixed || 'medium') : 'auto'}</span>
              <span className="truncate" style={{maxWidth:'260px'}} title={project.path||''}>{project.path || 'путь не задан'}</span>
            </div>
          </div>
        </div>

        {/* ── Полоса управления ── */}
        <div className="flex items-center gap-2 mt-3 flex-wrap">
          {/* Пауза / Возобновить */}
          {paused ? (
            <button className="btn primary" disabled={ctrlBusy} onClick={actResume}
              style={{background:'rgba(134,239,172,.15)', borderColor:'rgba(134,239,172,.6)', color:'#86efac', fontWeight:'bold'}}>
              ▶ ВОЗОБНОВИТЬ
            </button>
          ) : (
            <button className="btn" disabled={ctrlBusy} onClick={actPause}
              style={{borderColor:'rgba(253,224,71,.5)', color:'#fde047', fontWeight:'bold'}}>
              ⏸ ПАУЗА
            </button>
          )}
          {paused && (
            <span className="chip" style={{borderColor:'rgba(253,224,71,.5)', color:'#fde047', fontSize:'11px'}}>
              <span className="dot" style={{background:'#fde047'}}/>на паузе
            </span>
          )}

          <div style={{width:'1px', height:'20px', background:'rgba(6,182,212,.2)', margin:'0 4px'}}/>

          {/* Запуск */}
          <StartPopover pid={pid} detail={detail} busy={busy} onStart={actStart} onSaved={load}/>

          {/* Отчёт */}
          <button className="btn sm" onClick={()=>setShowSessionReport(true)}
            data-tooltip="Отчёт по последним задачам: что сделано, файлы, коммиты, стоимость">
            📋 отчёт
          </button>

          {/* Загрузить задачу */}
          <button className="btn xs" onClick={()=>setShowIngest(true)}>⚡ загрузить</button>

          {/* Умный запуск */}
          <button
            className="btn sm primary"
            disabled={launching}
            onClick={async () => {
              setLaunching(true);
              try {
                await api.post(`/projects/${pid}/smart-launch`, {});
                toast('Claude CLI запущен в папке проекта', 'info');
              } catch (e) {
                toast('Ошибка запуска: ' + e.message, 'danger');
              } finally { setLaunching(false); }
            }}
          >
            {launching ? <span className="spinner"/> : '▶'}
            {launching ? ' запускаю...' : ' Умный запуск'}
          </button>

          {/* Экспорт в Markdown */}
          <button className="btn sm" title="Скачать отчёт проекта в Markdown"
            onClick={async () => {
              try {
                const [rep, tks] = await Promise.all([
                  api.get(`/projects/${pid}/session-report`),
                  api.get(`/tasks?project_id=${pid}`),
                ]);
                const done = (tks||[]).filter(t=>t.status==='done');
                const failed = (tks||[]).filter(t=>t.status==='failed');
                const lines = [
                  `# Отчёт: ${project.name}`,
                  `> Экспорт ${new Date().toLocaleString('ru-RU')}`,
                  '',
                  `## Статистика`,
                  `- Выполнено задач: ${rep.done_count}`,
                  `- Упало задач: ${rep.failed_count}`,
                  `- Стоимость: $${rep.cost_usd}`,
                  `- Токенов: ${rep.input_tokens} in / ${rep.output_tokens} out`,
                  '',
                  `## Выполненные задачи`,
                  ...done.map(t => `- [x] **${t.title}** (#${t.id})${t.commit_sha?' ['+t.commit_sha.slice(0,7)+']':''}`),
                  '',
                  `## Упавшие задачи`,
                  ...failed.map(t => `- [ ] **${t.title}** (#${t.id}) - ${(t.error||'').split('\n')[0].slice(0,80)}`),
                  '',
                  `## Изменённые файлы`,
                  ...rep.changed_files.map(f => `- \`${f}\``),
                ];
                const blob = new Blob([lines.join('\n')], {type:'text/markdown'});
                const a = document.createElement('a');
                a.href = URL.createObjectURL(blob);
                a.download = `helm-${project.name.replace(/\s+/g,'-')}-report.md`;
                a.click();
                toast('отчёт скачан');
              } catch(e) { toast('ошибка: '+e.message,'danger'); }
            }}>
            ⬇ md
          </button>

          <div style={{width:'1px', height:'20px', background:'rgba(6,182,212,.2)', margin:'0 4px'}}/>

          {/* Parallel limit */}
          <div className="flex items-center gap-1" data-tooltip="Параллельных задач одновременно">
            <span className="mono text-[10px]" style={{color:'#7ba3bd'}}>×</span>
            <button className="btn sm" disabled={busy || limit <= 1} onClick={()=>setParallelLimit(limit - 1)}>−</button>
            <span className="display text-sm neon-yellow w-6 text-center">{limit}</span>
            <button className="btn sm" disabled={busy || limit >= 8} onClick={()=>setParallelLimit(limit + 1)}>+</button>
            <span className="chip" style={{borderColor: workersForProject.length ? 'rgba(253,224,71,.6)' : 'rgba(6,182,212,.2)', color: workersForProject.length ? '#fde047' : '#4a6780'}}>
              {workersForProject.length}/{limit}
            </span>
          </div>

          <div style={{marginLeft:'auto', display:'flex', gap:'6px'}}>
            <button className="btn sm yellow" disabled={busy} onClick={actQueueBacklog} title="Поставить backlog в очередь">queue</button>
            <button className="btn sm" disabled={busy} onClick={actBootstrap} title="Инициализировать проект">bootstrap</button>
            <button
              className={'btn sm ' + (showImprove ? 'primary' : '')}
              onClick={() => setShowImprove(v => !v)}
              title="Авто-улучшения проекта"
              style={{display:'inline-flex',alignItems:'center',gap:'4px'}}
            >
              <Icon path={icons.spark} className="w-3 h-3"/>улучшения
            </button>
          </div>
        </div>
      </div>

      {/* ── Рекап проекта ── */}
      <div className="panel" style={{ padding: '14px 18px' }}>
        <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between', marginBottom:10 }}>
          <div className="mono" style={{ fontSize:11, color:'#34D399', letterSpacing:2 }}>
            ::РЕКАП
          </div>
          <button className="btn sm ghost" onClick={loadRecap} disabled={recapLoading}>
            {recapLoading ? <span className="spinner"/> : '↺ обновить'}
          </button>
        </div>
        <pre className="mono" style={{
          fontSize:11, color:'#7ba3bd', whiteSpace:'pre-wrap',
          maxHeight:200, overflowY:'auto', margin:0,
        }}>
          {recapLoading ? '> загружаю...' : (recap || '> нет данных')}
        </pre>
      </div>

      {project.vision && (
        <div className="panel p-4">
          <div className="display text-xs tracking-widest neon-yellow mb-2">VISION</div>
          <div className="text-sm whitespace-pre-wrap" style={{color:'#d1fae5'}}>{project.vision}</div>
        </div>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="panel p-3 clip-cyber">
          <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>tasks total</div>
          <div className="display text-2xl neon-teal">{(tasks||[]).length}</div>
        </div>
        <div className="panel p-3 clip-cyber">
          <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>running</div>
          <div className="display text-2xl neon-yellow">{byStatus.running.length}</div>
        </div>
        <div className="panel p-3 clip-cyber">
          <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>done</div>
          <div className="display text-2xl neon-teal">{byStatus.done.length}</div>
        </div>
        <div className="panel p-3 clip-cyber">
          <div className="mono text-[10px]" style={{color:'#7ba3bd'}}>iterations</div>
          <div className="display text-2xl neon-teal">{detail?.iteration_count ?? 0}</div>
        </div>
      </div>

      {/* Progress bar: доля завершённых в общем пуле проекта */}
      {(() => {
        const total = (tasks||[]).length;
        const done = byStatus.done.length;
        const pct = total ? Math.round(done / total * 100) : 0;
        return (
          <div className="panel p-3" title={`${done} из ${total} задач завершено`}>
            <div className="flex items-center justify-between mb-1">
              <span className="mono text-[10px]" style={{color:'#7ba3bd'}}>прогресс проекта</span>
              <span className="mono text-[10px] neon-teal">{pct}% · {done}/{total}</span>
            </div>
            <div style={{height:6, background:'rgba(34,211,238,.08)', borderRadius:3, overflow:'hidden', border:'1px solid rgba(34,211,238,.12)'}}>
              <div style={{
                width: pct + '%',
                height:'100%',
                background:'linear-gradient(90deg, #059669, #34D399 60%, #86efac)',
                boxShadow:'0 0 10px rgba(34,211,238,.5)',
                transition:'width .6s cubic-bezier(.4,0,.2,1)',
              }}/>
            </div>
          </div>
        );
      })()}

      {/* ── Milestone баннер - каждые N задач ── */}
      {showMilestoneBanner && (
        <div className="panel p-4 flex items-center gap-4 flex-wrap"
             style={{border:'1px solid rgba(134,239,172,.5)', background:'rgba(134,239,172,.06)'}}>
          <div className="flex-1 min-w-0">
            <div className="display text-sm tracking-widest" style={{color:'#86efac'}}>
              ✅ MILESTONE: {currentMilestone} ЗАДАЧ ЗАВЕРШЕНО
            </div>
            <div className="mono text-xs mt-1" style={{color:'#7ba3bd'}}>
              Хороший момент проверить прогресс и скорректировать курс если нужно
            </div>
          </div>
          <button className="btn sm" onClick={()=>setShowSessionReport(true)}
            style={{borderColor:'rgba(134,239,172,.5)', color:'#86efac'}}>
            📋 смотреть отчёт
          </button>
          <button className="btn xs ghost" onClick={()=>{
            setMilestoneSeen(currentMilestone);
            try { localStorage.setItem(`helm_milestone_seen_${pid}`, String(currentMilestone)); } catch {}
          }}>✕ скрыть</button>
        </div>
      )}

      {/* ── Панель корректировки курса ── */}
      <ProjectDirectionPanel pid={pid} health={null} onPauseResume={load}/>

      {/* Worker Slots Panel (E) */}
      <WorkerSlotsPanel workers={workers} tasks={tasks} pid={pid} onShowLog={setLiveTask}/>

      {/* Review Digest Banner - показывается когда project на паузе по review */}
      {showReview && events.some(e => (e.type||e.kind)==='project.review_requested') && (
        <ReviewDigestBanner
          pid={pid}
          events={events}
          tasks={tasks}
          onResume={load}
          onClose={() => setShowReview(false)}
          onShowReport={() => setShowSessionReport(true)}
        />
      )}

      <div>
        <div className="flex items-center gap-2 mb-2 flex-wrap">
          <div className="display text-xs tracking-widest" style={{color:'#7ba3bd'}}>::KANBAN</div>
          {/* View mode toggle (G) */}
          <button className={'btn sm '+(viewMode==='kanban'?'primary':'')} onClick={()=>setViewMode('kanban')}>канбан</button>
          <button className={'btn sm '+(viewMode==='timeline'?'primary':'')} onClick={()=>setViewMode('timeline')}>таймлайн</button>
          {/* Split view toggle (F) */}
          <button className={'btn sm ' + (splitView?'primary':'')} onClick={()=>setSplitView(v=>!v)}>⊟ сплит</button>
          {/* Focus mode (P) */}
          <button className={'btn sm ' + (focusMode?'primary':'')} onClick={()=>setFocusMode(v=>!v)} title="Фокус-режим">⊙ фокус</button>
          <button className={'btn sm ' + (hideDone?'primary':'')}
                  onClick={()=>setHideDone(v=>!v)}
                  title="Скрыть колонку DONE"
                  style={{marginLeft:'auto'}}>
            {hideDone ? '▸ DONE' : '◂ DONE'}
          </button>
        </div>
        <div style={{display: splitView && liveTask ? 'grid' : 'block', gridTemplateColumns: '1fr 480px', gap: '16px'}}>
          <div>
            {viewMode === 'timeline' ? (
              <TimelineView tasks={tasks}/>
            ) : (
              <div className="flex gap-3 overflow-auto">
                {lane('BACKLOG', byStatus.backlog, '#7ba3bd')}
                {lane('QUEUED', byStatus.queued, '#34D399')}
                {lane('RUNNING', byStatus.running, '#fde047')}
                {!hideDone && lane('DONE', byStatus.done, '#86efac')}
                {lane('BLOCKED', byStatus.blocked, '#ff4d6d')}
                {lane('FAILED', byStatus.failed, '#ff7a90')}
              </div>
            )}
          </div>
          {splitView && liveTask && <LiveLogPanel task={liveTask} onClose={()=>setLiveTask(null)}/>}
        </div>
      </div>

      {/* Bulk actions bar (B) */}
      {selected.size > 0 && (
        <div className="panel p-3 flex items-center gap-3 flex-wrap">
          <span className="mono text-xs neon-teal">{selected.size} выбрано</span>
          <button className="btn sm" onClick={()=>bulkAction('queued')}>→ в очередь</button>
          <button className="btn sm" onClick={()=>bulkAction('blocked')}>⏸ заблокировать</button>
          <button className="btn sm danger" onClick={()=>bulkDelete()}>✕ удалить</button>
          <button className="btn sm ghost" onClick={()=>setSelected(new Set())}>снять выбор</button>
        </div>
      )}

      {/* Live Log Panel - показывает вывод бегущей задачи (когда не в сплит-режиме) */}
      {liveTask && !splitView && (
        <LiveLogPanel task={liveTask} onClose={() => setLiveTask(null)}/>
      )}

      {/* Focus Mode overlay (P) */}
      {focusMode && (
        <div style={{position:'fixed', inset:0, zIndex:600, background:'rgba(3,6,14,.94)', backdropFilter:'blur(10px)', display:'flex', flexDirection:'column', alignItems:'center', justifyContent:'center', gap:16}}>
          <div className="display text-sm neon-teal tracking-widest mb-2">::FOCUS_MODE</div>
          {runningTasks.length === 0 && <div className="mono text-xs" style={{color:'#4a6780'}}>нет активных задач</div>}
          {runningTasks.map(t => (
            <div key={t.id} style={{width:'min(800px,90vw)'}}>
              <LiveLogPanel task={t} onClose={()=>{}}/>
            </div>
          ))}
          <div className="flex gap-4 mt-4">
            <button className="btn danger" onClick={async ()=>{ for(const t of runningTasks){ try{await api.post('/tasks/'+t.id+'/cancel');}catch{} } load(); }}>■ СТОП</button>
            <button className="btn primary" onClick={()=>setFocusMode(false)}>◂ ВЫЙТИ</button>
          </div>
          <button className="btn xs ghost" style={{position:'absolute', top:16, right:16}} onClick={()=>setFocusMode(false)}>✕ ESC</button>
        </div>
      )}

      {/* Session Report Modal */}
      {showSessionReport && (
        <SessionReportModal pid={pid} onResume={()=>{setShowSessionReport(false); load();}} onClose={()=>setShowSessionReport(false)}/>
      )}

      {/* Demo panel: показ имеющегося demo артефакта */}
      <DemoPanel pid={pid}/>

      {/* Reviews panel: правки + поручить Claude + diff + apply/reject */}
      <ReviewsPanel pid={pid}/>

      {/* Versions panel: git log + кнопка открыть папку */}
      <VersionsPanel pid={pid} project={project}/>

      <div className="panel">
        <div className="panel-head">
          <div className="display text-sm tracking-widest neon-teal">::RECENT_EVENTS</div>
          <span className="chip">{events.length}</span>
        </div>
        <div className="p-4 mono text-xs max-h-[40vh] overflow-auto space-y-1" style={{color:'#7ba3bd'}}>
          {events.length === 0 && <div className="text-center py-8" style={{color:'#4a6780'}}>&gt; silent</div>}
          {events.map((e, i) => {
            const ts = e.ts || e.timestamp || 0;
            const type = e.type || e.kind || 'log';
            const pl = e.payload || e.data || {};
            const msg = pl.title || pl.error || pl.reason || pl.message
              || (Object.keys(pl).length ? JSON.stringify(pl) : '');
            return (
              <div key={e.id ?? i} className="grid grid-cols-[100px_200px_1fr] gap-3 py-1 border-b" style={{borderColor:'rgba(6,182,212,.05)'}}>
                <span style={{color:'#4a6780'}}>{ts ? new Date(ts*1000).toLocaleTimeString('en-GB') : '--:--:--'}</span>
                <span className="neon-teal truncate">[{type}]</span>
                <span className="truncate">{msg}</span>
              </div>
            );
          })}
        </div>
      </div>

      {radial && (
        <RadialMenu
          x={radial.x} y={radial.y}
          onClose={() => setRadial(null)}
          items={[
            { label:'открыть', icon:'▸', onClick: () => { setOpenedTaskId(radial.task.id); setRadial(null); } },
            { label:'редакт.', icon:'✏', onClick: () => { setEditTask(radial.task); setRadial(null); } },
            { label:'retry', icon:'↻', onClick: async () => {
                try { await api.post('/tasks/'+radial.task.id+'/retry'); toast('задача поставлена на retry'); load(); }
                catch(e){ toast('не удалось: '+e.message,'danger'); }
                setRadial(null);
              } },
            { label:'стоп', icon:'■', onClick: async () => {
                if (radial.task.status !== 'in_progress') { toast('задача не выполняется', 'warn'); setRadial(null); return; }
                try { await api.post('/tasks/'+radial.task.id+'/cancel'); toast('задача остановлена','warn'); load(); }
                catch(e){ toast('не удалось: '+e.message,'danger'); }
                setRadial(null);
              } },
            { label:'лог', icon:'▶', onClick: () => { setLiveTask(radial.task); setRadial(null); } },
            { label:'блок', icon:'⏸', onClick: async () => {
                try { await api.patch('/tasks/'+radial.task.id, { status:'blocked' }); toast('задача заблокирована'); load(); }
                catch(e){ toast('не удалось: '+e.message,'danger'); }
                setRadial(null);
              } },
            { label:'копир.ид', icon:'⎘', onClick: () => {
                try { navigator.clipboard.writeText(String(radial.task.id)); toast('id скопирован'); } catch{}
                setRadial(null);
              } },
            { label:'саммари', icon:'∑', onClick: () => { setOpenedTaskId(radial.task.id); setRadial(null); } },
            { label:'удалить', icon:'✕', danger:true, onClick: async () => {
                if (!confirm('Удалить задачу #'+radial.task.id+'?')) { setRadial(null); return; }
                try { await api.del('/tasks/'+radial.task.id); toast('удалено','warn'); load(); }
                catch(e){ toast('не удалось: '+e.message,'danger'); }
                setRadial(null);
              } },
          ]}
        />
      )}

      {/* Task Edit Modal */}
      {editTask && (
        <TaskEditModal
          task={editTask}
          onClose={() => setEditTask(null)}
          onSaved={load}
        />
      )}

      {/* Ingest Modal */}
      {showIngest && <IngestModal pid={pid} onClose={()=>setShowIngest(false)} onDone={load}/>}
      </div>
      {showImprove && (
        <ImprovePanel pid={pid} onClose={() => setShowImprove(false)}/>
      )}
    </div>
  );
}

function ProjectsList({ projects, onOpen, onNew, onReload }) {
  const [filter, setFilter]   = useState('active'); // active | archived | all
  const [sort, setSort]       = useState('activity'); // activity | name | created | status
  const [search, setSearch]   = useState('');
  const [expanded, setExpanded] = useState({ 'В работе': true, 'Готово': false, 'Архив': false });

  const STATUS_LABEL = {
    planned: 'В работе', in_review: 'В работе',
    ready: 'Готово', archived: 'Архив',
  };

  const filtered = useMemo(() => {
    let list = (projects || []).filter(p => !p.deleted_at);
    if (filter === 'active')   list = list.filter(p => p.project_status !== 'archived');
    if (filter === 'archived') list = list.filter(p => p.project_status === 'archived');
    if (search.trim()) {
      const q = search.toLowerCase();
      list = list.filter(p => p.name.toLowerCase().includes(q));
    }
    list = [...list].sort((a, b) => {
      if (sort === 'name')     return a.name.localeCompare(b.name);
      if (sort === 'created')  return b.created_at - a.created_at;
      if (sort === 'status')   return (a.project_status||'').localeCompare(b.project_status||'');
      // activity - по умолчанию
      return (b.updated_at || b.created_at) - (a.updated_at || a.created_at);
    });
    return list;
  }, [projects, filter, sort, search]);

  // Группировка по статусу
  const groups = useMemo(() => {
    const g = {};
    for (const p of filtered) {
      const label = STATUS_LABEL[p.project_status] || 'В работе';
      if (!g[label]) g[label] = [];
      g[label].push(p);
    }
    return g;
  }, [filtered]);

  const fmt = (ts) => {
    if (!ts) return '-';
    const d = new Date(ts * 1000);
    return d.toLocaleDateString('ru-RU', { day:'numeric', month:'short' });
  };

  const age = (ts) => {
    if (!ts) return '';
    const days = Math.floor((Date.now()/1000 - ts) / 86400);
    if (days === 0) return 'сегодня';
    if (days === 1) return '1 день';
    if (days < 30) return `${days} дн`;
    return `${Math.floor(days/30)} мес`;
  };

  return (
    <div style={{ padding: '20px 24px' }}>
      {/* Header */}
      <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between', marginBottom:16 }}>
        <div className="display" style={{ fontSize:14, color:'#34D399', letterSpacing:3 }}>
          ::ПРОЕКТЫ
          <span className="mono" style={{ fontSize:10, color:'#4a6780', marginLeft:10 }}>
            {filtered.length} проектов
          </span>
        </div>
        <button className="btn primary" onClick={onNew}>
          <Icon path={icons.plus} className="w-4 h-4"/> Новый проект
        </button>
      </div>

      {/* Filters + Search */}
      <div style={{ display:'flex', gap:8, marginBottom:14, flexWrap:'wrap', alignItems:'center' }}>
        <input
          value={search} onChange={e=>setSearch(e.target.value)}
          placeholder="поиск по названию..."
          style={{ width:220, fontSize:12 }}
        />
        {['active','archived','all'].map(f => (
          <button key={f} className={'btn sm'+(filter===f?' primary':'')} onClick={()=>setFilter(f)}>
            {f==='active'?'Активные':f==='archived'?'Архив':'Все'}
          </button>
        ))}
        <select value={sort} onChange={e=>setSort(e.target.value)}
                style={{ fontSize:11, padding:'4px 8px', width:'auto' }}>
          <option value="activity">по активности</option>
          <option value="name">по названию</option>
          <option value="created">по дате создания</option>
          <option value="status">по статусу</option>
        </select>
      </div>

      {/* Groups */}
      {Object.entries(groups).map(([label, items]) => (
        <div key={label} style={{ marginBottom:8 }}>
          <div
            style={{ display:'flex', alignItems:'center', gap:8, padding:'6px 0',
                     cursor:'pointer', borderBottom:'1px dashed rgba(6,182,212,.15)' }}
            onClick={() => setExpanded(x => ({...x, [label]: !x[label]}))}
          >
            <span className="mono" style={{ fontSize:10, color:'#4a6780', letterSpacing:2 }}>
              {label.toUpperCase()}
            </span>
            <span className="mono" style={{ fontSize:10, color:'#4a6780' }}>({items.length})</span>
            <span style={{ marginLeft:'auto', fontSize:10, color:'#4a6780' }}>
              {expanded[label] ? '▲' : '▼'}
            </span>
          </div>
          {expanded[label] && items.map(p => (
            <div
              key={p.id}
              onClick={() => onOpen(p.id)}
              style={{
                display:'flex', alignItems:'center', gap:12, padding:'8px 10px',
                cursor:'pointer', borderBottom:'1px solid rgba(6,182,212,.07)',
                transition:'background .1s',
              }}
              onMouseEnter={e => e.currentTarget.style.background='rgba(6,182,212,.05)'}
              onMouseLeave={e => e.currentTarget.style.background=''}
            >
              <div style={{ flex:1, minWidth:0 }}>
                <div className="mono" style={{ fontSize:13, color:'#d1fae5', fontWeight:600,
                                               overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
                  {p.name}
                </div>
                <div className="mono" style={{ fontSize:10, color:'#4a6780' }}>{p.path}</div>
              </div>
              <div className="mono" style={{ fontSize:10, color:'#4a6780', textAlign:'right', flexShrink:0 }}>
                <div>создан {fmt(p.created_at)}</div>
                <div style={{ color:'#7ba3bd' }}>активен {age(p.updated_at||p.created_at)}</div>
              </div>
              <div style={{ width:60, flexShrink:0 }}>
                {p.tasks_total > 0 && (
                  <>
                    <div style={{ background:'rgba(6,182,212,.15)', height:3, borderRadius:2, marginBottom:2 }}>
                      <div style={{ background:'#34D399', height:'100%', borderRadius:2,
                                    width: `${Math.round((p.tasks_done||0)/p.tasks_total*100)}%` }}/>
                    </div>
                    <div className="mono" style={{ fontSize:9, color:'#4a6780', textAlign:'right' }}>
                      {p.tasks_done||0}/{p.tasks_total}
                    </div>
                  </>
                )}
              </div>
              <div className="mono" style={{ fontSize:10, color:'#4a6780' }}>›</div>
            </div>
          ))}
        </div>
      ))}

      {filtered.length === 0 && (
        <div className="mono" style={{ color:'#4a6780', textAlign:'center', padding:'40px 0' }}>
          > нет проектов
        </div>
      )}
    </div>
  );
}
