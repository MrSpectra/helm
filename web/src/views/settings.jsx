// ── views/settings.jsx ─────────────────────────────────────────
// Авто-сгенерировано из index.html рефакторингом.
// Работает в global script scope (НЕ ESM), доступны useState/useEffect/api/icons.

function ShutdownView() {
  const [status, setStatus] = useState({ scheduled: false, remaining_seconds: 0, target_ts: 0, platform_ok: true });
  const [customVal, setCustomVal] = useState(90);
  const [customUnit, setCustomUnit] = useState(60); // 60=minutes, 3600=hours
  const [force, setForce] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      const r = await fetch('/shutdown/status');
      if (!r.ok) return;
      const data = await r.json();
      setStatus(data);
    } catch {/* ignore */}
  };

  useEffect(() => {
    load();
    const tick = setInterval(() => {
      setStatus(prev => {
        if (!prev.scheduled) return prev;
        const rem = Math.max(0, (prev.remaining_seconds | 0) - 1);
        if (rem <= 0) { load(); return { ...prev, remaining_seconds: 0 }; }
        return { ...prev, remaining_seconds: rem };
      });
    }, 1000);
    const refresh = setInterval(load, 15000);
    return () => { clearInterval(tick); clearInterval(refresh); };
  }, []);

  const fmt = (sec) => {
    sec = Math.max(0, Math.floor(sec || 0));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    const pad = n => String(n).padStart(2, '0');
    if (h > 0) return `${h}:${pad(m)}:${pad(s)}`;
    return `${pad(m)}:${pad(s)}`;
  };
  const fmtTarget = (ts) => {
    if (!ts) return '';
    const d = new Date(ts * 1000);
    const pad = n => String(n).padStart(2, '0');
    const sameDay = new Date().toDateString() === d.toDateString();
    const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    if (sameDay) return `сработает в ${time}`;
    return `сработает ${pad(d.getDate())}.${pad(d.getMonth() + 1)} в ${time}`;
  };

  const start = async (seconds) => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await fetch('/shutdown/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ seconds, force }),
      });
      if (!r.ok) {
        const err = await r.json().catch(() => ({ detail: 'error' }));
        toast('не удалось: ' + (err.detail || r.statusText), 'danger');
      } else {
        toast('выключение через ' + fmt(seconds));
        await load();
      }
    } catch (e) { toast('сеть упала: ' + e.message, 'danger'); }
    finally { setBusy(false); }
  };

  const cancel = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await fetch('/shutdown/cancel', { method: 'POST' });
      if (!r.ok) {
        const err = await r.json().catch(() => ({ detail: 'error' }));
        toast('не удалось: ' + (err.detail || r.statusText), 'danger');
      } else {
        const data = await r.json();
        toast(data.was_scheduled ? 'отменено' : 'таймера не было');
        await load();
      }
    } catch (e) { toast('сеть упала: ' + e.message, 'danger'); }
    finally { setBusy(false); }
  };

  const startCustom = () => {
    const v = parseInt(customVal, 10);
    if (!v || v < 1) { toast('введи число > 0', 'danger'); return; }
    start(v * customUnit);
  };

  const presets = [
    [15 * 60, '15 мин'],
    [30 * 60, '30 мин'],
    [60 * 60, '1 час'],
    [120 * 60, '2 часа'],
    [180 * 60, '3 часа'],
  ];

  return (
    <div className="p-6 space-y-4">
      <div>
        <div className="display text-2xl font-bold tracking-widest neon-teal">::ВЫКЛЮЧЕНИЕ</div>
        <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; отложенное выключение ПК</div>
      </div>

      {!status.platform_ok && (
        <div className="panel p-4" style={{borderColor:'rgba(255,77,109,.5)', background:'rgba(255,77,109,.05)'}}>
          <div className="mono text-sm" style={{color:'#ff4d6d'}}>⚠ Выключение работает только на Windows</div>
        </div>
      )}

      {status.scheduled && status.remaining_seconds > 0 && (
        <div className="panel p-6 text-center"
             style={{borderColor:'rgba(255,77,109,.4)', background:'linear-gradient(180deg,rgba(255,77,109,.08),rgba(255,77,109,.02))'}}>
          <div className="mono text-[10px] tracking-[3px] uppercase mb-2" style={{color:'#fca5a5'}}>до выключения</div>
          <div className="display font-bold mb-2" style={{fontSize:'56px', color:'#fecaca', textShadow:'0 0 18px rgba(239,68,68,.3)', fontVariantNumeric:'tabular-nums', lineHeight:1}}>
            {fmt(status.remaining_seconds)}
          </div>
          <div className="mono text-xs mb-5" style={{color:'#7ba3bd'}}>{fmtTarget(status.target_ts)}</div>
          <button className="btn" disabled={busy} onClick={cancel}
                  style={{background:'linear-gradient(180deg,#ef4444,#dc2626)', color:'white', borderColor:'#dc2626', padding:'10px 28px', fontSize:'14px'}}>
            ОТМЕНИТЬ
          </button>
        </div>
      )}

      {!status.scheduled && (
        <div className="panel p-5 space-y-5">
          <div>
            <div className="mono text-[10px] tracking-[2px] uppercase mb-3" style={{color:'#7ba3bd'}}>пресеты</div>
            <div className="flex flex-wrap gap-2">
              {presets.map(([sec, label]) => (
                <button key={sec} className="btn" disabled={busy || !status.platform_ok}
                        onClick={() => start(sec)}
                        style={{minWidth:'92px'}}>
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="mono text-[10px] tracking-[2px] uppercase mb-3" style={{color:'#7ba3bd'}}>своё время</div>
            <div className="flex gap-2 items-center">
              <input type="number" min="1" max="1440" value={customVal}
                     onChange={e => setCustomVal(e.target.value)}
                     style={{flex:1, minWidth:0}}/>
              <select value={customUnit} onChange={e => setCustomUnit(parseInt(e.target.value, 10))}
                      style={{width:'120px'}}>
                <option value="60">минут</option>
                <option value="3600">часов</option>
              </select>
              <button className="btn yellow" disabled={busy || !status.platform_ok} onClick={startCustom}>
                поставить
              </button>
            </div>
          </div>

          <label className="flex items-center gap-2 cursor-pointer select-none mono text-xs" style={{color:'#d1fae5'}}>
            <input type="checkbox" checked={force} onChange={e => setForce(e.target.checked)}
                   style={{accentColor:'#10B981'}}/>
            <span>принудительно закрыть приложения (/f)</span>
          </label>

          <div className="mono text-[11px] pt-3" style={{color:'#4a6780', borderTop:'1px dashed rgba(6,182,212,.1)'}}>
            &gt; использует Windows-команду <span className="neon-teal">shutdown /s /t N</span>. Отмена - <span className="neon-teal">shutdown /a</span>.
          </div>
        </div>
      )}
    </div>
  );
}

// ── SecretField: masked input with show/hide toggle ──────────────
function SecretField({ label, value, onChange, placeholder = '••••••••' }) {
  const [show, setShow] = useState(false);
  return (
    <div style={{ marginBottom: 12 }}>
      <label>{label}</label>
      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        <input
          type={show ? 'text' : 'password'}
          value={value || ''}
          onChange={e => onChange(e.target.value)}
          placeholder={placeholder}
          style={{ flex: 1 }}
        />
        <button
          type="button"
          className="btn sm"
          onClick={() => setShow(x => !x)}
          style={{ flexShrink: 0, padding: '4px 10px', fontSize: 11 }}
          title={show ? 'Скрыть' : 'Показать'}
        >
          {show ? '🙈' : '👁'}
        </button>
      </div>
    </div>
  );
}

// ── SettingsBlock: panel wrapper with title and Save button ──────
function SettingsBlock({ title, children, onSave, saving, hideSave = false }) {
  return (
    <div className="panel" style={{ marginBottom: 16, padding: '16px 20px' }}>
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        marginBottom: 14, paddingBottom: 10,
        borderBottom: '1px dashed rgba(6,182,212,.2)'
      }}>
        <div className="mono" style={{ fontSize: 11, color: '#34D399', letterSpacing: 2 }}>
          ::{title}
        </div>
        {!hideSave && (
          <button
            className="btn sm primary"
            onClick={onSave}
            disabled={saving}
            style={{ fontSize: 11 }}
          >
            {saving ? <span className="spinner"/> : 'Сохранить'}
          </button>
        )}
      </div>
      {children}
    </div>
  );
}

// ---------- Settings ----------
function Settings({ health, onRestart, onPoolRestart, rateLimit, onToggleOverride, onClearRateLimit }) {
  // ── Telegram block state ─────────────────────────────────────
  const [tg, setTg] = useState({ tg_token: '', tg_chat: '', tg_review_chat: '' });
  const [tgSaving, setTgSaving] = useState(false);

  // ── Claude & Limits block state ──────────────────────────────
  const [claude, setClaude] = useState({
    anthropic_key: '',
    task_timeout_minutes: 30,
    max_iterations_per_task: 10,
    max_failures_before_pause: 5,
    max_tasks_per_hour: 8,
    respect_rate_limits: true,
  });
  const [claudeSaving, setClaudeSaving] = useState(false);

  // ── Projects block state ─────────────────────────────────────
  const [proj, setProj] = useState({ projects_base_dir: '', claude_instructions: '' });
  const [projSaving, setProjSaving] = useState(false);

  // ── Advanced block state ─────────────────────────────────────
  const [adv, setAdv] = useState({
    parallel_enabled: false,
    max_parallel_tasks_global: 3,
    rate_limit_check_interval_sec: 3600,
  });
  const [advSaving, setAdvSaving] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);

  // ── Rate limit settings (inline save on change) ──────────────
  const [rlSettings, setRlSettings] = useState({
    respect_rate_limits: true,
    rate_limit_check_interval_sec: 3600,
  });

  // ── Load all settings once ───────────────────────────────────
  useEffect(() => {
    api.get('/settings').then(s => {
      setTg({
        tg_token: s.tg_token || '',
        tg_chat: s.tg_chat || '',
        tg_review_chat: s.tg_review_chat || '',
      });
      setClaude({
        anthropic_key: s.anthropic_key || '',
        task_timeout_minutes: s.task_timeout_minutes ?? 30,
        max_iterations_per_task: s.max_iterations_per_task ?? 10,
        max_failures_before_pause: s.max_failures_before_pause ?? 5,
        max_tasks_per_hour: s.max_tasks_per_hour ?? 8,
        respect_rate_limits: s.respect_rate_limits ?? true,
      });
      setProj({
        projects_base_dir: s.projects_base_dir || '',
        claude_instructions: s.claude_instructions || '',
      });
      setAdv({
        parallel_enabled: s.parallel_enabled ?? false,
        max_parallel_tasks_global: s.max_parallel_tasks_global ?? 3,
        rate_limit_check_interval_sec: s.rate_limit_check_interval_sec ?? 3600,
      });
      setRlSettings({
        respect_rate_limits: s.respect_rate_limits ?? true,
        rate_limit_check_interval_sec: s.rate_limit_check_interval_sec ?? 3600,
      });
    }).catch(() => {});
  }, []);

  // ── Save helpers ─────────────────────────────────────────────
  const saveTg = async () => {
    setTgSaving(true);
    try {
      await api.patch('/settings', tg);
      toast('Telegram настройки сохранены');
    } catch (e) {
      toast('Ошибка: ' + e.message, 'danger');
    } finally { setTgSaving(false); }
  };

  const saveClaude = async () => {
    setClaudeSaving(true);
    try {
      await api.patch('/settings', claude);
      toast('Claude настройки сохранены');
    } catch (e) {
      toast('Ошибка: ' + e.message, 'danger');
    } finally { setClaudeSaving(false); }
  };

  const saveProjects = async () => {
    setProjSaving(true);
    try {
      await api.patch('/settings', proj);
      toast('Настройки проектов сохранены');
    } catch (e) {
      toast('Ошибка: ' + e.message, 'danger');
    } finally { setProjSaving(false); }
  };

  const saveAdv = async () => {
    setAdvSaving(true);
    try {
      await api.patch('/settings', adv);
      toast('Расширенные настройки сохранены');
    } catch (e) {
      toast('Ошибка: ' + e.message, 'danger');
    } finally { setAdvSaving(false); }
  };

  return (
    <div className="p-6 space-y-4">
      <div>
        <div className="display text-2xl font-bold tracking-widest neon-teal">::НАСТРОЙКИ</div>
        <div className="mono text-xs" style={{color:'#7ba3bd'}}>&gt; конфиг и состояние системы</div>
      </div>

      {/* ── СИСТЕМА ─────────────────────────────────────────────── */}
      <SettingsBlock title="СИСТЕМА" hideSave>
        <div className="mono" style={{ fontSize: 12, color: '#7ba3bd', marginBottom: 12 }}>
          <div style={{ display: 'flex', gap: 32, flexWrap: 'wrap' }}>
            <span>порт <span style={{color:'#d1fae5'}}>{health?.port || 7777}</span></span>
            <span>версия <span style={{color:'#d1fae5'}}>v{health?.version || '-'}</span></span>
            <span>claude CLI <span style={{color: health?.claude_available ? '#22c55e' : '#ff4d6d'}}>
              {health?.claude_available ? 'найден' : 'не найден'}
            </span></span>
            <span>цикл <span style={{color:'#d1fae5'}}>{health?.run_state || '-'}</span></span>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button className="btn danger" onClick={onRestart}>
            <Icon path={icons.refresh} className="w-4 h-4"/>⟳ Рестарт сервера
          </button>
          <button className="btn" onClick={onPoolRestart}>
            <Icon path={icons.parallel} className="w-4 h-4"/>⚡ Перезапустить пул
          </button>
          <a href="/docs" target="_blank" className="btn ghost">
            <Icon path={icons.chip} className="w-4 h-4"/>API доки (/docs)
          </a>
        </div>
        <div className="mono text-[10px] mt-3" style={{color:'#4a6780'}}>
          &gt; рестарт сервера нужен после обновления исходников. pool-рестарт - лёгкий, просто перезапускает воркеров.
        </div>
      </SettingsBlock>

      {/* ── RATE_LIMIT ───────────────────────────────────────────── */}
      <div className="panel p-5" style={{ marginBottom: 16 }}>
        <div className="flex items-center justify-between mb-4">
          <div className="display text-sm tracking-widest neon-yellow">::RATE_LIMIT</div>
          {rateLimit?.limited
            ? <span className="chip" style={{borderColor:'rgba(253,224,71,.55)',color:'#fde047'}}>АКТИВЕН · сброс {fmtClock(rateLimit?.active?.reset_at)}{rateLimit?.remaining_sec?` · осталось ${fmtDuration(rateLimit.remaining_sec)}`:''}</span>
            : <span className="chip" style={{borderColor:'rgba(134,239,172,.4)',color:'#86efac'}}>сброшен</span>}
        </div>
        <div className="mono text-xs mb-4" style={{color:'#7ba3bd'}}>
          Лимиты Claude определяются автоматически из вывода CLI. При достижении лимита Helm ждёт сброса и возобновляет задачи мгновенно.
        </div>
        <div className="grid md:grid-cols-2 gap-3">
          <div className="flex items-center justify-between panel p-3" style={{background:'rgba(3,6,14,.4)'}}>
            <div>
              <div className="mono text-xs neon-teal">учитывать лимиты Claude</div>
              <div className="mono text-[11px]" style={{color:'#4a6780'}}>приостанавливать работу при достижении лимита Claude</div>
            </div>
            <input type="checkbox" className="accent-yellow-400" style={{width:18,height:18}}
              checked={!!rlSettings.respect_rate_limits}
              onChange={async e => {
                const val = e.target.checked;
                setRlSettings(x => ({...x, respect_rate_limits: val}));
                await fetch('/settings', {method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({respect_rate_limits:val})});
                toast('respect_rate_limits = '+val);
              }}/>
          </div>
          <div className="flex items-center justify-between panel p-3" style={{background:'rgba(3,6,14,.4)', borderColor:rateLimit?.allow_over_limit?'rgba(253,224,71,.5)':''}}>
            <div>
              <div className="mono text-xs neon-yellow">работать несмотря на лимит</div>
              <div className="mono text-[11px]" style={{color:'#4a6780'}}>игнорировать активный лимит</div>
            </div>
            <input type="checkbox" style={{width:18,height:18}}
              checked={!!rateLimit?.allow_over_limit}
              onChange={onToggleOverride}/>
          </div>
          <div className="flex items-center justify-between panel p-3" style={{background:'rgba(3,6,14,.4)'}}>
            <div>
              <div className="mono text-xs neon-teal">rate_limit_check_interval_sec</div>
              <div className="mono text-[11px]" style={{color:'#4a6780'}}>интервал проверки лимитов (сек)</div>
            </div>
            <input type="number" min="60" step="60" className="input w-24 text-right"
              value={rlSettings.rate_limit_check_interval_sec}
              onChange={e => setRlSettings(x => ({...x, rate_limit_check_interval_sec: parseInt(e.target.value||'3600',10)}))}
              onBlur={async e => {
                const v = Math.max(60, parseInt(e.target.value||'3600',10));
                await fetch('/settings', {method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({rate_limit_check_interval_sec:v})});
                toast('watchdog interval = '+v+'s');
              }}/>
          </div>
          {rateLimit?.limited && (
            <div className="flex items-center justify-between panel p-3" style={{background:'rgba(3,6,14,.4)'}}>
              <div>
                <div className="mono text-xs neon-yellow">сброс лимита</div>
                <div className="mono text-[11px]" style={{color:'#4a6780'}}>сбросить текущий лимит</div>
              </div>
              <button className="btn sm" onClick={onClearRateLimit}>сбросить</button>
            </div>
          )}
        </div>
        {rateLimit?.active?.raw && (
          <details className="mt-3">
            <summary className="mono text-[11px] cursor-pointer" style={{color:'#7ba3bd'}}>&gt; raw snippet</summary>
            <pre className="mono text-[10px] mt-2 p-2 whitespace-pre-wrap" style={{color:'#4a6780', background:'rgba(3,6,14,.6)', maxHeight:160, overflow:'auto'}}>{rateLimit.active.raw}</pre>
          </details>
        )}
      </div>

      {/* ── TELEGRAM ─────────────────────────────────────────────── */}
      <SettingsBlock title="TELEGRAM" onSave={saveTg} saving={tgSaving}>
        <div className="mono text-xs" style={{ color: '#4a6780', marginBottom: 12 }}>
          &gt; tg_token · tg_chat → алерты · tg_review_chat → отчёты после сессии
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <SecretField
            label="TG_TOKEN"
            value={tg.tg_token}
            onChange={v => setTg(x => ({...x, tg_token: v}))}
            placeholder="123456789:AAF..."
          />
          <div>
            <label>TG_CHAT</label>
            <input value={tg.tg_chat} onChange={e => setTg(x => ({...x, tg_chat: e.target.value}))}
                   placeholder="Telegram chat_id получателя"/>
          </div>
          <div>
            <label>TG_REVIEW_CHAT</label>
            <input value={tg.tg_review_chat} onChange={e => setTg(x => ({...x, tg_review_chat: e.target.value}))}
                   placeholder="-100xxxxxxxxxx"/>
          </div>
        </div>
        <div className="mono text-[11px] mt-3 p-3" style={{background:'rgba(34,211,238,.04)', border:'1px solid rgba(34,211,238,.1)', borderRadius:4, color:'#7ba3bd'}}>
          <b style={{color:'#34D399'}}>Как настроить review-канал:</b>
          {' '}1) создай бота через @BotFather, скопируй token → <span className="neon-teal">tg_token</span>.
          {' '}2) добавь бота в канал, получи chat_id → <span className="neon-teal">tg_review_chat</span>.
          {' '}Отчёт приходит автоматически при закрытии каждой сессии.
        </div>
      </SettingsBlock>

      {/* ── CLAUDE & ЛИМИТЫ ──────────────────────────────────────── */}
      <SettingsBlock title="CLAUDE & ЛИМИТЫ" onSave={saveClaude} saving={claudeSaving}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <div style={{ gridColumn: '1/-1' }}>
            <SecretField
              label="ANTHROPIC_KEY"
              value={claude.anthropic_key}
              onChange={v => setClaude(x => ({...x, anthropic_key: v}))}
              placeholder="sk-ant-..."
            />
          </div>
          <div>
            <label>TASK_TIMEOUT_MINUTES</label>
            <input type="number" value={claude.task_timeout_minutes}
                   onChange={e => setClaude(x => ({...x, task_timeout_minutes: +e.target.value}))}/>
          </div>
          <div>
            <label>MAX_ITERATIONS_PER_TASK</label>
            <input type="number" value={claude.max_iterations_per_task}
                   onChange={e => setClaude(x => ({...x, max_iterations_per_task: +e.target.value}))}/>
          </div>
          <div>
            <label>MAX_FAILURES_BEFORE_PAUSE</label>
            <input type="number" value={claude.max_failures_before_pause}
                   onChange={e => setClaude(x => ({...x, max_failures_before_pause: +e.target.value}))}/>
          </div>
          <div>
            <label>MAX_TASKS_PER_HOUR</label>
            <input type="number" value={claude.max_tasks_per_hour}
                   onChange={e => setClaude(x => ({...x, max_tasks_per_hour: +e.target.value}))}/>
          </div>
        </div>
      </SettingsBlock>

      {/* ── ПРОЕКТЫ ──────────────────────────────────────────────── */}
      <SettingsBlock title="ПРОЕКТЫ" onSave={saveProjects} saving={projSaving}>
        <div>
          <label>PROJECTS_BASE_DIR</label>
          <input value={proj.projects_base_dir}
                 onChange={e => setProj(x => ({...x, projects_base_dir: e.target.value}))}
                 placeholder="C:\Users\you\HelmProjects" style={{marginBottom: 4}}/>
          <div className="mono text-xs" style={{color:'#4a6780', marginBottom:12}}>
            Папка куда складываются новые проекты
          </div>
          <label>CLAUDE_INSTRUCTIONS</label>
          <textarea value={proj.claude_instructions}
                    onChange={e => setProj(x => ({...x, claude_instructions: e.target.value}))}
                    rows={5} placeholder="Дополнительные инструкции для Claude агента..."
                    style={{width:'100%', resize:'vertical'}}/>
        </div>
      </SettingsBlock>

      {/* ── РАСШИРЕННЫЕ (свёрнуты по умолчанию) ─────────────────── */}
      <div className="panel" style={{ marginBottom: 16 }}>
        <div
          className="panel-head"
          style={{ cursor: 'pointer' }}
          onClick={() => setAdvancedOpen(x => !x)}
        >
          <span className="mono" style={{ fontSize: 11, color: '#7ba3bd', letterSpacing: 2 }}>
            ::РАСШИРЕННЫЕ
          </span>
          <span style={{ color: '#4a6780', fontSize: 11 }}>{advancedOpen ? '▲ скрыть' : '▼ показать'}</span>
        </div>
        {advancedOpen && (
          <div style={{ padding: '12px 20px' }}>
            <div className="mono text-xs" style={{color:'#4a6780', marginBottom:12}}>
              Редко используемые настройки - менять осторожно
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 16 }}>
              <div>
                <label>PARALLEL_ENABLED</label>
                <select value={String(adv.parallel_enabled)}
                        onChange={e => setAdv(x => ({...x, parallel_enabled: e.target.value === 'true'}))}>
                  <option value="true">true</option>
                  <option value="false">false</option>
                </select>
              </div>
              <div>
                <label>MAX_PARALLEL_TASKS_GLOBAL</label>
                <input type="number" value={adv.max_parallel_tasks_global}
                       onChange={e => setAdv(x => ({...x, max_parallel_tasks_global: +e.target.value}))}/>
              </div>
            </div>
            <button
              className="btn sm primary"
              onClick={saveAdv}
              disabled={advSaving}
              style={{ fontSize: 11 }}
            >
              {advSaving ? <span className="spinner"/> : 'Сохранить расширенные'}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

// ---------- Root App ----------
