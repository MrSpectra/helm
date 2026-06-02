// core/web/src/views/deadlines.jsx
// Global scope React. No ESM.

function DeadlinesView({ projects }) {
  const [deadlines, setDeadlines] = useState([]);
  const [loading, setLoading] = useState(true);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [agentInput, setAgentInput] = useState('');
  const [agentBusy, setAgentBusy] = useState(false);

  const TAGS = ['встреча', 'дедлайн', 'релиз', 'оплата', 'отчёт', 'звонок', 'другое'];
  const TAG_COLORS = { встреча: '#fde047', дедлайн: '#f43f5e', релиз: '#4ade80', оплата: '#fb923c', отчёт: '#34D399', звонок: '#a855f7', другое: '#7ba3bd' };

  const load = () => {
    setLoading(true);
    api.get('/deadlines?limit=50').then(r => { setDeadlines(r || []); setLoading(false); }).catch(() => setLoading(false));
  };
  useEffect(load, []);

  const agentPlan = async () => {
    const text = agentInput.trim();
    if (!text || agentBusy) return;
    setAgentBusy(true);
    try {
      const r = await api.post('/chat/message', {
        message: `Разбери этот текст и создай дедлайны через Helm API POST /deadlines. Текст: "${text}". Верни JSON массив [{title, due_at (unix), tag}] и СОЗДАЙ каждый через API.`
      });
      toast('Агент разобрал текст: ' + (r.response || '').slice(0, 80), 'info');
      setAgentInput('');
      setTimeout(load, 1000);
    } catch (e) {
      toast('ошибка агента: ' + (e.message || String(e)), 'danger');
    } finally {
      setAgentBusy(false);
    }
  };

  const toggleDone = async (dl) => {
    try {
      await api.patch('/deadlines/' + dl.id, { done: dl.done ? 0 : 1 });
      load();
    } catch (e) {
      toast('ошибка: ' + e.message, 'danger');
    }
  };

  const fmtDate = (ts) => {
    if (!ts) return '-';
    const d = new Date(ts * 1000);
    const now = new Date();
    const diffDays = Math.round((d - now) / 86400000);
    const timeStr = d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
    const dateStr = d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' });
    const urgent = diffDays <= 0 ? '#f43f5e' : diffDays <= 1 ? '#fb923c' : diffDays <= 3 ? '#fde047' : '#4ade80';
    return { dateStr, timeStr, diffDays, urgent };
  };

  const pending = deadlines.filter(d => !d.done);
  const done = deadlines.filter(d => d.done);

  return (
    <div className="p-6">
      <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', marginBottom: 14 }}>
        <div>
          <h1 className="display text-2xl font-black tracking-widest neon-teal">ДЕДЛАЙНЫ</h1>
          <p className="mono text-xs mt-1" style={{ color: '#4a6780' }}>
            {pending.length} активных · {done.length} выполнено · Google Calendar (скоро)
          </p>
        </div>
        <button className="btn primary" onClick={() => { setEditing(null); setFormOpen(true); }}>+ ДЕДЛАЙН</button>
      </div>

      {/* Claude Agent input */}
      <div className="panel" style={{ padding: '12px 14px', marginBottom: 14, borderColor: 'rgba(168,85,247,.2)' }}>
        <div className="display text-xs tracking-widest mb-2" style={{ color: '#a855f7', letterSpacing: 3 }}>⚡ СКАЗАТЬ АГЕНТУ</div>
        <div style={{ display: 'flex', gap: 8 }}>
          <input
            value={agentInput}
            onChange={e => setAgentInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && agentPlan()}
            placeholder="'Встреча с Максом 5 мая 16:00' или 'сдать проект к пятнице' - агент создаст дедлайны"
            style={{ flex: 1, background: 'rgba(168,85,247,.05)', border: '1px solid rgba(168,85,247,.2)', borderRadius: 2, padding: '7px 10px', color: '#c6e4f5', fontFamily: "'Courier New', monospace", fontSize: 11 }}
            disabled={agentBusy}
          />
          <button onClick={agentPlan} disabled={agentBusy || !agentInput.trim()}
            style={{ padding: '6px 14px', fontSize: 10, border: '1px solid rgba(168,85,247,.4)', background: 'rgba(168,85,247,.08)', color: '#a855f7', cursor: 'pointer', borderRadius: 2, letterSpacing: 1 }}>
            {agentBusy ? <span className="spinner"/> : '↑ ПЛАН'}
          </button>
        </div>
        <div className="mono" style={{ fontSize: 9, color: '#4a6780', marginTop: 6 }}>
          Агент (Claude CLI) разберёт текст и создаст дедлайны. Поддерживает даты, времена, повторения.
        </div>
      </div>

      {/* Pending deadlines */}
      {pending.length > 0 && (
        <div className="panel" style={{ marginBottom: 12 }}>
          <div className="panel-head">
            <div className="display text-xs tracking-widest neon-teal">АКТИВНЫЕ</div>
            <span className="chip" style={{ borderColor: 'rgba(244,63,94,.3)', color: '#f43f5e' }}>{pending.length}</span>
          </div>
          {pending.map(dl => {
            const fmt = fmtDate(dl.due_at);
            const tagColor = TAG_COLORS[dl.tag] || '#7ba3bd';
            return (
              <div key={dl.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 16px', borderBottom: '1px solid rgba(34,211,238,.04)' }}>
                <button onClick={() => toggleDone(dl)} style={{ width: 18, height: 18, borderRadius: 3, border: '1px solid rgba(34,211,238,.3)', background: 'transparent', cursor: 'pointer', flexShrink: 0 }}/>
                {fmt?.dateStr ? (
                  <div style={{ textAlign: 'center', flexShrink: 0, width: 44 }}>
                    <div className="mono font-black" style={{ fontSize: 18, color: fmt.urgent, lineHeight: 1 }}>
                      {new Date(dl.due_at * 1000).getDate()}
                    </div>
                    <div className="mono" style={{ fontSize: 8, color: '#3a5a7a' }}>{fmt.timeStr}</div>
                  </div>
                ) : <div style={{ width: 44, flexShrink: 0 }}/>}
                <div style={{ flex: 1 }}>
                  <div style={{ fontSize: 12, color: '#c6e4f5' }}>{dl.title}</div>
                  {fmt?.diffDays !== undefined && (
                    <div className="mono" style={{ fontSize: 9, color: fmt.urgent, marginTop: 2 }}>
                      {fmt.diffDays < 0 ? `просрочено на ${Math.abs(fmt.diffDays)} дн` : fmt.diffDays === 0 ? 'сегодня' : fmt.diffDays === 1 ? 'завтра' : `через ${fmt.diffDays} дн`}
                    </div>
                  )}
                </div>
                {dl.tag && <span className="chip" style={{ borderColor: tagColor + '44', color: tagColor, fontSize: 9 }}>{dl.tag}</span>}
                <button className="btn sm" onClick={() => { setEditing(dl); setFormOpen(true); }} style={{ fontSize: 9, opacity: .5 }}>✎</button>
              </div>
            );
          })}
        </div>
      )}

      {/* Done deadlines */}
      {done.length > 0 && (
        <div className="panel" style={{ opacity: .6 }}>
          <div className="panel-head">
            <div className="display text-xs" style={{ color: '#3a5a7a', letterSpacing: 3 }}>ВЫПОЛНЕНО</div>
            <span className="chip">{done.length}</span>
          </div>
          {done.slice(0, 10).map(dl => (
            <div key={dl.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '7px 16px', borderBottom: '1px solid rgba(34,211,238,.03)' }}>
              <button onClick={() => toggleDone(dl)} style={{ width: 18, height: 18, borderRadius: 3, border: '1px solid #4ade80', background: 'rgba(74,222,128,.1)', cursor: 'pointer', flexShrink: 0, color: '#4ade80', fontSize: 11, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>✓</button>
              <span style={{ flex: 1, fontSize: 11, color: '#4a6780', textDecoration: 'line-through' }}>{dl.title}</span>
            </div>
          ))}
        </div>
      )}

      {formOpen && (
        <DeadlineModal deadline={editing} tags={TAGS} tagColors={TAG_COLORS} projects={projects} onClose={() => setFormOpen(false)} onSaved={() => { setFormOpen(false); load(); }}/>
      )}
    </div>
  );
}

function DeadlineModal({ deadline, tags, tagColors, projects, onClose, onSaved }) {
  const [title, setTitle] = useState(deadline?.title || '');
  const [dueDate, setDueDate] = useState(deadline?.due_at ? new Date(deadline.due_at * 1000).toISOString().slice(0, 16) : '');
  const [tag, setTag] = useState(deadline?.tag || '');
  const [projectId, setProjectId] = useState(deadline?.project_id || '');
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (!title.trim()) { toast('введи название', 'warn'); return; }
    setBusy(true);
    const body = {
      title: title.trim(),
      due_at: dueDate ? new Date(dueDate).getTime() / 1000 : null,
      tag, project_id: projectId ? parseInt(projectId) : null,
    };
    try {
      if (deadline?.id) { await api.patch('/deadlines/' + deadline.id, body); toast('дедлайн обновлён'); }
      else { await api.post('/deadlines', body); toast('дедлайн добавлен'); }
      onSaved();
    } catch (e) { toast('ошибка: ' + e.message, 'danger'); }
    finally { setBusy(false); }
  };

  const del = async () => {
    if (!deadline?.id || !confirm('Удалить?')) return;
    try { await api.delete('/deadlines/' + deadline.id); toast('удалено', 'warn'); onSaved(); }
    catch (e) { toast('ошибка: ' + e.message, 'danger'); }
  };

  const activeProjects = (projects || []).filter(p => !p.deleted_at);
  return (
    <div className="modal-bg" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal clip-cyber" style={{ minWidth: 460 }}>
        <div className="display text-lg tracking-widest neon-teal mb-1">{deadline ? '::РЕДАКТИРОВАТЬ' : '::НОВЫЙ ДЕДЛАЙН'}</div>
        <label>название *</label>
        <input value={title} onChange={e => setTitle(e.target.value)} placeholder="Встреча с клиентом" className="mb-3" autoFocus/>
        <label>дата и время</label>
        <input type="datetime-local" value={dueDate} onChange={e => setDueDate(e.target.value)} className="mb-3"/>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <div>
            <label>тег</label>
            <select value={tag} onChange={e => setTag(e.target.value)} style={{ width: '100%' }} className="mb-3">
              <option value="">без тега</option>
              {tags.map(t => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <div>
            <label>проект (опц.)</label>
            <select value={projectId} onChange={e => setProjectId(e.target.value)} style={{ width: '100%' }} className="mb-3">
              <option value="">-</option>
              {activeProjects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </div>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>{deadline && <button className="btn sm" onClick={del} style={{ borderColor: 'rgba(244,63,94,.4)', color: '#f43f5e' }}>удалить</button>}</div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="btn" onClick={onClose}>отмена</button>
            <button className="btn primary" onClick={save} disabled={busy}>{busy ? <span className="spinner"/> : 'сохранить'}</button>
          </div>
        </div>
      </div>
    </div>
  );
}
