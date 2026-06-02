// IngestModal - global scope component
// Зависимости: useState, useEffect, api, toast, Icon, icons (все доступны глобально)

function IngestModal({ onClose, onCreated, projects }) {
  const [text, setText] = useState('');
  const [target, setTarget] = useState('new'); // 'new' | 'existing'
  const [projectId, setProjectId] = useState('');
  const [projectName, setProjectName] = useState('');
  const [defaultPriority, setDefaultPriority] = useState(3);
  const [smartSplit, setSmartSplit] = useState(true);
  const [busy, setBusy] = useState(false);
  const activeProjects = (projects || []).filter(p => !p.archived_at);

  const submit = async () => {
    if (!text.trim()) { toast('вставь сначала текст', 'warn'); return; }
    if (target === 'existing' && !projectId) { toast('выбери проект', 'warn'); return; }
    setBusy(true);
    try {
      const body = {
        text,
        default_priority: defaultPriority,
        default_mode: 'hybrid',
        smart_split: smartSplit,
      };
      if (target === 'existing' && projectId) body.project_id = parseInt(projectId, 10);
      if (target === 'new' && projectName.trim()) body.project_name = projectName.trim();
      const r = await api.post('/ingest', body);
      const extra = r.smart_used ? ' (via Claude)' : '';
      let head;
      if (r.auto_routed_to_self) {
        head = '✓ Helm-self: "' + r.project_name + '"';
      } else if (r.auto_created_project) {
        head = '✓ new project "' + r.project_name + '"';
      } else {
        head = '✓ ' + r.project_name;
      }
      const verifyTag = r.verify_added ? ' + финалка' : '';
      toast(head + ' - ' + r.total + ' tasks' + (r.skipped ? ' (' + r.skipped + ' dupes skipped)' : '') + verifyTag + extra,
            r.auto_routed_to_self ? 'warn' : 'info');
      onCreated && onCreated(r);
    } catch (e) {
      toast('не удалось импортировать: ' + e.message, 'danger');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-bg" onClick={(e)=>{ if (e.target===e.currentTarget) onClose(); }}>
      <div className="modal clip-cyber" style={{ minWidth: 580, maxWidth: 720 }}>
        <div className="display text-lg tracking-widest neon-teal mb-1">::LOAD_TASKS</div>
        <div className="mono text-xs mb-4" style={{color:'#7ba3bd'}}>&gt; paste brief → auto-split into queue</div>

        <label>brief / task list</label>
        <textarea
          value={text}
          onChange={e=>setText(e.target.value)}
          rows="10"
          placeholder={"e.g.\n\nхочу сделать тг-бота для заказов пиццы с корзиной и оплатой\n\n- или структурированно -\n\nP1\n- setup db\n- auth\nP3\n- landing page"}
          className="mb-3"
          style={{fontFamily:'JetBrains Mono, monospace', fontSize:13}}
          autoFocus/>

        <div className="flex gap-4 mb-3">
          <label style={{display:'flex', alignItems:'center', gap:6, cursor:'pointer'}}>
            <input type="radio" checked={target==='new'} onChange={()=>setTarget('new')}/>
            <span>new project</span>
          </label>
          <label style={{display:'flex', alignItems:'center', gap:6, cursor:'pointer'}}>
            <input type="radio" checked={target==='existing'} onChange={()=>setTarget('existing')}/>
            <span>existing project</span>
          </label>
        </div>

        {target === 'new' ? (
          <div className="mb-3">
            <label>project name (optional - auto-generated if blank)</label>
            <input
              value={projectName}
              onChange={e=>setProjectName(e.target.value)}
              placeholder="leave empty → Claude/parser will suggest"/>
          </div>
        ) : (
          <div className="mb-3">
            <label>target project</label>
            <select
              value={projectId}
              onChange={e=>setProjectId(e.target.value)}
              style={{width:'100%'}}>
              <option value="">- select -</option>
              {activeProjects.map(p => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </div>
        )}

        <div className="flex gap-4 mb-3" style={{alignItems:'center'}}>
          <div style={{flex:'0 0 auto'}}>
            <label>default priority</label>
            <select
              value={defaultPriority}
              onChange={e=>setDefaultPriority(parseInt(e.target.value,10))}>
              <option value={1}>P1 - critical</option>
              <option value={2}>P2 - important</option>
              <option value={3}>P3 - normal</option>
              <option value={4}>P4 - polish</option>
              <option value={5}>P5 - nice</option>
            </select>
          </div>
          <label style={{display:'flex', alignItems:'center', gap:6, cursor:'pointer', marginTop:22}}>
            <input type="checkbox" checked={smartSplit} onChange={e=>setSmartSplit(e.target.checked)}/>
            <span>smart split via Claude CLI</span>
          </label>
        </div>

        <div className="mono text-xs mb-4" style={{color:'#7ba3bd'}}>
          {smartSplit
            ? '> Claude will decompose free-form text into titled tasks with priorities & descriptions. Falls back to regex parser if unavailable.'
            : '> Regex parser: P1..P5 sections, bullets, paragraphs. Fast & offline.'}
        </div>

        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onClose} disabled={busy}>cancel</button>
          <button className="btn primary" disabled={busy || !text.trim()} onClick={submit}>
            {busy ? <span className="spinner"/> : <Icon path={icons.plus} className="w-4 h-4"/>}
            {busy ? 'ingesting…' : 'ingest & queue'}
          </button>
        </div>
      </div>
    </div>
  );
}
