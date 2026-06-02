// QuickNoteModal - global scope component
// Зависимости: useState, useEffect, api, toast, Icon, icons (все доступны глобально)

function QuickNoteModal({ onClose }) {
  const [noteTitle, setNoteTitle] = useState('');
  const [noteBody, setNoteBody] = useState('');
  const [busy, setBusy] = useState(false);

  const handleKey = (e) => {
    if (e.key === 'Escape') onClose();
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); doSubmit(); }
  };

  const doSubmit = async () => {
    if (!noteBody.trim()) { toast('напиши хоть что-нибудь', 'warn'); return; }
    setBusy(true);
    try {
      await api.post('/notes/quick', { title: noteTitle.trim(), body: noteBody.trim() });
      toast('заметка сохранена и отправлена в Telegram', 'info');
      onClose();
    } catch (err) {
      toast('ошибка: ' + (err.message || String(err)), 'danger');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-bg" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal clip-cyber" style={{ minWidth: 500, maxWidth: 640 }}>
        <div className="display text-lg tracking-widest mb-1" style={{ color: '#a78bfa' }}>::ЗАМЕТКА</div>
        <div className="mono text-xs mb-4" style={{ color: '#7ba3bd' }}>&gt; сохранится в Helm и улетит в Telegram</div>
        <label>заголовок (необязательно)</label>
        <input
          value={noteTitle}
          onChange={(e) => setNoteTitle(e.target.value)}
          onKeyDown={handleKey}
          placeholder="краткая тема"
          className="mb-3"
          autoFocus
        />
        <label>текст заметки</label>
        <textarea
          value={noteBody}
          onChange={(e) => setNoteBody(e.target.value)}
          onKeyDown={handleKey}
          rows={6}
          placeholder="идея, задача, мысль..."
          className="mb-2"
        />
        <div className="mono text-xs mb-4" style={{ color: '#4a6780' }}>Ctrl+Enter - отправить</div>
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onClose} disabled={busy}>отмена</button>
          <button
            className="btn"
            disabled={busy || !noteBody.trim()}
            onClick={doSubmit}
            style={{ borderColor: 'rgba(167,139,250,.55)', color: '#a78bfa' }}
          >
            {busy ? <span className="spinner" /> : 'сохранить'}
          </button>
        </div>
      </div>
    </div>
  );
}
