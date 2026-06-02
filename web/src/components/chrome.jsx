// ── chrome.jsx ─────────────────────────────────────────
// Sidebar + Topbar + RestartOverlay. Runs in global script scope (no ESM);
// React hooks, `api`, `icons`, `Icon`, `toast`, `LogoR`, `ThemeSwatches`,
// `FlipClock` are provided by core.jsx / atoms.jsx / widgets.jsx.

function Sidebar({ view, setView, projects, directivesPending, trashCount, archivedCount, liveLive,
                   onOpenThemeBuilder, onToggleCRT, crtOn, onOpenCmdK, buildInfo }) {
  const t = useT();
  const [ver, setVer] = useState('');
  useEffect(() => {
    if (buildInfo?.version) { setVer(buildInfo.version); return; }
    api.get('/build-info').then(r => setVer(r?.version || '')).catch(() => {});
  }, [buildInfo]);
  const [pinnedIds, setPinnedIds] = useState(() => {
    try { return new Set(JSON.parse(localStorage.getItem('helm_pinned_projects') || '[]')); } catch { return new Set(); }
  });
  const togglePin = (id) => {
    setPinnedIds(prev => {
      const n = new Set(prev);
      n.has(id) ? n.delete(id) : n.add(id);
      try { localStorage.setItem('helm_pinned_projects', JSON.stringify([...n])); } catch {}
      return n;
    });
  };
  const pinnedProjects = (projects || []).filter(p => pinnedIds.has(p.id));
  const [projectsExpanded, setProjectsExpanded] = useState(false);
  const [bugCount, setBugCount] = useState(0);
  useEffect(() => {
    const load = () => api.get('/bugs?status=open').then(r => setBugCount((r || []).length)).catch(() => {});
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, []);

  const NavItem = ({ id, icon, label, count }) => (
    <div className={'nav-item ' + (view === id ? 'active' : '')} onClick={() => setView(id)}>
      <Icon path={icon} className="w-[18px] h-[18px]" />
      <span>{label}</span>
      {count ? <span className="nav-count">{count}</span> : null}
    </div>
  );

  return (
    <aside className="w-[240px] flex-shrink-0 flex flex-col panel h-screen sticky top-0"
           style={{ borderRight: '1px solid rgba(6,182,212,.25)', background: 'linear-gradient(180deg, rgba(7,12,26,.95), rgba(3,6,14,.95))' }}>
      {/* brand */}
      <div className="px-5 pt-6 pb-3 flex items-center gap-3 border-b" style={{ borderColor: 'rgba(6,182,212,.18)' }}>
        <LogoR />
        <div style={{ flex: 1 }}>
          <div className="display text-xl font-bold tracking-widest neon-teal flicker">HELM-HUD</div>
          <div className="text-[10px] mono" style={{ color: '#4a6780' }}>{ver ? `v${ver}` : 'Helm'} // {t('brand.subtitle')}</div>
        </div>
      </div>
      <ThemeSwatches onOpenBuilder={onOpenThemeBuilder} onToggleCRT={onToggleCRT} crtOn={crtOn} />
      <LangSwitcher />
      <div className="nav-item" style={{ margin: '4px 12px 0', border: '1px dashed rgba(34,211,238,.18)', borderRadius: '4px', padding: '6px 10px', fontSize: '10px' }}
           onClick={onOpenCmdK} title="Command Palette">
        <Icon path={icons.search} className="w-[14px] h-[14px]" />
        <span style={{ fontSize: '11px' }}>{t('nav.commands')}</span>
        <span className="kbd" style={{ marginLeft: 'auto' }}>⌘K</span>
      </div>

      {/* ── MAIN ── */}
      <div className="nav-section">{t('nav.section.main')}</div>
      <NavItem id="dashboard" icon={icons.dash} label={t('nav.dashboard')} />
      <NavItem id="projects" icon={icons.folder} label={t('nav.projects')} />
      <NavItem id="clients" icon={icons.orders} label={t('nav.clients')} />

      {/* ── WORK ── */}
      <div className="nav-section" style={{ marginTop: 8 }}>{t('nav.section.work')}</div>
      <NavItem id="bugs" icon={icons.activity} label={t('nav.bugs')} count={bugCount} />
      <NavItem id="deadlines" icon={icons.clock} label={t('nav.deadlines')} />
      <NavItem id="events" icon={icons.bolt} label={t('nav.events')} />
      <NavItem id="sessions" icon={icons.clock} label={t('nav.sessions')} />
      <NavItem id="directives" icon={icons.bolt} label={t('nav.directives')} count={directivesPending} />

      {/* ── SYSTEM ── */}
      <div className="nav-section" style={{ marginTop: 8 }}>{t('nav.section.system')}</div>
      <NavItem id="profiles" icon={icons.tuning} label={t('nav.profiles')} />
      <NavItem id="settings" icon={icons.settings} label={t('nav.settings')} />
      <NavItem id="shutdown" icon={icons.power} label={t('nav.shutdown')} />

      {/* Pinned Projects */}
      {pinnedProjects.length > 0 && <>
        <div className="nav-section">{t('nav.section.pinned')}</div>
        {pinnedProjects.map(p => (
          <div key={p.id} className={'nav-item ' + (view === 'project:' + p.id ? 'active' : '')} onClick={() => setView('project:' + p.id)} style={{ paddingLeft: '18px' }}>
            <span className="text-[10px]">📌</span>
            <span className="truncate flex-1" style={{ fontSize: '13px', textTransform: 'none' }}>{p.name}</span>
            <span className={'dot ' + (p.active_task ? 'radar' : '')} style={{ background: p.active_task ? '#34D399' : '#1a3a6b' }} />
          </div>
        ))}
      </>}

      {/* Сворачиваемый список проектов */}
      {projects.length > 0 && <>
        <div className="nav-section"
             style={{ marginTop: 8, cursor: 'pointer', userSelect: 'none', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}
             onClick={() => setProjectsExpanded(x => !x)}>
          <span>{t('nav.section.projects')}</span>
          <span style={{ fontSize: 9, opacity: .5 }}>{projectsExpanded ? '▲' : '▼'}</span>
        </div>
        {projectsExpanded && (
          <div style={{ maxHeight: 200, overflowY: 'auto' }}>
            {(projects || []).filter(p => !p.deleted_at && !p.archived_at).map(p => (
              <div key={p.id}
                   className={'nav-item ' + (view === 'project:' + p.id ? ' active' : '')}
                   style={{ paddingLeft: 20, fontSize: 12 }}
                   onClick={() => setView('project:' + p.id)}>
                <span className={'dot ' + (p.active_task ? 'radar' : '')} style={{ background: p.active_task ? '#34D399' : '#1a3a6b', boxShadow: p.active_task ? '0 0 10px #34D399' : 'none' }} />
                <span className="truncate flex-1" style={{ fontSize: '13px', textTransform: 'none' }}>{p.name}</span>
                <span onClick={e => { e.stopPropagation(); togglePin(p.id); }}
                      style={{ opacity: .4, fontSize: 10, marginLeft: 4, cursor: 'pointer' }}
                      title="Закрепить">
                  {pinnedIds.has(p.id) ? '📌' : '·'}
                </span>
              </div>
            ))}
          </div>
        )}
      </>}

      <div className="mt-auto" />
    </aside>
  );
}

// ---------- Topbar helpers ----------
function fmtDuration(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (h > 0) return h + 'h ' + m + 'm';
  if (m > 0) return m + 'm';
  return sec + 's';
}
function FlipNum({ value, className }) {
  const str = String(value ?? 0);
  const keyRef = useRef(str);
  if (keyRef.current !== str) keyRef.current = str;
  return <span key={keyRef.current} className={'digit-flip ' + (className || '')}>{str}</span>;
}

function humaniseEventShort(ev) {
  if (!ev) return '';
  const t = ev.type || ev.kind || '';
  const p = ev.payload || {};
  const map = {
    'task.started': '▶ старт: ' + (p.title || p.task_id || 'задача'),
    'task.finished': '✓ done: ' + (p.title || p.task_id || 'задача'),
    'task.done': '✓ done: ' + (p.title || p.task_id || 'задача'),
    'task.failed': '✗ fail: ' + (p.title || p.task_id || 'задача'),
    'project.created': '+ проект: ' + (p.name || '-'),
    'project.review_requested': '⏸ ревью проекта',
    'pool.started': '▶ пул запущен',
    'pool.stopped': '■ пул остановлен',
    'worker.started': '• worker #' + (p.id || '?') + ' up',
    'worker.stopped': '• worker #' + (p.id || '?') + ' off',
    'control.pause': '⏸ пауза',
    'control.resume': '▶ resume',
    'rate_limit.hit': '⚠ rate-limit',
    'rate_limit.cleared': '✓ limit снят',
    'rate_limit.reset': '✓ limit сброшен',
    'tasks.ingested': '↑ импорт: ' + (p.count || '?') + ' задач',
    'directive.created': '↳ директива',
  };
  return map[t] || t;
}

function TopbarLiveStrip({ projects, stats, events, runState }) {
  const t = useT();
  const activeP = (projects || []).find(p => p.active_task);
  const active = activeP?.active_task;
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(t);
  }, [!!active, active?.id]);

  let inProgress = 0, queued = 0, backlog = 0, doneTot = 0, failedTot = 0;
  for (const p of (projects || [])) {
    const s = p.stats || {};
    inProgress += s.in_progress || 0;
    queued += s.queued || 0;
    backlog += s.backlog || 0;
    doneTot += s.done || 0;
    failedTot += s.failed || 0;
  }
  const doneToday = stats?.tasks_done_today ?? 0;
  const iterToday = stats?.iterations_today ?? 0;
  const tail = (events || []).find(e => (e.type || e.kind) && (e.type || e.kind) !== 'hello');

  return (
    <div className="stats-strip" style={{ flex: '1 1 auto', minWidth: 0 }}>
      {active ? (
        <span className="active-task" title={(activeP?.name || '') + ' :: ' + (active.title || '')} style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 2 }}>
          <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span className="dot live radar" />
            <span className="proj">{(activeP?.name || '').slice(0, 18)}</span>
            <span style={{ color: '#4a6780' }}>›</span>
            <span className="title">{active.title || t('strip.task')}</span>
            {active?.started_at && <FlipClock seconds={Math.max(0, now - active.started_at)} />}
          </span>
        </span>
      ) : (
        <span className="stat" style={{ color: '#4a6780' }}>
          <span className={'dot ' + (runState === 'paused' ? 'warn' : '')} />
          <span className="mono">{runState === 'paused' ? t('strip.pause') : t('strip.idle')}</span>
        </span>
      )}
      <span className="topbar-sep" />
      <span className="stat hot" title={t('strip.workingTitle')}>
        <span className="lbl">{t('strip.working')}</span><FlipNum value={inProgress} className="val" />
      </span>
      <span className="stat" title={t('strip.queuedTitle')}>
        <span className="lbl">{t('strip.queued')}</span><FlipNum value={queued + backlog} className="val" />
      </span>
      <span className="stat yellow" title={t('strip.24hTitle')}>
        <span className="lbl">{t('strip.24h')}</span><FlipNum value={doneToday} className="val" />
      </span>
      <span className="stat" title={t('strip.iterTitle')}>
        <span className="lbl">{t('strip.iter')}</span><FlipNum value={iterToday} className="val" />
      </span>
      {failedTot > 0 && (
        <span className="stat" style={{ color: '#ffbac8' }} title={t('strip.failTitle')}>
          <span className="lbl">{t('strip.fail')}</span><FlipNum value={failedTot} className="val" />
        </span>
      )}
      {tail && (
        <>
          <span className="topbar-sep" />
          <span className="tail-ev" key={tail.id || tail.ts}>{humaniseEventShort(tail)}</span>
        </>
      )}
    </div>
  );
}

// ---------- Topbar ----------
function Topbar({ view, health, sseLive, onPause, onResume, onStop, onRestart, runState,
                 onNewProject, onImport, onEdits, onLaunchFree, onLaunchAgents, onQuickNote,
                 onClearRateLimit, projects, stats, events, claudeModel, onSetClaudeModel }) {
  const t = useT();
  const [moreOpen, setMoreOpen] = useState(false);
  const [modelOpen, setModelOpen] = useState(false);
  const [buildInfo, setBuildInfo] = useState(null);
  useEffect(() => {
    api.get('/build-info').then(setBuildInfo).catch(() => {});
  }, []);
  const crumbKey = {
    dashboard: 'crumb.dashboard', projects: 'crumb.projects', events: 'crumb.events', clients: 'crumb.clients',
    tasks: 'crumb.tasks', bugs: 'crumb.bugs', deadlines: 'crumb.deadlines',
    sessions: 'crumb.sessions', directives: 'crumb.directives', profiles: 'crumb.profiles',
    history: 'crumb.history', archive: 'crumb.archive', trash: 'crumb.trash', shutdown: 'crumb.shutdown', settings: 'crumb.settings',
  }[view];
  const crumb = crumbKey ? t(crumbKey) : (view.startsWith('project:') ? t('crumb.project') : view.toUpperCase());

  return (
    <header className="flex items-center gap-4 px-6 py-3 border-b" style={{ borderColor: 'rgba(6,182,212,.18)', background: 'rgba(3,6,14,.6)', backdropFilter: 'blur(10px)', position: 'relative', zIndex: 100 }}>
      <div className="display font-bold text-lg tracking-[.3em] flicker" style={{ color: '#34D399', textShadow: '0 0 10px rgba(34,211,238,.5)' }}>
        ::{crumb}
      </div>
      <div className="flex-1 mx-2 hidden md:block min-w-0">
        <TopbarLiveStrip projects={projects} stats={stats} events={events} runState={runState} />
      </div>
      <div className="flex items-center gap-2" style={{ position: 'relative' }}>
        {!health && (
          <span className="chip" style={{ borderColor: 'rgba(255,77,109,.6)', color: '#ff4d6d', background: 'rgba(255,77,109,.1)' }}>
            <span className="dot bad" />{t('topbar.offline')}
          </span>
        )}
        {health && (
          <span className="chip" style={sseLive ? { borderColor: 'rgba(134,239,172,.5)', color: '#86efac', background: 'rgba(134,239,172,.08)' } : { borderColor: 'rgba(123,163,189,.35)', color: '#7ba3bd' }}>
            <span className={'dot ' + (sseLive ? 'live' : '')} />
            {sseLive ? t('topbar.live') : t('topbar.nosse')}
          </span>
        )}
        {buildInfo && (
          <span className="mono" style={{ fontSize: 9, color: '#4a6780', userSelect: 'none' }}>
            v{buildInfo.version} · {buildInfo.time}
          </span>
        )}
        <button className="btn sm ghost" onClick={() => location.reload()} title={t('topbar.hardRefresh')} style={{ fontSize: 10, padding: '2px 7px' }}>⟳</button>
        <span className="topbar-sep" />
        <button className="btn sm primary corner-accent" onClick={onNewProject}>{t('topbar.newProject')}</button>
        <button className="btn sm corner-accent" onClick={onImport}>{t('topbar.import')}</button>
        <button className="btn sm corner-accent" style={{ borderColor: 'rgba(253,224,71,.55)', color: '#fde047' }} onClick={onEdits}>
          <Icon path={icons.edit} className="w-3 h-3" />{t('topbar.edits')}
        </button>
        <button className="btn sm corner-accent" style={{ borderColor: 'rgba(168,85,247,.55)', color: '#a855f7' }} onClick={onLaunchAgents} title={t('topbar.claudeAgentsTitle')}>
          <Icon path={icons.dash} className="w-3 h-3" />{t('topbar.claudeAgents')}
        </button>
        <div style={{ position: 'relative' }}>
          <button className="btn sm corner-accent" style={{ borderColor: 'rgba(168,85,247,.55)', color: '#a855f7', padding: '0 6px', minWidth: 0 }}
                  onClick={() => setModelOpen(o => !o)}
                  title={t('topbar.modelTitle', { model: claudeModel || 'default' })}>
            ▾ {claudeModel && claudeModel !== 'default' ? claudeModel : 'auto'}
          </button>
          {modelOpen && (
            <div style={{ position: 'absolute', right: 0, top: 'calc(100% + 4px)', background: 'rgba(7,12,26,.98)', border: '1px solid rgba(168,85,247,.4)', borderRadius: 4, padding: '6px 0', zIndex: 8000, minWidth: 160, boxShadow: '0 12px 40px rgba(0,0,0,.7)' }}>
              <div style={{ padding: '4px 10px', fontSize: 10, color: '#7ba3bd', textTransform: 'uppercase', letterSpacing: 1 }}>{t('topbar.modelHeader')}</div>
              {[
                { key: 'default', label: t('topbar.model.auto') },
                { key: 'sonnet', label: 'Sonnet' },
                { key: 'opus', label: 'Opus' },
                { key: 'haiku', label: 'Haiku' },
              ].map(opt => {
                const active = (claudeModel || 'default') === opt.key;
                return (
                  <div key={opt.key}
                       onClick={() => { onSetClaudeModel && onSetClaudeModel(opt.key); setModelOpen(false); }}
                       style={{ padding: '6px 12px', cursor: 'pointer', color: active ? '#a855f7' : '#cbd5e1', fontSize: 12, background: active ? 'rgba(168,85,247,.08)' : 'transparent' }}>
                    {active ? '● ' : '○ '}{opt.label}
                  </div>
                );
              })}
            </div>
          )}
        </div>
        <button className="btn sm corner-accent" style={{ borderColor: 'rgba(34,211,238,.55)', color: '#34D399' }} onClick={() => onLaunchFree('auto')} title={t('topbar.cliAutoTitle')}>
          <Icon path={icons.bolt} className="w-3 h-3" />{t('topbar.cliAuto')}
        </button>
        <span className="topbar-sep" />
        <span className="chip" title={t('topbar.runStateTitle')}>
          <span className={'dot ' + (runState === 'running' ? 'live' : (runState === 'paused' ? 'warn' : 'bad'))} />
          {runState === 'running' ? t('topbar.running') : runState === 'paused' ? t('topbar.paused') : (runState || t('topbar.idle'))}
        </span>
        <span className="topbar-sep" style={{ margin: '0 8px' }} />
        {runState === 'running' && <button className="btn sm yellow" onClick={onPause}><Icon path={icons.pause} className="w-3 h-3" />{t('topbar.pause')}</button>}
        {runState === 'paused' && <button className="btn sm primary" onClick={onResume}><Icon path={icons.play} className="w-3 h-3" />{t('topbar.resume')}</button>}
        <button className="btn sm" onClick={onStop}><Icon path={icons.stop} className="w-3 h-3" />{t('topbar.stop')}</button>
        <span className="topbar-sep" />
        <div style={{ position: 'relative' }}>
          <button className="btn sm" style={{ color: '#7ba3bd', borderColor: 'rgba(6,182,212,.2)' }} onClick={() => setMoreOpen(o => !o)} title={t('topbar.more')}>···</button>
          {moreOpen && (
            <div style={{ position: 'absolute', right: 0, top: 'calc(100% + 4px)', background: 'rgba(7,12,26,.98)', border: '1px solid rgba(6,182,212,.3)', borderRadius: 4, padding: '6px 0', zIndex: 8000, minWidth: 200, boxShadow: '0 12px 40px rgba(0,0,0,.7)' }}>
              <div className="dropdown-item" onClick={() => { setMoreOpen(false); onRestart(); }}>{t('topbar.restartServer')}</div>
              <div className="dropdown-item" onClick={() => { setMoreOpen(false); onQuickNote(); }}>{t('topbar.quickNote')}</div>
              <div style={{ borderTop: '1px solid rgba(6,182,212,.1)', margin: '4px 0' }} />
              <div className="dropdown-item" style={{ color: '#fde047' }} onClick={() => { setMoreOpen(false); onClearRateLimit(); }}>{t('topbar.clearLimit')}</div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

// ---------- Restart overlay ----------
function RestartOverlay({ phase }) {
  const t = useT();
  return (
    <div className="modal-bg" style={{ zIndex: 2000 }}>
      <div className="panel clip-cyber p-10 text-center" style={{ minWidth: 440, border: '1px solid rgba(253,224,71,.5)', boxShadow: '0 0 40px rgba(253,224,71,.25)' }}>
        <div className="display text-2xl tracking-widest neon-yellow mb-2">{t('restart.title')}</div>
        <div className="mono text-xs mb-6" style={{ color: '#7ba3bd' }}>{t('restart.subtitle')}</div>
        <div className="flex items-center justify-center gap-3 my-6">
          <div className="spinner" style={{ width: 18, height: 18, borderTopColor: '#fde047', borderColor: 'rgba(253,224,71,.25)' }} />
          <div className="mono text-sm neon-yellow">{phase === 'waiting' ? t('restart.waiting') : t('restart.stopping')}</div>
        </div>
        <div className="mono text-[10px]" style={{ color: '#4a6780' }}>{t('restart.note')}</div>
      </div>
    </div>
  );
}
