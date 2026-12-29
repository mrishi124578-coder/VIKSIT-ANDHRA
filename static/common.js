const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');

const CAT = {
  roads: 'Roads / రోడ్లు',
  water: 'Water / నీరు',
  drainage: 'Drainage / డ్రైనేజీ',
  garbage: 'Garbage / చెత్త',
  streetlight: 'Streetlight / వీధి దీపం',
  electricity: 'Electricity / విద్యుత్',
  other: 'Other / ఇతర'
};

const DEPT = {
  roads: ['Roads and Buildings / Municipal Authority', 14],
  water: ['Water Supply Department', 3],
  drainage: ['Municipal Sanitation Department', 4],
  garbage: ['Municipal Solid Waste Management', 2],
  streetlight: ['Municipal Streetlight Department', 5],
  electricity: ['Electricity Distribution Authority', 2],
  other: ['General Public Grievance Department', 10]
};

const ST = ['Registered', 'Forwarded to Demo Department', 'Under Review', 'In Progress', 'Resolved'];
const STT = ['నమోదైంది', 'నమూనా విభాగానికి పంపబడింది', 'పరిశీలనలో ఉంది', 'పని జరుగుతోంది', 'పరిష్కరించబడింది'];
const STATUS_COLOR = ['#dc2626', '#dc2626', '#d97706', '#2563eb', '#059669'];

const TELUGU_SCRIPT_RE = /[\u0C00-\u0C7F]/;
const TANGLISH_SET = new Set([
  'undi', 'unnadi', 'ledu', 'levu', 'chetha', 'neeru', 'neellu', 'veedhi',
  'guntha', 'gunthalu', 'maa', 'maaku', 'deggara', 'daggara', 'vadda',
  'vaddha', 'kavali', 'avasaram', 'chala', 'ikkada', 'akkada', 'ekada',
  'ekkada', 'cheppandi', 'marchu', 'namodu', 'avunu', 'raddhu', 'samasya',
  'firyadu', 'roju', 'rojulu', 'nunchi', 'morugu', 'deepam', 'pramadam'
]);

let detectedLang = 'en';
let appConfigPromise = null;
let appConfig = { gemini_enabled: false };

const langSel = $('lang');
if (langSel) {
  const saved = localStorage.getItem('va_lang');
  if (saved === 'auto' || saved === 'en' || saved === 'te') {
    langSel.value = saved;
  } else {
    langSel.value = 'auto';
  }
  langSel.addEventListener('change', () => {
    localStorage.setItem('va_lang', langSel.value);
    if (langSel.value === 'en' || langSel.value === 'te') {
      detectedLang = langSel.value;
    }
    document.documentElement.lang = effectiveLang();
    renderDetectedLangBadge();
    window.dispatchEvent(new CustomEvent('va:langchange', { detail: langSel.value }));
  });
}

function langMode() {
  return (langSel && langSel.value) || 'auto';
}

function effectiveLang() {
  const mode = langMode();
  return mode === 'auto' ? detectedLang : mode;
}

function setDetectedLang(lang) {
  if (lang === 'te' || lang === 'en') {
    detectedLang = lang;
    document.documentElement.lang = effectiveLang();
    renderDetectedLangBadge();
  }
}

function detectClientLang(text) {
  const s = String(text || '').trim();
  if (!s) return 'en';
  if (TELUGU_SCRIPT_RE.test(s)) return 'te';
  const words = s.toLowerCase().match(/[a-z]+/g) || [];
  const hits = words.filter(w => TANGLISH_SET.has(w)).length;
  if (hits >= 2 || (hits >= 1 && words.length <= 4)) return 'te';
  return 'en';
}

function renderDetectedLangBadge(note = '') {
  const el = $('detectedLang');
  if (!el) return;
  const mode = langMode();
  const eff = effectiveLang();
  const label = eff === 'te' ? 'తెలుగు (te-IN)' : 'English (en-IN)';
  if (mode === 'auto') {
    el.textContent = note || `Auto-detect: ${label}`;
  } else {
    el.textContent = `Language locked: ${label}`;
  }
}

const te = () => effectiveLang() === 'te';
const T = (en, teText) => (te() ? teText : en);

function fetchAppConfig() {
  if (!appConfigPromise) {
    appConfigPromise = fetch('/api/config')
      .then(r => (r.ok ? r.json() : { gemini_enabled: false }))
      .then(cfg => { appConfig = cfg || { gemini_enabled: false }; return appConfig; })
      .catch(() => appConfig);
  }
  return appConfigPromise;
}

async function api(url, method = 'GET', data = undefined, extraHeaders = {}) {
  const pwEl = $('pw');
  const headers = { 'Content-Type': 'application/json', ...extraHeaders };
  if (pwEl) headers['X-Admin-Password'] = encodeURIComponent(pwEl.value || '');
  const r = await fetch(url, {
    method,
    headers,
    body: data !== undefined ? JSON.stringify(data) : undefined
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Request failed');
  return j;
}

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let activeRec = null;
let activeRecorder = null;
let activeStream = null;
let autoStopTimer = null;

function setVoiceState(msg) {
  const el = $('state');
  if (el) el.textContent = msg;
}

function stopActiveMedia() {
  if (autoStopTimer) { clearTimeout(autoStopTimer); autoStopTimer = null; }
  if (activeRecorder && activeRecorder.state === 'recording') {
    activeRecorder.stop();
    return true;
  }
  return false;
}

function releaseStream() {
  if (activeStream) {
    activeStream.getTracks().forEach(t => t.stop());
    activeStream = null;
  }
}

function speak(text) {
  if (!text || !window.speechSynthesis) return;
  if (activeRec) { try { activeRec.abort(); } catch (e) {} }
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = te() ? 'te-IN' : 'en-IN';
  const voices = speechSynthesis.getVoices();
  if (te() && voices.length && !voices.some(v => v.lang && v.lang.startsWith('te'))) {
    setVoiceState('Telugu voice not installed on this device; please read the screen.');
    return;
  }
  u.onstart = () => setVoiceState(T('Speaking…', 'మాట్లాడుతోంది…'));
  u.onend = () => setVoiceState(T('Ready to listen', 'వినడానికి సిద్ధం'));
  speechSynthesis.speak(u);
}

function startSpeech({ onResult, onStatus, onStart, onEnd } = {}) {
  if (!SR) {
    if (onStatus) onStatus(T('Microphone unavailable in this browser. Please type.', 'ఈ బ్రౌజర్‌లో మైక్రోఫోన్ అందుబాటులో లేదు. దయచేసి టైప్ చేయండి.'));
    return null;
  }
  if (window.speechSynthesis) speechSynthesis.cancel();
  if (activeRec) { try { activeRec.abort(); } catch (e) {} }
  const rec = new SR();
  activeRec = rec;
  rec.lang = te() ? 'te-IN' : 'en-IN';
  rec.interimResults = false;
  rec.maxAlternatives = 1;
  rec.onstart = () => {
    if (onStart) onStart();
    if (onStatus) onStatus(T('Listening…', 'వింటోంది…'));
  };
  rec.onend = () => {
    if (activeRec === rec) activeRec = null;
    if (onEnd) onEnd();
  };
  rec.onerror = () => {
    if (onStatus) onStatus(T('Could not hear clearly. Please try again or type.', 'స్పష్టంగా వినిపించలేదు. మళ్ళీ ప్రయత్నించండి లేదా టైప్ చేయండి.'));
  };
  rec.onresult = e => {
    const transcript = e.results?.[0]?.[0]?.transcript || '';
    if (langMode() === 'auto') setDetectedLang(detectClientLang(transcript));
    if (onResult) onResult(transcript, effectiveLang());
  };
  rec.start();
  return rec;
}

async function startAutoVoice(opts = {}) {
  const { onResult, onStatus, onStart, onEnd } = opts;
  // Clicking mic while recording stops recording & sends clip
  if (stopActiveMedia()) return;

  const cfg = await fetchAppConfig();
  const canRecord = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);

  // Use Gemini inline audio transcription in Auto mode when API key is configured
  if (langMode() === 'auto' && cfg.gemini_enabled && canRecord) {
    if (window.speechSynthesis) speechSynthesis.cancel();
    if (activeRec) { try { activeRec.abort(); } catch (e) {} }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      activeStream = stream;
      const mimeType = MediaRecorder.isTypeSupported('audio/webm')
        ? 'audio/webm'
        : MediaRecorder.isTypeSupported('audio/mp4') ? 'audio/mp4' : '';
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      activeRecorder = recorder;
      const chunks = [];
      recorder.ondataavailable = e => { if (e.data && e.data.size > 0) chunks.push(e.data); };
      recorder.onstart = () => {
        if (onStart) onStart();
        if (onStatus) onStatus('Listening (Auto Telugu / English)… tap mic again to finish.');
      };
      recorder.onstop = async () => {
        if (autoStopTimer) { clearTimeout(autoStopTimer); autoStopTimer = null; }
        activeRecorder = null;
        releaseStream();
        if (onEnd) onEnd();
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
        if (!blob.size) {
          if (onStatus) onStatus('No audio captured. Please try again.');
          return;
        }
        if (onStatus) onStatus('Detecting language & transcribing…');
        try {
          const fd = new FormData();
          fd.append('audio', blob, 'voice.webm');
          const r = await fetch('/api/transcribe', { method: 'POST', body: fd });
          const j = await r.json().catch(() => ({}));
          if (!r.ok || !j.transcript) throw new Error(j.error || 'Could not transcribe audio.');
          setDetectedLang(j.language || detectClientLang(j.transcript));
          if (onResult) onResult(j.transcript, effectiveLang());
        } catch (err) {
          if (onStatus) onStatus(`${err.message} — falling back to browser voice or typing.`);
        }
      };
      recorder.start();
      autoStopTimer = setTimeout(() => stopActiveMedia(), 12000);
      return;
    } catch (e) {
      releaseStream();
      // Fall back to Web Speech API
    }
  }

  startSpeech(opts);
}

function parseComplaintId(raw) {
  if (!raw) return '';
  const wordDigits = {
    zero: '0', oh: '0', o: '0', 'సున్నా': '0',
    one: '1', won: '1', 'ఒకటి': '1',
    two: '2', to: '2', too: '2', 'రెండు': '2',
    three: '3', tree: '3', 'మూడు': '3',
    four: '4', for: '4', 'నాలుగు': '4',
    five: '5', 'ఐదు': '5',
    six: '6', 'ఆరు': '6',
    seven: '7', 'ఏడు': '7',
    eight: '8', ate: '8', 'ఎనిమిది': '8',
    nine: '9', 'తొమ్మిది': '9'
  };
  let s = String(raw).trim();
  const exact = s.toUpperCase().match(/VA-?\d{8}-?[A-Z0-9]{6}/);
  if (exact) {
    const clean = exact[0].replace(/-/g, '');
    return `${clean.slice(0, 2)}-${clean.slice(2, 10)}-${clean.slice(10, 16)}`;
  }
  s = s
    .replace(/వి\s*ఏ|వీ\s*ఏ/g, ' VA ')
    .replace(/\b(dash|hyphen|minus|slash|underscore)\b/gi, '-')
    .replace(/\b(track|check|find|search|status|complaint|my|the|is|number|id|code|please)\b/gi, ' ')
    .replace(/ఫిర్యాదు|సంఖ్య|ట్రాక్|పరిస్థితి|నా/g, ' ')
    .replace(/[.,;:!?]/g, ' ');
  const tokens = s.split(/\s+/).filter(Boolean).map(tok => {
    const low = tok.toLowerCase();
    return wordDigits[low] !== undefined ? wordDigits[low] : tok;
  });
  const compact = tokens.join('').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const m = compact.match(/VA(\d{8})([A-Z0-9]{6})/);
  if (m) return `VA-${m[1]}-${m[2]}`;
  return '';
}

document.documentElement.lang = effectiveLang();
renderDetectedLangBadge();
