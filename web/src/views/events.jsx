// core/web/src/views/events.jsx
// Работает в global script scope (НЕ ESM)

function EventsView({ projects }) {
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedTypes, setSelectedTypes] = useState([]);
  const [projectFilter, setProjectFilter] = useState('');
  const [sseLive, setSseLive] = useState(false);

  const TYPE_FILTERS = [
    { key: 'task.done,task.finished', label: '✓ done',    color: '#4ade80' },
    { key: 'task.failed',             label: '✗ fail',    color: '#ff4d6d' },
    { key: 'commit',                  label: 'commit',    color: '#34D399' },
    { key: 'session.started,session.closed', label: 'сессии', color: '#fde047' },
    { key: 'directive.created',       label: 'директивы', color: '#a78bfa' },
  ];

  const load = async () => {
    try {
      const params = new URLSearchParams({ limit: 200 });
      if (selectedTypes.length) params.set('types', selectedTypes.join(','));
      if (projectFilter) params.set('project_id', projectFilter);
      const data = await api.get('/events?' + params.toString());
      setEvents(data || []);
    } catch {}
    finally { setLoading(false); }
  };

  useEffect(() => { load(); }, [selectedTypes.join(','), projectFilter]);

  useEffect(() => {
    const es = new EventSource('/events/stream');
    es.onopen = () => setSseLive(true);
    es.onerror = () => setSseLive(false);
    es.onmessage = (m) => {
      try {
        const ev = JSON.parse(m.data);
        if (ev.type === 'hello') return;
        const norm = { ...ev, type: ev.type || ev.kind || 'log', kind: ev.type || ev.kind || 'log', ts: ev.ts || ev.timestamp || 0, payload: ev.payload || ev.data || {} };
        setEvents(prev => [norm, ...prev].slice(0, 300));
      } catch {}
    };
    return () => es.close();
  }, []);

  const toggleType = (key) => {
    setSelectedTypes(prev => {
      if (prev.includes(key)) return prev.filter(k => k !== key);
      return [...prev, key];
    });
  };

  const EVT = {
    'task.done':     { icon: '✓', color: '#4ade80' },
    'task.finished': { icon: '✓', color: '#4ade80' },
    'task.failed':   { icon: '✗', color: '#ff4d6d' },
    'task.started':  { icon: '▶', color: '#fde047' },
    'task.created':  { icon: '+', color: '#34D399' },
    'commit':        { icon: '⬦', color: '#34D399' },
    'session.started': { icon: '◉', color: '#fde047' },
    'session.closed':  { icon: '◎', color: '#7ba3bd' },
    'directive.created': { icon: '!', color: '#a78bfa' },
    'rate_limit.hit': { icon: '🚫', color: '#ff4d6d' },
  };

  const fmtTime = (ts) => {
    if (!ts) return '--:--';
    const d = new Date(ts * 1000);
    const p = n => String(n).padStart(2, '0');
    return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  };

  const projName = (id) => (projects || []).find(p => p.id === id)?.name || (id ? `#${id}` : '');

  const describe = (ev) => {
    const p = ev.payload || ev.data || {};
    return p.title || p.name || p.message || p.reason || p.text || '';
  };

  const filtered = events.filter(ev => {
    if (!selectedTypes.length) return true;
    return selectedTypes.some(f => f.split(',').includes(ev.type || ev.kind));
  }).filter(ev => {
    if (!projectFilter) return true;
    return String(ev.project_id) === String(projectFilter);
  });

  const activeProjects = (projects || []).filter(p => !p.deleted_at);

  return (
    <div className="p-6" style={{ maxWidth: 900 }}>
      <div className="flex items-center justify-between mb-5">
        <div>
          <h1 className="display text-2xl font-black tracking-widest neon-teal">СОБЫТИЯ</h1>
          <p className="mono text-xs mt-1" style={{ color: '#7ba3bd' }}>
            {sseLive
              ? <span style={{ color: '#4ade80' }}>● LIVE</span>
              : <span style={{ color: '#4a6780' }}>○ нет SSE</span>
            }
            {' · '}{filtered.length} событий
          </p>
        </div>
        <button className="btn sm" onClick={load}>↻ обновить</button>
      </div>

      <div className="flex gap-2 mb-4 flex-wrap items-center">
        <button
          className={'btn sm ' + (!selectedTypes.length ? 'primary' : '')}
          onClick={() => setSelectedTypes([])}>
          все
        </button>
        {TYPE_FILTERS.map(f => (
          <button
            key={f.key}
            className={'btn sm ' + (selectedTypes.includes(f.key) ? 'primary' : '')}
            style={selectedTypes.includes(f.key) ? { borderColor: f.color, color: f.color, background: f.color + '18' } : {}}
            onClick={() => toggleType(f.key)}>
            {f.label}
          </button>
        ))}
        <div style={{ width: 1, height: 20, background: 'rgba(6,182,212,.2)', margin: '0 4px' }}/>
        <select
          value={projectFilter}
          onChange={e => setProjectFilter(e.target.value)}
          style={{ background: 'rgba(7,12,26,.8)', border: '1px solid rgba(6,182,212,.25)', color: '#c6e4f5', borderRadius: 4, padding: '3px 8px', fontSize: 11 }}>
          <option value="">все проекты</option>
          {activeProjects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </div>

      <div className="panel" style={{ overflow: 'hidden' }}>
        {loading && (
          <div className="p-8 text-center mono text-xs" style={{ color: '#4a6780' }}>&gt; загружаю...</div>
        )}
        {!loading && filtered.length === 0 && (
          <div className="p-8 text-center mono text-xs" style={{ color: '#4a6780' }}>&gt; событий нет</div>
        )}
        {filtered.map((ev, i) => {
          const meta = EVT[ev.type || ev.kind] || { icon: '·', color: '#7ba3bd' };
          const detail = describe(ev);
          const pname = projName(ev.project_id);
          return (
            <div key={ev.id || i}
                 className="flex gap-3 items-center px-4 py-2 border-b"
                 style={{ borderColor: 'rgba(6,182,212,.05)' }}>
              <span className="mono flex-shrink-0" style={{ color: '#4a6780', width: 50, fontSize: 10 }}>
                {fmtTime(ev.ts || ev.timestamp)}
              </span>
              <span className="flex-shrink-0 w-4 text-center font-bold" style={{ color: meta.color, fontSize: 12 }}>
                {meta.icon}
              </span>
              <span className="flex-1 truncate text-xs">
                <span style={{ color: meta.color }}>{(ev.type || ev.kind || '').replace('.', ' ')}</span>
                {detail && <span style={{ color: '#7ba3bd' }}> - {detail}</span>}
              </span>
              {pname && (
                <span className="mono flex-shrink-0" style={{ color: '#4a6780', fontSize: 10 }}>{pname}</span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
