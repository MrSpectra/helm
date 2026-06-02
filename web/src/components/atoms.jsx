// ── components/atoms.jsx ─────────────────────────────────────────
// Авто-сгенерировано из index.html рефакторингом.
// Работает в global script scope (НЕ ESM), доступны useState/useEffect/api/icons.

function FlipClock({ seconds }) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const parts = h > 0
    ? [String(h), String(m).padStart(2,'0'), String(sec).padStart(2,'0')]
    : [String(m).padStart(2,'0'), String(sec).padStart(2,'0')];
  return (
    <div className="flip-clock">
      {parts.map((p, i) => (
        <React.Fragment key={i}>
          <span className="card">
            <span key={p} className="digit-new">{p}</span>
          </span>
          {i < parts.length - 1 && <span style={{color:'#34D399', alignSelf:'center'}}>:</span>}
        </React.Fragment>
      ))}
    </div>
  );
}

// ---------- Sparkline SVG ----------
function Sparkline({ data, color='#34D399', width=120, height=24 }) {
  const arr = (data || []).slice(-60);
  if (arr.length < 2) return <svg className="sparkline" style={{color}}/>;
  const max = Math.max(...arr, 1);
  const dx = width / (arr.length - 1);
  const points = arr.map((v, i) => [i * dx, height - (v / max) * (height - 2) - 1]);
  const line = 'M ' + points.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' L ');
  const area = line + ' L ' + width + ',' + height + ' L 0,' + height + ' Z';
  return (
    <svg className="sparkline" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" style={{color}}>
      <path className="area" d={area}/>
      <path className="line" d={line}/>
    </svg>
  );
}

// ---------- Heatmap 24h ----------
function Heatmap24({ buckets }) {
  // buckets: массив 24 чисел - активность за каждый час (0..23)
  const arr = (buckets && buckets.length === 24) ? buckets : new Array(24).fill(0);
  const max = Math.max(...arr, 1);
  const hourNow = new Date().getHours();
  const intensity = (v) => {
    const r = v / max;
    if (r === 0) return 0;
    if (r < .25) return 1;
    if (r < .55) return 2;
    if (r < .85) return 3;
    return 4;
  };
  return (
    <div>
      <div className="heatmap24">
        {arr.map((v, i) => (
          <div key={i}
               className={'cell' + (i === hourNow ? ' current' : '')}
               data-intensity={intensity(v)}
               title={`${String(i).padStart(2,'0')}:00 - ${v} событий`}/>
        ))}
      </div>
      <div className="heatmap24-legend">
        <span>00</span><span>06</span><span>12</span><span>18</span><span>23</span>
      </div>
    </div>
  );
}

// ---------- ActivityHeatmap (GitHub-style, 90 дней) ----------
function ActivityHeatmap({ projects }) {
  const [cells, setCells] = useState([]); // [{date, count}] x 91 дней

  useEffect(() => {
    api.get('/tasks?limit=2000').then(allTasks => {
      const map = {};
      const now = Date.now();
      for (let i = 90; i >= 0; i--) {
        const d = new Date(now - i * 86400000);
        const key = d.toISOString().slice(0, 10);
        map[key] = 0;
      }
      (allTasks || []).forEach(t => {
        const ts = t.completed_at || t.updated_at;
        if (!ts || t.status !== 'done') return;
        const key = new Date(ts * 1000).toISOString().slice(0, 10);
        if (key in map) map[key]++;
      });
      setCells(Object.entries(map).map(([date, count]) => ({ date, count })));
    }).catch(() => {});
  }, []);

  if (!cells.length) return null;
  const maxCount = Math.max(...cells.map(c => c.count), 1);
  const getColor = (count) => {
    if (!count) return 'rgba(34,211,238,.05)';
    const r = count / maxCount;
    if (r < .25) return 'rgba(34,211,238,.2)';
    if (r < .5)  return 'rgba(34,211,238,.45)';
    if (r < .75) return 'rgba(34,211,238,.7)';
    return '#34D399';
  };

  // Группируем по неделям (7 строк × N колонок)
  const weeks = [];
  for (let i = 0; i < cells.length; i += 7) {
    weeks.push(cells.slice(i, i + 7));
  }

  const totalDone = cells.reduce((a, c) => a + c.count, 0);

  return (
    <div>
      <div className="flex items-center justify-between mb-2">
        <div className="mono text-[10px]" style={{color:'#4a6780'}}>задач выполнено за 90 дней</div>
        <span className="mono text-[10px] neon-teal">{totalDone} total</span>
      </div>
      <div style={{display:'flex', gap:'3px', overflowX:'auto'}}>
        {weeks.map((week, wi) => (
          <div key={wi} style={{display:'flex', flexDirection:'column', gap:'3px'}}>
            {week.map((cell, di) => (
              <div key={di}
                title={`${cell.date}: ${cell.count} задач`}
                style={{
                  width: 11, height: 11, borderRadius: 2,
                  background: getColor(cell.count),
                  border: cell.date === new Date().toISOString().slice(0,10) ? '1px solid #fde047' : '1px solid transparent',
                  cursor: 'default',
                }}
              />
            ))}
          </div>
        ))}
      </div>
      <div className="flex justify-between mt-1">
        <span className="mono text-[9px]" style={{color:'#4a6780'}}>{cells[0]?.date}</span>
        <span className="mono text-[9px]" style={{color:'#4a6780'}}>сегодня</span>
      </div>
    </div>
  );
}

// ---------- Starmap (галактика проектов) ----------
function Starmap({ projects, onOpen }) {
  const ref = useRef(null);
  useEffect(() => {
    const c = ref.current;
    if (!c || !projects) return;
    const ctx = c.getContext('2d');
    const W = c.width = c.clientWidth * 2;
    const H = c.height = c.clientHeight * 2;
    ctx.scale(1, 1);
    const stars = projects.slice(0, 60).map((p, i) => {
      const angle = (i / Math.max(projects.length, 1)) * Math.PI * 2 + (p.id || i) * 0.3;
      const dist = 30 + ((p.id || i) * 37 % (Math.min(W, H) / 2 - 40));
      return {
        p,
        x: W / 2 + Math.cos(angle) * dist,
        y: H / 2 + Math.sin(angle) * dist,
        r: 3 + Math.min(10, (p.total_tasks || 1) * .6),
        active: !!p.active_task,
      };
    });
    let t = 0;
    let raf;
    function draw(){
      ctx.clearRect(0, 0, W, H);
      // центральная звезда
      ctx.fillStyle = 'rgba(34,211,238,.9)';
      ctx.shadowBlur = 20; ctx.shadowColor = '#34D399';
      ctx.beginPath(); ctx.arc(W/2, H/2, 5, 0, Math.PI*2); ctx.fill();
      ctx.shadowBlur = 0;
      for (const s of stars) {
        const pulse = s.active ? (1 + Math.sin(t * .06) * .25) : 1;
        ctx.strokeStyle = 'rgba(34,211,238,.15)';
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(W/2, H/2); ctx.lineTo(s.x, s.y); ctx.stroke();
        ctx.fillStyle = s.active ? '#34D399' : 'rgba(34,211,238,.5)';
        ctx.shadowBlur = s.active ? 16 : 4;
        ctx.shadowColor = '#34D399';
        ctx.beginPath(); ctx.arc(s.x, s.y, s.r * pulse, 0, Math.PI*2); ctx.fill();
        ctx.shadowBlur = 0;
      }
      t++;
      raf = requestAnimationFrame(draw);
    }
    draw();
    // клики
    const onClick = (e) => {
      const rect = c.getBoundingClientRect();
      const px = (e.clientX - rect.left) * (W / rect.width);
      const py = (e.clientY - rect.top)  * (H / rect.height);
      for (const s of stars) {
        const d = Math.hypot(px - s.x, py - s.y);
        if (d <= s.r * 2 + 4) {
          onOpen && onOpen(s.p.id);
          return;
        }
      }
    };
    c.addEventListener('click', onClick);
    return () => { cancelAnimationFrame(raf); c.removeEventListener('click', onClick); };
  }, [projects]);
  return <canvas ref={ref} className="starmap"/>;
}

// ---------- Decrypting Number ----------
function Decrypting({ value, duration=600 }) {
  const [displayed, setDisplayed] = useState(String(value ?? ''));
  const [decrypting, setDecrypting] = useState(false);
  const lastValRef = useRef(String(value ?? ''));
  useEffect(() => {
    const target = String(value ?? '');
    if (target === lastValRef.current) return;
    lastValRef.current = target;
    setDecrypting(true);
    const chars = '0123456789$#@&%*';
    const start = Date.now();
    const iv = setInterval(() => {
      const p = Math.min(1, (Date.now() - start) / duration);
      if (p >= 1) {
        clearInterval(iv);
        setDisplayed(target);
        setDecrypting(false);
        return;
      }
      // последние N симв. "расшифрованы"
      const ok = Math.floor(p * target.length);
      const tail = target.slice(0, ok);
      const rest = target.slice(ok).split('').map(() => chars[Math.floor(Math.random()*chars.length)]).join('');
      setDisplayed(tail + rest);
    }, 40);
    return () => clearInterval(iv);
  }, [value, duration]);
  return <span className={decrypting ? 'decrypting' : ''}>{displayed}</span>;
}

// ---------- Long-press hook (для danger кнопок) ----------
function useLongPress(onComplete, ms=800) {
  const [active, setActive] = useState(false);
  const timerRef = useRef(null);
  const cleanup = () => {
    if (timerRef.current) { clearTimeout(timerRef.current); timerRef.current = null; }
    setActive(false);
  };
  const start = () => {
    setActive(true);
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      setActive(false);
      onComplete && onComplete();
    }, ms);
  };
  return {
    active,
    handlers: {
      onMouseDown: start,
      onMouseUp: cleanup,
      onMouseLeave: cleanup,
      onTouchStart: start,
      onTouchEnd: cleanup,
    },
  };
}
function LongPressBtn({ children, onConfirm, className='', title, ms=800 }) {
  const { active, handlers } = useLongPress(onConfirm, ms);
  return (
    <span className={'relative inline-block ' + (active ? 'lp-active' : '')} style={{position:'relative'}}>
      <button className={className} title={title || 'зажми чтобы подтвердить'} {...handlers}>
        {children}
      </button>
      <span className="lp-ring"/>
    </span>
  );
}

// ---------- Radial menu (ПКМ по задаче) ----------
function RadialMenu({ x, y, items, onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    const onClick = () => onClose();
    window.addEventListener('keydown', onKey);
    setTimeout(() => window.addEventListener('click', onClick), 10);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('click', onClick);
    };
  }, []);
  const n = items.length;
  const radius = 65;
  return (
    <div className="radial-menu" style={{left: x, top: y}}>
      <div className="rm-center"/>
      {items.map((it, i) => {
        const a = (i / n) * Math.PI * 2 - Math.PI / 2;
        const dx = Math.cos(a) * radius;
        const dy = Math.sin(a) * radius;
        const isPath = typeof it.icon === 'object';
        return (
          <div key={it.key || it.label || i}
               className={'rm-item ' + (it.danger ? 'danger' : '')}
               style={{
                 transform: `translate(${dx}px, ${dy}px)`,
                 animationDelay: (i * 0.04) + 's',
               }}
               onClick={(e) => { e.stopPropagation(); it.onClick(); onClose(); }}>
            {it.icon && (isPath
              ? <Icon path={it.icon} className="w-4 h-4"/>
              : <span style={{fontSize:'14px', lineHeight:1}}>{it.icon}</span>)}
            <span>{it.label}</span>
          </div>
        );
      })}
    </div>
  );
}

// ---------- Command Palette (Cmd+K / Ctrl+K) ----------
// v2: живой поиск через /search API (задачи, проекты, коммиты)
function CommandPalette({ open, onClose, items, onNavigate }) {
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(0);
  const [searchResults, setSearchResults] = useState(null); // null = нет запроса, {} = ответ API
  const [searching, setSearching] = useState(false);
  const inputRef = useRef(null);
  const debounceRef = useRef(null);

  useEffect(() => {
    if (open) {
      setQ('');
      setSel(0);
      setSearchResults(null);
      setTimeout(() => inputRef.current?.focus?.(), 20);
    }
  }, [open]);

  // Дебаунс-запрос к /search при наличии текста
  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    const trimmed = q.trim();
    if (!trimmed || trimmed.length < 2) {
      setSearchResults(null);
      setSearching(false);
      return;
    }
    setSearching(true);
    debounceRef.current = setTimeout(async () => {
      try {
        const r = await api.get('/search?q=' + encodeURIComponent(trimmed) + '&limit=8');
        setSearchResults(r || {});
      } catch {
        setSearchResults({});
      } finally {
        setSearching(false);
      }
    }, 280);
    return () => { if (debounceRef.current) clearTimeout(debounceRef.current); };
  }, [q]);

  // Статические items (nav + actions) отфильтрованные fuzzy
  const filteredStatic = useMemo(() => {
    if (!q.trim()) return items.slice(0, 20);
    const ql = q.toLowerCase();
    return items
      .map(it => {
        const hit = (it.label + ' ' + (it.kind || '') + ' ' + (it.keywords || '')).toLowerCase();
        let score = 0;
        if (hit.includes(ql)) score += 10;
        let pos = 0;
        for (const c of ql) {
          const i = hit.indexOf(c, pos);
          if (i < 0) { score -= 5; break; }
          score += 1; pos = i + 1;
        }
        return { it, score };
      })
      .filter(x => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 12)
      .map(x => x.it);
  }, [q, items]);

  // Превращаем API-результаты в items командной палитры
  const searchItems = useMemo(() => {
    if (!searchResults) return [];
    const result = [];
    (searchResults.projects || []).forEach(p => {
      result.push({
        key: 'sr:proj:' + p.id,
        kind: 'проект',
        label: p.name,
        sub: p.project_status || '',
        icon: icons.folder,
        action: () => { onNavigate && onNavigate('project:' + p.id); onClose(); },
      });
    });
    (searchResults.tasks || []).forEach(t => {
      const statusIcon = t.status === 'done' ? '✓' : t.status === 'active' ? '▶' : t.status === 'failed' ? '✗' : '·';
      result.push({
        key: 'sr:task:' + t.id,
        kind: 'задача',
        label: statusIcon + ' ' + t.title,
        sub: t.project || '',
        icon: icons.bolt,
        action: () => { onNavigate && onNavigate('project:' + t.project_id); onClose(); },
      });
    });
    (searchResults.commits || []).forEach(c => {
      result.push({
        key: 'sr:commit:' + c.sha,
        kind: 'коммит',
        label: c.message?.split('\n')[0]?.slice(0, 72) || c.sha,
        sub: c.project || '',
        icon: icons.history,
        action: () => { onNavigate && onNavigate('history'); onClose(); },
      });
    });
    return result;
  }, [searchResults, onNavigate, onClose]);

  // Объединяем: API-результаты сверху, потом статика (если нет API-поиска - только статика)
  const allItems = useMemo(() => {
    if (searchItems.length > 0) return [...searchItems, ...filteredStatic];
    return filteredStatic;
  }, [searchItems, filteredStatic]);

  useEffect(() => { setSel(0); }, [q]);

  const onKeyDown = (e) => {
    if (e.key === 'Escape') { e.preventDefault(); onClose(); return; }
    if (e.key === 'ArrowDown') { e.preventDefault(); setSel(s => Math.min(allItems.length - 1, s + 1)); return; }
    if (e.key === 'ArrowUp')   { e.preventDefault(); setSel(s => Math.max(0, s - 1)); return; }
    if (e.key === 'Enter') {
      e.preventDefault();
      const pick = allItems[sel];
      if (pick) { pick.action(); }
    }
  };

  const totalCount = allItems.length;

  if (!open) return null;
  return (
    <div className="cmdk-backdrop" onClick={onClose}>
      <div className="cmdk" onClick={(e) => e.stopPropagation()}>
        <div style={{position:'relative'}}>
          <input ref={inputRef} className="cmdk-input"
                 placeholder="поиск задач, проектов, коммитов… или команда"
                 value={q} onChange={(e) => setQ(e.target.value)}
                 onKeyDown={onKeyDown}/>
          {searching && (
            <span style={{position:'absolute', right:14, top:'50%', transform:'translateY(-50%)', fontSize:10, color:'#4a6780', letterSpacing:2}}>
              ···
            </span>
          )}
        </div>
        <div className="cmdk-list">
          {/* Заголовок секции результатов поиска */}
          {searchItems.length > 0 && (
            <div style={{padding:'4px 14px 2px', fontSize:9, letterSpacing:2, color:'#3a5a7a', textTransform:'uppercase', borderBottom:'1px solid rgba(34,211,238,.06)'}}>
              результаты поиска
            </div>
          )}
          {allItems.length === 0 && !searching && (
            <div style={{padding:'24px', textAlign:'center', color:'#4a6780', fontSize:'11px'}}>
              {q.trim().length >= 2 ? 'ничего не найдено' : 'начни вводить для поиска'}
            </div>
          )}
          {allItems.map((it, i) => {
            const isSearchDivider = searchItems.length > 0 && i === searchItems.length;
            return (
              <React.Fragment key={it.key}>
                {isSearchDivider && (
                  <div style={{padding:'4px 14px 2px', fontSize:9, letterSpacing:2, color:'#3a5a7a', textTransform:'uppercase', borderBottom:'1px solid rgba(34,211,238,.06)', borderTop:'1px solid rgba(34,211,238,.06)'}}>
                    команды и навигация
                  </div>
                )}
                <div
                  className={'cmdk-item ' + (i === sel ? 'sel' : '')}
                  onMouseEnter={() => setSel(i)}
                  onClick={() => it.action()}>
                  {it.icon && <Icon path={it.icon} className="w-4 h-4"/>}
                  <span style={{flex:1, minWidth:0}}>
                    <span style={{display:'block', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}>{it.label}</span>
                    {it.sub && <span style={{fontSize:9, color:'#4a6780', letterSpacing:1}}>{it.sub}</span>}
                  </span>
                  {it.kind && <span className="kind">{it.kind}</span>}
                </div>
              </React.Fragment>
            );
          })}
        </div>
        <div className="cmdk-hint">
          <span><span className="kbd">↑↓</span> навигация · <span className="kbd">↵</span> выбор · <span className="kbd">esc</span> закрыть</span>
          <span>{totalCount} элемент{totalCount === 1 ? '' : (totalCount >= 2 && totalCount <= 4 ? 'а' : 'ов')}</span>
        </div>
      </div>
    </div>
  );
}

// ---------- Theme Builder ----------
function ThemeBuilder({ open, onClose }) {
  const [hue, setHue] = useState(() => parseInt(localStorage.getItem('helm_theme_custom_hue') || '0', 10));
  const [sat, setSat] = useState(() => parseFloat(localStorage.getItem('helm_theme_custom_sat') || '1'));
  const apply = () => {
    document.documentElement.setAttribute('data-theme', 'custom');
    document.documentElement.style.setProperty('--hue', hue + 'deg');
    document.documentElement.style.setProperty('--sat', sat.toString());
    localStorage.setItem('helm_theme', 'custom');
    localStorage.setItem('helm_theme_custom_hue', String(hue));
    localStorage.setItem('helm_theme_custom_sat', String(sat));
    // добавляем тему в filter также в CSS правиле через data-theme="custom"
    window.dispatchEvent(new CustomEvent('theme:changed'));
  };
  useEffect(() => { if (open) apply(); }, [hue, sat, open]);
  if (!open) return null;
  // превьюшный цвет
  const hslPrev = `hsl(${(180 + hue) % 360}, ${Math.min(100, sat * 70)}%, 55%)`;
  const hslPrev2 = `hsl(${(180 + hue + 30) % 360}, ${Math.min(100, sat * 70)}%, 55%)`;
  return (
    <div className="cmdk-backdrop" onClick={onClose}>
      <div className="cmdk theme-builder" onClick={(e) => e.stopPropagation()} style={{width:'min(440px,92vw)'}}>
        <div style={{padding:'14px 18px', borderBottom:'1px solid rgba(34,211,238,.2)'}}>
          <div className="display" style={{fontSize:'16px', letterSpacing:'3px', color:'#34D399'}}>СОБСТВЕННАЯ ТЕМА</div>
          <div style={{fontSize:'11px', color:'#7ba3bd', marginTop:'2px'}}>крути слайдеры - смена в реалтайме</div>
        </div>
        <div style={{padding:'16px 18px'}}>
          <label style={{fontSize:'10px', letterSpacing:'1.5px', color:'#7ba3bd'}}>HUE · {hue}°</label>
          <input type="range" min="-180" max="180" step="1" value={hue} onChange={(e)=>setHue(parseInt(e.target.value,10))}/>
          <label style={{fontSize:'10px', letterSpacing:'1.5px', color:'#7ba3bd', marginTop:'12px', display:'block'}}>SATURATION · {sat.toFixed(2)}</label>
          <input type="range" min="0.3" max="2" step="0.01" value={sat} onChange={(e)=>setSat(parseFloat(e.target.value))}/>
          <div className="preview" style={{'--preview-col1': hslPrev, '--preview-col2': hslPrev2}}/>
          <div style={{display:'flex', gap:'8px', marginTop:'14px'}}>
            <button className="btn" onClick={() => { setHue(0); setSat(1); }}>сбросить</button>
            <button className="btn primary" style={{marginLeft:'auto'}} onClick={onClose}>готово</button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------- FFT bars для плеера ----------
function FFTBars({ audioEl, playing, bars=14 }) {
  const ref = useRef(null);
  const ctxRef = useRef(null);
  const analyserRef = useRef(null);
  const rafRef = useRef(null);
  useEffect(() => {
    if (!audioEl || !playing) return;
    if (!ctxRef.current) {
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        const ctx = new AC();
        const src = ctx.createMediaElementSource(audioEl);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 64;
        src.connect(analyser);
        analyser.connect(ctx.destination);
        ctxRef.current = ctx;
        analyserRef.current = analyser;
      } catch (e) { /* уже подключено */ return; }
    }
    if (ctxRef.current.state === 'suspended') ctxRef.current.resume();
    const analyser = analyserRef.current;
    const data = new Uint8Array(analyser.frequencyBinCount);
    const tick = () => {
      analyser.getByteFrequencyData(data);
      const host = ref.current;
      if (!host) return;
      const step = Math.floor(data.length / bars);
      const children = host.children;
      for (let i = 0; i < bars; i++) {
        if (!children[i]) continue;
        const v = data[i * step] || 0;
        const h = Math.max(2, (v / 255) * 22);
        children[i].style.height = h + 'px';
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    tick();
    return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current); };
  }, [audioEl, playing]);
  return (
    <div ref={ref} className="fft-bars" style={{color:'#34D399'}}>
      {Array.from({length: bars}).map((_, i) => <i key={i}/>)}
    </div>
  );
}

// ---------- Logo with particle burst on hover ----------
function LogoR() {
  // 20 частиц с рандомными направлениями
  const particles = useMemo(() => Array.from({length: 20}, (_, i) => {
    const a = (i / 20) * Math.PI * 2;
    const d = 18 + Math.random() * 14;
    return { dx: (Math.cos(a) * d).toFixed(1) + 'px', dy: (Math.sin(a) * d).toFixed(1) + 'px', delay: (Math.random() * .15).toFixed(2) + 's' };
  }), []);
  return (
    <div className="logo-cell" title="HELM :: auto.claude.operator">
      <div className="ring"/>
      <div className="dot-sat"/>
      <div className="chip-R">R</div>
      <div className="particles">
        {particles.map((p, i) => (
          <i key={i} style={{'--dx': p.dx, '--dy': p.dy, animationDelay: p.delay}}/>
        ))}
      </div>
    </div>
  );
}

