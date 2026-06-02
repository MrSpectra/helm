// ── app.jsx ─────────────────────────────────────────
// Root React app. Runs in global script scope (no ESM). Views and components
// are loaded as separate <script type="text/babel"> tags in index.html and live
// on the global scope: Dashboard, ProjectsList, ProjectView, ClientsView,
// DeadlinesView, EventsView, Settings, ShutdownView, BugsView, TasksView,
// SessionsView, DirectivesView, ProfilesView, HistoryView, TrashView, ArchiveView,
// Sidebar, Topbar, RestartOverlay, CommandPalette, ThemeBuilder.

class ViewErrorBoundary extends React.Component {
  constructor(props) { super(props); this.state = { err: null, info: null }; }
  componentDidCatch(err, info) { this.setState({ err: err, info: info }); }
  render() {
    if (this.state.err) {
      return (
        <div style={{ padding: '32px', fontFamily: 'monospace', color: '#ff4d6d', background: '#03060e', minHeight: '200px' }}>
          <div style={{ fontSize: '18px', marginBottom: '12px' }}>{t('error.renderTitle')}</div>
          <div style={{ color: '#fde047', marginBottom: '8px' }}>{String(this.state.err)}</div>
          <pre style={{ fontSize: '11px', color: '#7ba3bd', whiteSpace: 'pre-wrap', maxHeight: '300px', overflow: 'auto' }}>
            {this.state.info && this.state.info.componentStack}
          </pre>
          <button onClick={() => this.setState({ err: null, info: null })}
                  style={{ marginTop: '16px', padding: '6px 16px', background: 'transparent', border: '1px solid #ff4d6d', color: '#ff4d6d', cursor: 'pointer', fontFamily: 'monospace' }}>
            {t('error.retry')}
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

function App() {
  const t = useT();
  // ref на актуальный t для коллбэков в effect с deps [] (SSE) - чтобы тосты
  // переводились на текущий язык без переподписки на поток.
  const tRef = useRef(t);
  useEffect(() => { tRef.current = t; }, [t]);
  const [view, setViewRaw] = useState('dashboard');
  const [projects, setProjects] = useState([]);
  const [events, setEvents] = useState([]);
  const [stats, setStats] = useState(null);
  const [health, setHealth] = useState(null);
  const [sseLive, setSseLive] = useState(false);
  const [runState, setRunState] = useState('idle');
  const [directivesPending, setDirectivesPending] = useState(0);
  const [trashCount, setTrashCount] = useState(0);
  const [archivedCount, setArchivedCount] = useState(0);
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [ingestOpen, setIngestOpen] = useState(false);
  const [editsOpen, setEditsOpen] = useState(false);
  const [quickNoteOpen, setQuickNoteOpen] = useState(false);
  const [restartPhase, setRestartPhase] = useState(null);
  const [rateLimit, setRateLimit] = useState(null);
  const [claudeModel, setClaudeModel] = useState('default');
  useEffect(() => {
    api.get('/edits/setting/claude-model').then(r => {
      if (r && r.model) setClaudeModel(r.model);
    }).catch(() => {});
  }, []);
  const ssePrevLive = useRef(false);
  const [cmdkOpen, setCmdkOpen] = useState(false);
  const [themeBuilderOpen, setThemeBuilderOpen] = useState(false);

  // Глобальная навигация между вкладками через CustomEvent
  useEffect(() => {
    const handler = (e) => { if (e.detail?.tab) setViewRaw(e.detail.tab); };
    window.addEventListener('helm:navigate', handler);
    return () => window.removeEventListener('helm:navigate', handler);
  }, []);

  const [crtOn, setCrtOn] = useState(() => localStorage.getItem('helm_crt') === '1');
  useEffect(() => {
    document.documentElement.classList.toggle('crt-on', crtOn);
    localStorage.setItem('helm_crt', crtOn ? '1' : '0');
  }, [crtOn]);

  // view transition с glitch-эффектом
  const setView = useCallback((v) => {
    setViewRaw(v);
    const main = document.querySelector('main.flex-1');
    if (main) {
      main.classList.remove('view-glitch');
      void main.offsetWidth;
      main.classList.add('view-glitch');
      setTimeout(() => main.classList.remove('view-glitch'), 260);
    }
  }, []);

  // Cmd+K / Ctrl+K -> Command Palette, Alt+1..9 -> Sidebar nav, "?" -> hints
  useEffect(() => {
    const onKey = (e) => {
      const tag = (e.target && e.target.tagName) || '';
      const typing = tag === 'INPUT' || tag === 'TEXTAREA' || e.target?.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCmdkOpen(o => !o);
        return;
      }
      if (!typing && e.altKey && /^[1-9]$/.test(e.key)) {
        const nodes = document.querySelectorAll('[data-hk="' + e.key + '"]');
        if (nodes.length) { e.preventDefault(); nodes[0].click(); }
        return;
      }
      if (!typing && !e.metaKey && !e.ctrlKey && !e.altKey && (e.key === '?' || e.key === '/')) {
        e.preventDefault();
        document.documentElement.classList.toggle('show-hk');
      }
      if (e.key === 'Escape') document.documentElement.classList.remove('show-hk');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Initial loads
  useEffect(() => {
    const load = () => {
      api.get('/projects').then(setProjects).catch(() => {});
      api.get('/health').then(h => { setHealth(h); if (h?.run_state) setRunState(h.run_state); }).catch(() => {});
      api.get('/stats?days=1').then(setStats).catch(() => {});
      api.get('/directives').then(r => setDirectivesPending((r || []).filter(d => d.status === 'pending').length)).catch(() => {});
      api.get('/projects?include_deleted=true').then(r => {
        const all = r || [];
        setTrashCount(all.filter(p => p.deleted_at).length);
        setArchivedCount(all.filter(p => !p.deleted_at && p.project_status === 'archived').length);
      }).catch(() => {});
      api.get('/rate-limit/state').then(setRateLimit).catch(() => {});
    };
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  // SSE event stream
  useEffect(() => {
    const es = new EventSource('/events/stream');
    es.onopen = () => {
      if (ssePrevLive.current) { setTimeout(() => location.reload(), 1500); return; }
      ssePrevLive.current = true;
      setSseLive(true);
    };
    es.onerror = () => { setSseLive(false); };
    es.onmessage = (m) => {
      try {
        const raw = JSON.parse(m.data);
        const ev = {
          ...raw,
          type: raw.type || raw.kind || 'log',
          kind: raw.type || raw.kind || 'log',
          ts: raw.ts || raw.timestamp || Date.now() / 1000,
          payload: raw.payload || raw.data || {},
        };
        if (ev.type === 'hello') return;
        if (ev.type === 'file_changed') { setTimeout(() => location.reload(), 300); return; }
        setEvents(prev => [ev, ...prev].slice(0, 300));
        if (ev.type.startsWith('project.') || ev.type.startsWith('task.')) {
          api.get('/projects').then(setProjects).catch(() => {});
        }
        if (ev.type.startsWith('control.')) {
          api.get('/health').then(h => { setHealth(h); if (h?.run_state) setRunState(h.run_state); });
        }
        if (ev.type.startsWith('rate_limit.')) {
          api.get('/rate-limit/state').then(setRateLimit).catch(() => {});
          if (ev.type === 'rate_limit.hit') toast(tRef.current('toast.rateLimitHit'), 'warn');
          if (ev.type === 'rate_limit.reset') toast(tRef.current('toast.rateLimitReset'));
        }
        if (ev.type === 'task.failed') {
          toast(tRef.current('toast.taskFailed', { title: ev.payload?.title || ev.payload?.error || tRef.current('toast.taskFailedFallback') }), 'danger');
        }
      } catch {}
    };
    return () => es.close();
  }, []);

  const onPause = () => api.post('/control/pause').then(() => { toast(t('toast.paused'), 'warn'); setRunState('paused'); });
  const onResume = () => api.post('/control/resume').then(() => { toast(t('toast.resumed')); setRunState('idle'); });
  const onStop = () => api.post('/control/stop-after-current').then(() => { toast(t('toast.stopAfter'), 'warn'); setRunState('stopping'); });
  const onClearRateLimit = async () => {
    try {
      await api.post('/rate-limit/clear');
      toast(t('toast.limitCleared'));
      const s = await api.get('/rate-limit/state');
      setRateLimit(s);
    } catch {}
  };
  const onRestart = async () => {
    if (restartPhase) return;
    setRestartPhase('restarting');
    try { await api.post('/control/restart'); } catch { /* соединение оборвётся - нормально */ }
    setRestartPhase('waiting');
    const started = Date.now();
    const poll = async () => {
      if (Date.now() - started > 90000) {
        toast(t('toast.restartManual'), 'danger');
        setRestartPhase(null);
        return;
      }
      try {
        const r = await fetch('/health', { cache: 'no-store' });
        if (r.ok) { setTimeout(() => location.reload(), 1000); return; }
      } catch { /* сервер ещё не поднялся */ }
      setTimeout(poll, 300);
    };
    setTimeout(poll, 3000);
  };

  const activeProject = useMemo(() => {
    if (!view.startsWith('project:')) return null;
    const id = parseInt(view.split(':')[1], 10);
    return projects.find(p => p.id === id);
  }, [view, projects]);

  // Command palette items
  const cmdkItems = useMemo(() => {
    const navK = t('cmdk.kind.nav'), actK = t('cmdk.kind.action'), themeK = t('cmdk.kind.theme');
    const nav = [
      { key: 'nav:dashboard', kind: navK, label: t('nav.dashboard'), icon: icons.dash, action: () => setView('dashboard') },
      { key: 'nav:projects', kind: navK, label: t('nav.projects'), icon: icons.folder, action: () => setView('projects') },
      { key: 'nav:clients', kind: navK, label: t('nav.clients'), icon: icons.orders, action: () => setView('clients') },
      { key: 'nav:bugs', kind: navK, label: t('nav.bugs'), icon: icons.activity, action: () => setView('bugs') },
      { key: 'nav:deadlines', kind: navK, label: t('nav.deadlines'), icon: icons.clock, action: () => setView('deadlines') },
      { key: 'nav:events', kind: navK, label: t('nav.events'), icon: icons.bolt, action: () => setView('events') },
      { key: 'nav:sessions', kind: navK, label: t('nav.sessions'), icon: icons.clock, action: () => setView('sessions') },
      { key: 'nav:directives', kind: navK, label: t('nav.directives'), icon: icons.bolt, action: () => setView('directives') },
      { key: 'nav:profiles', kind: navK, label: t('nav.profiles'), icon: icons.tuning, action: () => setView('profiles') },
      { key: 'nav:history', kind: navK, label: t('nav.history'), icon: icons.history, action: () => setView('history') },
      { key: 'nav:archive', kind: navK, label: t('nav.archive'), icon: icons.folder, action: () => setView('archive') },
      { key: 'nav:trash', kind: navK, label: t('nav.trash'), icon: icons.trash, action: () => setView('trash') },
      { key: 'nav:settings', kind: navK, label: t('nav.settings'), icon: icons.settings, action: () => setView('settings') },
      { key: 'nav:shutdown', kind: navK, label: t('nav.shutdown'), icon: icons.power, action: () => setView('shutdown') },
    ];
    const act = [
      { key: 'act:new', kind: actK, label: t('cmdk.act.new'), icon: icons.plus, action: () => setNewProjectOpen(true) },
      { key: 'act:import', kind: actK, label: t('cmdk.act.import'), icon: icons.upload, action: () => setIngestOpen(true) },
      { key: 'act:pause', kind: actK, label: t('cmdk.act.pause'), icon: icons.pause, action: onPause },
      { key: 'act:resume', kind: actK, label: t('cmdk.act.resume'), icon: icons.play, action: onResume },
      { key: 'act:stop', kind: actK, label: t('cmdk.act.stop'), icon: icons.stop, action: onStop },
      { key: 'act:restart', kind: actK, label: t('cmdk.act.restart'), icon: icons.refresh, action: onRestart },
      { key: 'act:crt', kind: themeK, label: t(crtOn ? 'cmdk.act.crtOff' : 'cmdk.act.crtOn'), icon: icons.chip, action: () => setCrtOn(x => !x) },
      { key: 'act:theme', kind: themeK, label: t('cmdk.act.themeEditor'), icon: icons.tuning, action: () => setThemeBuilderOpen(true) },
      { key: 'theme:teal', kind: themeK, label: t('cmdk.theme.teal'), icon: icons.tuning, action: () => { document.documentElement.setAttribute('data-theme', 'teal'); localStorage.setItem('helm_theme', 'teal'); } },
      { key: 'theme:yellow', kind: themeK, label: t('cmdk.theme.yellow'), icon: icons.tuning, action: () => { document.documentElement.setAttribute('data-theme', 'yellow'); localStorage.setItem('helm_theme', 'yellow'); } },
      { key: 'theme:red', kind: themeK, label: t('cmdk.theme.red'), icon: icons.tuning, action: () => { document.documentElement.setAttribute('data-theme', 'red'); localStorage.setItem('helm_theme', 'red'); } },
      { key: 'theme:purple', kind: themeK, label: t('cmdk.theme.purple'), icon: icons.tuning, action: () => { document.documentElement.setAttribute('data-theme', 'purple'); localStorage.setItem('helm_theme', 'purple'); } },
    ];
    const proj = (projects || []).filter(p => !p.archived_at && !p.deleted_at).map(p => ({
      key: 'proj:' + p.id, kind: t('cmdk.kind.project'),
      label: p.name,
      keywords: p.path || '',
      icon: icons.folder,
      action: () => setView('project:' + p.id),
    }));
    return [...nav, ...act, ...proj];
  }, [projects, crtOn, setView, t]);

  const VIEW_MAP = {
    dashboard: () => <Dashboard projects={projects} stats={stats} events={events} rateLimit={rateLimit} onOpenProject={(id) => setView('project:' + id)} />,
    projects: () => <ProjectsList projects={projects} onOpen={(id) => setView('project:' + id)} onNew={() => setNewProjectOpen(true)} onReload={() => api.get('/projects').then(setProjects)} />,
    clients: () => <ClientsView />,
    bugs: () => <BugsView projects={projects} />,
    deadlines: () => <DeadlinesView projects={projects} />,
    events: () => <EventsView projects={projects} />,
    sessions: () => <SessionsView projects={projects} />,
    directives: () => <DirectivesView />,
    profiles: () => <ProfilesView />,
    settings: () => <Settings health={health} onRestart={onRestart} rateLimit={rateLimit} onClearRateLimit={onClearRateLimit} />,
    shutdown: () => <ShutdownView />,
    tasks: () => <TasksView projects={projects} />,
    history: () => <HistoryView />,
    trash: () => <TrashView onRestore={() => api.get('/projects').then(setProjects)} />,
    archive: () => <ArchiveView onChanged={() => api.get('/projects').then(setProjects)} onOpen={(id) => setView('project:' + id)} />,
  };

  let content;
  if (view.startsWith('project:') && activeProject) {
    content = <ProjectView project={activeProject} onBack={() => setView('projects')} />;
  } else {
    const factory = VIEW_MAP[view] || VIEW_MAP['dashboard'];
    content = factory();
  }

  return (
    <div className="flex min-h-screen">
      <Sidebar view={view} setView={setView}
               projects={projects}
               directivesPending={directivesPending}
               trashCount={trashCount}
               archivedCount={archivedCount}
               liveLive={sseLive}
               onOpenThemeBuilder={() => setThemeBuilderOpen(true)}
               onToggleCRT={() => setCrtOn(x => !x)}
               crtOn={crtOn}
               onOpenCmdK={() => setCmdkOpen(true)} />
      <main className="flex-1 min-w-0 flex flex-col">
        <Topbar view={view} health={health} sseLive={sseLive}
                runState={runState}
                projects={projects} stats={stats} events={events}
                onClearRateLimit={onClearRateLimit}
                onNewProject={() => setNewProjectOpen(true)}
                onImport={() => setIngestOpen(true)}
                onEdits={() => setEditsOpen(true)}
                onQuickNote={() => setQuickNoteOpen(true)}
                claudeModel={claudeModel}
                onSetClaudeModel={async (m) => {
                  const prev = claudeModel;
                  setClaudeModel(m);
                  try {
                    await api.post('/edits/setting/claude-model', { model: m });
                    toast(t('toast.modelSet', { model: m }), 'info');
                  } catch (e) {
                    setClaudeModel(prev);
                    toast(t('toast.modelFailed', { error: (e.message || e) }), 'danger');
                  }
                }}
                onLaunchFree={async (mode = '') => {
                  try {
                    const r = await api.post('/edits/launch-free', { model: claudeModel, mode });
                    const label = mode === 'ultra' ? t('label.ultracode') : mode === 'auto' ? t('label.cliAuto') : t('label.cli');
                    toast(t('toast.cliLaunched', { label, path: (r.path ? ' · ' + r.path : '') }), 'info');
                  } catch (e) {
                    toast(t('toast.cliFailed', { error: (e.message || e) }), 'danger');
                  }
                }}
                onLaunchAgents={async () => {
                  try {
                    const r = await api.post('/edits/launch-agents', { model: claudeModel });
                    toast(t('toast.agentsLaunched', { path: (r.path ? ' · ' + r.path : '') }), 'info');
                  } catch (e) {
                    toast(t('toast.agentsFailed', { error: (e.message || e) }), 'danger');
                  }
                }}
                onPause={onPause} onResume={onResume} onStop={onStop} onRestart={onRestart} />
        <div className="flex-1 min-h-0 overflow-auto">
          <ViewErrorBoundary key={view}>
            {content}
          </ViewErrorBoundary>
        </div>
      </main>

      {newProjectOpen && <NewProjectModal onClose={() => setNewProjectOpen(false)} onCreated={(p) => {
        setNewProjectOpen(false);
        toast(t('toast.projectCreated'), 'info');
        api.get('/projects').then(setProjects);
        setView('project:' + p.id);
      }} />}

      {ingestOpen && <IngestModal
        projects={projects}
        onClose={() => setIngestOpen(false)}
        onCreated={(r) => {
          setIngestOpen(false);
          api.get('/projects').then(setProjects);
          if (r && r.project_id) setView('project:' + r.project_id);
        }} />}

      {editsOpen && <EditsModal projects={projects} onClose={() => setEditsOpen(false)} />}

      {quickNoteOpen && <QuickNoteModal onClose={() => setQuickNoteOpen(false)} />}

      {restartPhase && <RestartOverlay phase={restartPhase} />}

      <CommandPalette open={cmdkOpen} onClose={() => setCmdkOpen(false)} items={cmdkItems} onNavigate={(v) => { setView(v); setCmdkOpen(false); }} />
      <ThemeBuilder open={themeBuilderOpen} onClose={() => setThemeBuilderOpen(false)} />
    </div>
  );
}

// ---------- Mount ----------
ReactDOM.createRoot(document.getElementById('app')).render(
  <LanguageProvider>
    <App />
  </LanguageProvider>
);
