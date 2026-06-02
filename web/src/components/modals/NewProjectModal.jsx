// NewProjectModal - global scope component
// Зависимости: useState, useEffect, api, toast, Icon, icons (все доступны глобально)

function NewProjectModal({ onClose, onCreated }) {
  const [name, setName] = useState('');
  const [path, setPath] = useState('');
  const [vision, setVision] = useState('');
  const [mode, setMode] = useState('auto'); // 'auto' = создать папку в базовой / 'manual' = указать путь
  const [baseDir, setBaseDir] = useState('');
  const [busy, setBusy] = useState(false);

  // Подтягиваем базовую папку проектов из настроек
  useEffect(() => {
    api.get('/settings').then(s => {
      const b = (s && (s.projects_base_dir || s['projects_base_dir'])) || '';
      // Дефолт если пусто - ~/HelmProjects (бэкенд использует его)
      setBaseDir(b || 'C:\\Users\\you\\HelmProjects');
    }).catch(() => setBaseDir('C:\\Users\\you\\HelmProjects'));
  }, []);

  const slug = (s) => (s||'').toLowerCase().trim()
    .replace(/[^a-zа-я0-9]+/gi, '-').replace(/^-+|-+$/g, '') || 'project';

  // Превью полного пути
  const sep = (baseDir.includes('\\') || baseDir.includes(':')) ? '\\' : '/';
  const previewPath = mode === 'auto'
    ? `${baseDir}${sep}${slug(name)}`
    : (path.trim() || '<укажи путь>');

  const submit = async () => {
    if (!name.trim()) return toast('введи имя проекта','danger');
    setBusy(true);
    try {
      const body = { name: name.trim(), vision };
      if (mode === 'manual' && path.trim()) {
        body.path = path.trim();
      }
      // mode === 'auto' → не передаём path, бэкенд сам создаст {baseDir}/{slug}
      const p = await api.post('/projects', body);
      onCreated(p);
    } catch (e) { toast('ошибка: '+e.message, 'danger'); }
    finally { setBusy(false); }
  };

  const optBtn = (val, label, hint) => (
    <button
      type="button"
      onClick={() => setMode(val)}
      className={'btn ' + (mode === val ? 'primary' : '')}
      style={{ flex: 1, textAlign: 'left', padding: '10px 12px' }}>
      <div style={{ fontSize: 12, fontWeight: 700 }}>{label}</div>
      <div style={{ fontSize: 10, color: mode === val ? '#03060e' : '#7ba3bd', marginTop: 2 }}>
        {hint}
      </div>
    </button>
  );

  return (
    <div className="modal-bg" onClick={(e)=>{ if (e.target===e.currentTarget) onClose(); }}>
      <div className="modal clip-cyber" style={{ minWidth: 520 }}>
        <div className="display text-lg tracking-widest neon-teal mb-1">::NEW_PROJECT</div>
        <div className="mono text-xs mb-4" style={{color:'#7ba3bd'}}>&gt; register a new workspace</div>

        <label>name</label>
        <input value={name} onChange={e=>setName(e.target.value)}
               placeholder="my-cool-app" className="mb-4" autoFocus/>

        <label style={{ marginBottom: 6 }}>где создавать</label>
        <div className="flex gap-2 mb-3">
          {optBtn('auto', '+ Новая папка', 'создаст автоматом в базовом каталоге')}
          {optBtn('manual', 'Указать путь', 'выбрать существующий или свой')}
        </div>

        {mode === 'auto' && (
          <div className="mb-3" style={{ padding: '8px 10px', background: 'rgba(6,182,212,.06)',
                                          border: '1px solid rgba(6,182,212,.2)', borderRadius: 3 }}>
            <div className="mono text-[10px]" style={{color:'#7ba3bd', marginBottom: 2}}>создастся:</div>
            <div className="mono text-xs" style={{color:'#34D399', wordBreak: 'break-all'}}>
              {previewPath}
            </div>
            <div className="mono text-[10px] mt-2" style={{color:'#4a6780'}}>
              базовый каталог: {baseDir} &nbsp;
              <a href="#" onClick={e => { e.preventDefault(); onClose(); window.location.hash = 'settings'; }}
                 style={{color:'#34D399'}}>сменить в настройках</a>
            </div>
          </div>
        )}

        {mode === 'manual' && (
          <>
            <label>полный путь</label>
            <input value={path} onChange={e=>setPath(e.target.value)}
                   placeholder="C:\Users\you\Desktop\my-app" className="mb-3"/>
            <div className="mono text-[10px] mb-3" style={{color:'#4a6780'}}>
              если папки нет - создастся автоматом
            </div>
          </>
        )}

        <label>vision</label>
        <textarea value={vision} onChange={e=>setVision(e.target.value)} rows="4"
                  placeholder="описание цели проекта..." className="mb-5"/>

        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onClose}>cancel</button>
          <button className="btn primary" disabled={busy} onClick={submit}>
            {busy ? <span className="spinner"/> : <Icon path={icons.plus} className="w-4 h-4"/>}
            create
          </button>
        </div>
      </div>
    </div>
  );
}
