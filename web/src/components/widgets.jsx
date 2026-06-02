// ── components/widgets.jsx ─────────────────────────────────────────
// Авто-сгенерировано из index.html рефакторингом.
// Работает в global script scope (НЕ ESM), доступны useState/useEffect/api/icons.

function Gauge({ value=0, max=100, label='', unit='', color='#34D399', size=140, valueRender=null }) {
  const r = size/2 - 14;
  const circ = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(1, value / (max || 1)));
  const offset = circ * (1 - pct);
  const gradId = 'gr-' + String(label).replace(/[^a-zA-Z0-9]/g, '_');
  return (
    <div className="relative flex flex-col items-center">
      <svg width={size} height={size} className="gauge-ring">
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={color}/>
            <stop offset="100%" stopColor="#fde047"/>
          </linearGradient>
        </defs>
        <circle cx={size/2} cy={size/2} r={r} stroke="rgba(6,182,212,.15)" strokeWidth="6" fill="none"/>
        <circle cx={size/2} cy={size/2} r={r}
          stroke={`url(#${gradId})`} strokeWidth="6" fill="none"
          strokeDasharray={circ} strokeDashoffset={offset}
          strokeLinecap="round"
          style={{ transition: 'stroke-dashoffset .8s cubic-bezier(.2,.8,.2,1)', filter:'drop-shadow(0 0 6px '+color+')' }}/>
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <div className="display text-3xl font-bold neon-teal">{valueRender ? valueRender(value) : value}<span className="text-sm ml-1" style={{color:'#7ba3bd'}}>{unit}</span></div>
        <div className="text-[10px] tracking-widest uppercase mt-1" style={{color:'#7ba3bd'}}>{label}</div>
      </div>
    </div>
  );
}

// ---------- Theme swatches (v2.5) ----------
const THEMES = [
  { key: 'teal',   color: '#34D399', label: 'бирюза' },
  { key: 'yellow', color: '#fde047', label: 'жёлтый' },
  { key: 'red',    color: '#ff4d6d', label: 'красный' },
  { key: 'purple', color: '#c084fc', label: 'фиолет' },
];
function ThemeSwatches({ onOpenBuilder, onToggleCRT, crtOn }) {
  const [theme, setThemeState] = useState(() => localStorage.getItem('helm_theme') || 'teal');
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('helm_theme', theme);
    // если ушли с custom — сбросим inline vars чтобы правила CSS работали
    if (theme !== 'custom') {
      document.documentElement.style.removeProperty('--hue');
      document.documentElement.style.removeProperty('--sat');
    } else {
      const h = parseInt(localStorage.getItem('helm_theme_custom_hue') || '0', 10);
      const s = parseFloat(localStorage.getItem('helm_theme_custom_sat') || '1');
      document.documentElement.style.setProperty('--hue', h + 'deg');
      document.documentElement.style.setProperty('--sat', String(s));
    }
  }, [theme]);
  return (
    <div className="theme-swatches" title="Цветовая тема">
      {THEMES.map(t => (
        <div key={t.key}
             className={'sw ' + (theme===t.key?'active':'')}
             style={{background: t.color, color: t.color}}
             title={t.label}
             onClick={() => setThemeState(t.key)}/>
      ))}
      <div className={'sw ' + (theme==='custom'?'active':'')}
           style={{background:'conic-gradient(red, yellow, lime, cyan, blue, magenta, red)', color:'#fff'}}
           title="Своя тема"
           onClick={() => { setThemeState('custom'); onOpenBuilder && onOpenBuilder(); }}/>
      <div style={{width:'1px', height:'18px', background:'rgba(34,211,238,.15)', margin:'0 4px', alignSelf:'center'}}/>
      <div className={'sw ' + (crtOn?'active':'')}
           style={{
             background: crtOn
               ? 'repeating-linear-gradient(to bottom, #34D399 0, #34D399 1px, #030810 1px, #030810 3px)'
               : 'repeating-linear-gradient(to bottom, #1a3a6b 0, #1a3a6b 1px, #030810 1px, #030810 3px)',
             color:'#34D399'
           }}
           title={crtOn ? 'Выключить CRT эффект' : 'Включить CRT эффект (scanlines)'}
           onClick={onToggleCRT}/>
    </div>
  );
}

// ---------- Music Player (v2.5) ----------
function fmtTime(s) {
  if (!s || !isFinite(s)) return '0:00';
  s = Math.floor(s);
  const m = Math.floor(s / 60);
  const ss = (s % 60).toString().padStart(2, '0');
  return m + ':' + ss;
}

