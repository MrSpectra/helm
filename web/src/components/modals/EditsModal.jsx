// EditsModal - global scope component
// Зависимости: useState, useEffect, useRef, useMemo, api, toast, Icon, icons (все доступны глобально)

// ---------- Edits modal (Правки в существующий проект через Claude CLI) ----------
function EditsModal({ onClose, projects }) {
  const [mode, setMode] = useState('edit');       // 'edit' | 'interactive'
  const [project, setProject] = useState('');
  const [prompt, setPrompt] = useState('');
  const [files, setFiles] = useState([]); // File[]
  const [dragOver, setDragOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState(null);        // активный job
  const [log, setLog] = useState('');
  const [candidates, setCandidates] = useState([]); // [{name, path, score, source}]
  const [resolving, setResolving] = useState(false);
  const [resolved, setResolved] = useState(null);   // {path, project_id}
  const logRef = useRef(null);
  const pollRef = useRef(null);
  const resolveTimerRef = useRef(null);

  // debounce-резолв проекта пока пользователь печатает
  useEffect(() => {
    if (!project.trim()) { setCandidates([]); setResolved(null); return; }
    if (resolveTimerRef.current) clearTimeout(resolveTimerRef.current);
    resolveTimerRef.current = setTimeout(async () => {
      setResolving(true);
      try {
        const r = await api.post('/edits/resolve', { project });
        setResolved(r.path ? { path: r.path, project_id: r.project_id } : null);
        setCandidates(r.candidates || []);
      } catch (e) {
        setResolved(null); setCandidates([]);
      } finally { setResolving(false); }
    }, 250);
    return () => resolveTimerRef.current && clearTimeout(resolveTimerRef.current);
  }, [project]);

  // подсказки из зарегистрированных проектов
  const projectHints = useMemo(() => {
    const list = (projects || []).filter(p => !p.archived_at && !p.deleted_at);
    return list.slice(0, 40);
  }, [projects]);

  // polling статуса job'а
  useEffect(() => {
    if (!job || ['done','failed','timeout','rate_limited'].includes(job.status)) return;
    pollRef.current = setInterval(async () => {
      try {
        const r = await api.get('/edits/' + job.job_id);
        setJob(r);
        if (r.log) setLog(r.log);
      } catch (e) { /* ignore transient errors */ }
    }, 1500);
    return () => pollRef.current && clearInterval(pollRef.current);
  }, [job && job.job_id, job && job.status]);

  // автоскролл лога
  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [log]);

  const onDrop = (e) => {
    e.preventDefault(); setDragOver(false);
    const dropped = Array.from(e.dataTransfer.files || []);
    if (dropped.length) setFiles(prev => [...prev, ...dropped]);
  };
  const removeFile = (idx) => setFiles(files.filter((_, i) => i !== idx));
  const pickFiles = (e) => {
    const chosen = Array.from(e.target.files || []);
    if (chosen.length) setFiles(prev => [...prev, ...chosen]);
  };

  const submit = async () => {
    if (!project.trim()) { toast('укажи проект', 'warn'); return; }
    if (mode === 'edit' && !prompt.trim()) { toast('опиши правку', 'warn'); return; }
    setBusy(true); setLog(''); setJob(null);
    try {
      if (mode === 'interactive') {
        // Просто открыть cmd/терминал с claude на твоей машине
        const r = await api.post('/edits/launch', {
          project: project.trim(),
          prompt: prompt.trim(),   // опционально - можно оставить пустым
        });
        toast('cmd-окно открыто → ' + r.project_path, 'info');
        onClose();
        return;
      }
      // headless-режим (правка через claude -p) - как раньше
      const fd = new FormData();
      fd.append('project', project.trim());
      fd.append('prompt', prompt.trim());
      for (const f of files) fd.append('files', f, f.name);
      const res = await fetch('/edits/run', { method: 'POST', body: fd });
      if (!res.ok) {
        let msg = res.statusText;
        try {
          const j = await res.json();
          if (j && j.detail) {
            if (typeof j.detail === 'object' && j.detail.candidates) {
              setCandidates(j.detail.candidates);
              msg = j.detail.detail || 'проект не найден';
            } else {
              msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
            }
          }
        } catch {}
        throw new Error(msg);
      }
      const data = await res.json();
      toast('правка запущена → ' + data.project_path, 'info');
      setJob({ job_id: data.job_id, status: 'queued', project_path: data.project_path, files: data.files });
    } catch (e) {
      toast('ошибка: ' + e.message, 'danger');
    } finally { setBusy(false); }
  };

  const statusLabel = (s) => ({
    queued: 'в очереди', running: 'идёт правка…',
    done: '✓ готово', failed: '✗ упало',
    timeout: '⏰ таймаут', rate_limited: '⚠ rate-limit',
  }[s] || s);

  const humanSize = (b) => b < 1024 ? b + ' B' : b < 1024*1024 ? (b/1024).toFixed(1)+' KB' : (b/1024/1024).toFixed(1)+' MB';

  return (
    <div className="modal-bg" onClick={(e)=>{ if (e.target===e.currentTarget && !busy) onClose(); }}>
      <div className="modal clip-cyber" style={{ minWidth: 640, maxWidth: 820, maxHeight:'90vh', overflowY:'auto' }}>
        <div className="display text-lg tracking-widest neon-yellow mb-1">::ПРАВКИ</div>
        <div className="mono text-xs mb-3" style={{color:'#7ba3bd'}}>
          {mode === 'edit'
            ? '> headless: Claude возьмёт контекст и внесёт правку, лог стримится сюда'
            : '> интерактив: открою cmd-окно на твоей машине с claude --dangerously-skip-permissions'}
        </div>

        <div style={{display:'flex', gap:6, marginBottom:14}}>
          <button type="button"
            className={'btn sm ' + (mode === 'edit' ? 'primary' : '')}
            onClick={()=>setMode('edit')} disabled={busy}>
            правка (headless)
          </button>
          <button type="button"
            className={'btn sm ' + (mode === 'interactive' ? 'primary' : '')}
            onClick={()=>setMode('interactive')} disabled={busy}>
            интерактив (cmd окно)
          </button>
        </div>

        <label>проект</label>
        <input
          value={project}
          onChange={e=>setProject(e.target.value)}
          list="helm-edits-projects"
          placeholder="название или путь (напр. 'myapp' или C:\Users\you\Desktop\my-app)"
          className="mb-1"
          disabled={busy}
          autoFocus/>
        <datalist id="helm-edits-projects">
          {projectHints.map(p => (
            <option key={p.id} value={p.name}>{p.path}</option>
          ))}
        </datalist>
        <div className="mono text-[11px] mb-3" style={{color: resolved ? '#86efac' : '#fde047', minHeight: 16}}>
          {resolving ? '> ищу проект…'
           : resolved ? ('> найдено: ' + resolved.path)
           : project.trim()
             ? (candidates.length
                 ? '> не уверен - выбери из подсказок ниже'
                 : '> ничего не нашёл, попробуй другое название или полный путь')
             : ''}
        </div>
        {!resolved && candidates.length > 0 && (
          <div className="mb-3" style={{display:'flex', flexWrap:'wrap', gap:6}}>
            {candidates.map((c, i) => (
              <button key={i} className="chip" type="button"
                      onClick={()=>setProject(c.name)}
                      title={c.path}
                      style={{cursor:'pointer', borderColor:'rgba(253,224,71,.4)'}}>
                {c.name}
              </button>
            ))}
          </div>
        )}

        <label>{mode === 'edit' ? 'описание правки' : 'стартовое сообщение (опционально)'}</label>
        <textarea
          value={prompt}
          onChange={e=>setPrompt(e.target.value)}
          rows={mode === 'edit' ? 6 : 3}
          placeholder={mode === 'edit'
            ? "напр. 'В форме регистрации кнопка Отправить не кликается на моб - поправь'\n\nможно вставить лог, ссылку, сообщение тестера - что угодно"
            : "пусто = просто открою claude в папке, дальше ты сам.\nили напиши команду/запрос, которую сразу передать - напр. '/status' или 'прочитай CLAUDE.md и жди'"}
          className="mb-3"
          disabled={busy}
          style={{fontFamily:'JetBrains Mono, monospace', fontSize:13}}/>

        {mode === 'edit' && <label>вложения (скриншоты, логи, доки) - опционально</label>}
        {mode === 'edit' && <div
          onDragOver={e=>{e.preventDefault(); setDragOver(true);}}
          onDragLeave={()=>setDragOver(false)}
          onDrop={onDrop}
          style={{
            border: '1px dashed ' + (dragOver ? 'rgba(253,224,71,.8)' : 'rgba(123,163,189,.35)'),
            background: dragOver ? 'rgba(253,224,71,.08)' : 'rgba(7,12,26,.4)',
            borderRadius: 6, padding: 14, textAlign: 'center', marginBottom: 10,
            cursor: busy ? 'not-allowed' : 'pointer',
            transition: 'all .15s ease',
          }}
          onClick={() => !busy && document.getElementById('helm-edits-filepick').click()}
        >
          <div className="mono text-xs" style={{color:'#7ba3bd'}}>
            {files.length === 0
              ? 'перетащи файлы сюда или кликни чтобы выбрать'
              : files.length + ' файл(ов) готово'}
          </div>
          <input id="helm-edits-filepick" type="file" multiple
                 style={{display:'none'}}
                 onChange={pickFiles}
                 disabled={busy}/>
        </div>}

        {mode === 'edit' && files.length > 0 && (
          <div className="mb-4" style={{display:'flex', flexDirection:'column', gap:4}}>
            {files.map((f, i) => (
              <div key={i} className="mono text-xs" style={{
                display:'flex', justifyContent:'space-between', alignItems:'center',
                padding:'4px 8px', background:'rgba(7,12,26,.5)',
                borderLeft:'2px solid rgba(34,211,238,.4)',
              }}>
                <span style={{color:'#c6e4f5'}}>{f.name}</span>
                <span style={{color:'#7ba3bd', marginLeft:12}}>
                  {humanSize(f.size)}
                  {!busy && (
                    <button type="button" onClick={()=>removeFile(i)}
                            className="btn sm" style={{marginLeft:8, padding:'0 6px'}}>×</button>
                  )}
                </span>
              </div>
            ))}
          </div>
        )}

        {job && (
          <div style={{
            marginBottom:12, padding:'8px 12px',
            background:'rgba(7,12,26,.6)',
            borderLeft:'2px solid ' + (
              job.status==='done' ? '#86efac' :
              job.status==='failed' || job.status==='timeout' ? '#ff4d6d' :
              '#fde047'),
          }}>
            <div className="mono text-xs" style={{color:'#c6e4f5'}}>
              {statusLabel(job.status)}
              {job.project_path && <span style={{color:'#7ba3bd'}}> · {job.project_path}</span>}
            </div>
            {log && (
              <div ref={logRef} className="mono text-[11px]" style={{
                marginTop:6, maxHeight:240, overflowY:'auto',
                whiteSpace:'pre-wrap', color:'#9bc4de',
                background:'rgba(0,0,0,.3)', padding:6, borderRadius:3,
              }}>{log}</div>
            )}
          </div>
        )}

        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onClose} disabled={busy}>
            {job && job.status==='done' ? 'закрыть' : 'cancel'}
          </button>
          <button className="btn primary"
                  disabled={busy || !project.trim() || (mode === 'edit' && !prompt.trim())}
                  onClick={submit}>
            {busy ? <span className="spinner"/> : <Icon path={icons.edit} className="w-4 h-4"/>}
            {busy
              ? 'отправляю…'
              : mode === 'interactive'
                ? 'открыть cmd с claude'
                : (job ? 'запустить ещё раз' : 'запустить правку')}
          </button>
        </div>
      </div>
    </div>
  );
}
