// ── core.jsx ─────────────────────────────────────────
// Авто-сгенерировано из index.html рефакторингом.
// Работает в global script scope (НЕ ESM), доступны useState/useEffect/api/icons.

const { useState, useEffect, useRef, useMemo, useCallback, useContext } = React;

// ---------- i18n ----------
// Словари грузятся синхронно из /locales/{en,cs,ru}.json в vendor-loader
// (index.html) ДО монтирования React и кладутся в window.__I18N. Дефолт - 'en'.
// Фоллбэк перевода: текущий язык → en → сам ключ.
const I18N_LANGS = ['en', 'cs', 'ru'];
const I18N_DEFAULT = 'en';

function i18nGetLang() {
  try {
    const saved = localStorage.getItem('helm_lang');
    if (saved && I18N_LANGS.includes(saved)) return saved;
  } catch {}
  return I18N_DEFAULT;
}

// Подстановка {placeholder} из vars.
function i18nInterp(str, vars) {
  if (!vars || typeof str !== 'string') return str;
  return str.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
}

// Глобальный t() для НЕ-компонентного кода (toast, фабрики массивов).
// Читает текущий язык каждый раз из localStorage.
function t(key, vars) {
  const dicts = window.__I18N || {};
  const lang = i18nGetLang();
  const cur = dicts[lang] || {};
  const en = dicts[I18N_DEFAULT] || {};
  const val = (key in cur) ? cur[key] : (key in en ? en[key] : key);
  return i18nInterp(val, vars);
}

const LanguageContext = React.createContext({ lang: I18N_DEFAULT, setLang: () => {}, t });

function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(i18nGetLang);
  const setLang = useCallback((l) => {
    if (!I18N_LANGS.includes(l)) return;
    try { localStorage.setItem('helm_lang', l); } catch {}
    setLangState(l);
    try { document.documentElement.setAttribute('lang', l); } catch {}
  }, []);
  useEffect(() => { try { document.documentElement.setAttribute('lang', lang); } catch {} }, [lang]);
  const tt = useCallback((key, vars) => {
    const dicts = window.__I18N || {};
    const cur = dicts[lang] || {};
    const en = dicts[I18N_DEFAULT] || {};
    const val = (key in cur) ? cur[key] : (key in en ? en[key] : key);
    return i18nInterp(val, vars);
  }, [lang]);
  return <LanguageContext.Provider value={{ lang, setLang, t: tt }}>{children}</LanguageContext.Provider>;
}

// Хук: const t = useT(); t('nav.dashboard')
function useT() {
  return useContext(LanguageContext).t;
}
function useLang() {
  return useContext(LanguageContext);
}

// Переключатель EN/CS/RU.
function LangSwitcher() {
  const { lang, setLang } = useLang();
  const tt = useT();
  return (
    <div className="lang-switch" title={tt('lang.tooltip')}>
      {I18N_LANGS.map(l => (
        <button key={l}
                className={'lang-opt' + (l === lang ? ' active' : '')}
                onClick={() => setLang(l)}>
          {l.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

// ---------- API helpers ----------
const api = {
  base: '',
  async get(path) {
    const r = await fetch(this.base + path);
    if (!r.ok) throw new Error(await r.text() || r.statusText);
    return r.json();
  },
  async post(path, body) {
    const r = await fetch(this.base + path, {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: body != null ? JSON.stringify(body) : null,
    });
    if (!r.ok) throw new Error(await r.text() || r.statusText);
    return r.json().catch(()=>({}));
  },
  async patch(path, body) {
    const r = await fetch(this.base + path, {
      method: 'PATCH', headers: {'Content-Type':'application/json'},
      body: body != null ? JSON.stringify(body) : null,
    });
    if (!r.ok) throw new Error(await r.text() || r.statusText);
    return r.json().catch(()=>({}));
  },
  async del(path) {
    const r = await fetch(this.base + path, { method: 'DELETE' });
    if (!r.ok) throw new Error(await r.text() || r.statusText);
    return r.json().catch(()=>({}));
  },
  async put(path, body) {
    const r = await fetch(this.base + path, {
      method: 'PUT', headers: {'Content-Type':'application/json'},
      body: body != null ? JSON.stringify(body) : null,
    });
    if (!r.ok) throw new Error(await r.text() || r.statusText);
    return r.json().catch(()=>({}));
  },
};
// alias so both api.del() and api.delete() work
api['delete'] = function(path) { return api.del(path); };

// Нормализуем событие: backend возвращает {type, payload, timestamp} в GET
// и {type, payload, ts} в SSE. UI местами читает {kind, data, ts}. Приводим всё.
function normEvent(raw) {
  if (!raw) return raw;
  return {
    ...raw,
    type: raw.type || raw.kind || 'log',
    kind: raw.type || raw.kind || 'log',
    ts: raw.ts || raw.timestamp || Date.now() / 1000,
    payload: raw.payload || raw.data || {},
  };
}

function toast(msg, type='info') {
  const el = document.createElement('div');
  el.className = 'toast ' + (type !== 'info' ? type : '');
  el.textContent = msg;
  document.getElementById('toasts').appendChild(el);
  setTimeout(()=> el.remove(), 4500);
}

// ---------- Reusable UI atoms ----------
const Icon = ({ path, className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    {path}
  </svg>
);

const icons = {
  dash: <><rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/></>,
  folder: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>,
  bolt: <polyline points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>,
  clock: <><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></>,
  tuning: <><line x1="4" y1="6" x2="20" y2="6"/><line x1="4" y1="12" x2="20" y2="12"/><line x1="4" y1="18" x2="20" y2="18"/><circle cx="8" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="10" cy="18" r="2"/></>,
  parallel: <polyline points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>,
  history: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/></>,
  trash: <><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></>,
  settings: <><circle cx="12" cy="12" r="3"/><path d="M12 1v4M12 19v4M4.22 4.22l2.83 2.83M16.95 16.95l2.83 2.83M1 12h4M19 12h4M4.22 19.78l2.83-2.83M16.95 7.05l2.83-2.83"/></>,
  plus: <><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></>,
  play: <polygon points="5 3 19 12 5 21 5 3"/>,
  pause: <><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></>,
  stop: <rect x="5" y="5" width="14" height="14"/>,
  refresh: <><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></>,
  chip: <><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2"/><rect x="9" y="9" width="6" height="6"/></>,
  activity: <polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>,
  power: <><path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><line x1="12" y1="2" x2="12" y2="12"/></>,
  music: <><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></>,
  upload: <><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></>,
  edit: <><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></>,
  search: <><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></>,
  sort: <><line x1="4" y1="6" x2="20" y2="6"/><line x1="4" y1="12" x2="14" y2="12"/><line x1="4" y1="18" x2="9" y2="18"/><polyline points="16 15 20 19 16 23" transform="translate(0 -4)"/></>,
  tgbot: <><rect x="3" y="11" width="18" height="10" rx="2"/><path d="M12 2v3"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/><circle cx="9" cy="16" r="1" fill="currentColor"/><circle cx="15" cy="16" r="1" fill="currentColor"/></>,
  spark: <><path d="M12 2v6M12 16v6M4.93 4.93l4.24 4.24M14.83 14.83l4.24 4.24M2 12h6M16 12h6M4.93 19.07l4.24-4.24M14.83 9.17l4.24-4.24"/></>,
  check: <polyline points="20 6 9 17 4 12"/>,
  x: <><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></>,
  orders: <><rect x="2" y="7" width="20" height="14" rx="2" ry="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/><line x1="12" y1="12" x2="12" y2="17"/><line x1="9.5" y1="14.5" x2="14.5" y2="14.5"/></>,
  copy: <><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></>,
};

// ---------- Animated SVG gauge ----------
