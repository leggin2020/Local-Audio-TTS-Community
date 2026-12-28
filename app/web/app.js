'use strict';
/* Local Audio TTS interface. i18n.js gives t() and num(); player.js gives Clip, Player and drawWave. */

const $ = (id) => document.getElementById(id);
const HISTORY_MAX = 10;
const HISTORY_BYTES = 80 * 1024 * 1024;
const REC_MAX = 19;
const CJK = new Set(['ja', 'zh', 'ko']);

const store = {
  get(key) { try { return localStorage.getItem('neutts.' + key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem('neutts.' + key, value); } catch { /* storage blocked */ } },
};

const state = {
  conn: 'connecting',        // connecting | loading | ready | error | offline
  status: null,
  limits: { text: 5000, transcript: 600, referenceMin: 1, referenceMax: 20 },
  languages: [], builtin: [], cloned: [],
  mode: 'builtin',           // builtin | clone
  creating: false,           // the three cloning steps are open
  lang: store.get('lang') || uiLang,
  voice: store.get('voice'),
  gen: null,                 // the generation in progress
  clip: null,                // the clip shown in the result card
  history: [],
  resNotice: '',
  mood: store.get('mood') || 'natural',
};
const MOODS = ['natural', 'happy', 'excited', 'tender', 'calm', 'sad', 'angry', 'surprised', 'whisper', 'plain'];
if (!MOODS.includes(state.mood)) state.mood = 'natural';

/* ---------- small helpers ---------- */

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== 'lang') node[key] = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
function icon(name) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), use = document.createElementNS(ns, 'use');
  svg.setAttribute('aria-hidden', 'true');
  use.setAttribute('href', '#i-' + name);
  svg.append(use);
  return svg;
}
function setIcon(host, name) { host.querySelector('use').setAttribute('href', '#i-' + name); }
function label(node, text) { node.setAttribute('aria-label', text); node.title = text; }
function say(text) { $('live').textContent = text; }
function show(id, text) { const n = $(id); n.textContent = text || ''; n.hidden = !text; }
function clock(s) { s = Math.max(0, Math.floor(s + 0.05)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
function langName(code) { return I18N[uiLang].langs[code] || state.languages.find((l) => l.code === code)?.name || code; }
const language = (code) => state.languages.find((l) => l.code === code);
const allVoices = () => [...state.builtin, ...state.cloned];
const voiceById = (id) => allVoices().find((v) => v.id === id);
const isClone = (id) => state.cloned.some((v) => v.id === id);

const GRADIENTS = [['#2f7d57', '#14402c'], ['#b0603a', '#6d2f1a'], ['#2c6f86', '#163a4b'], ['#8a5a9c', '#472a57'],
  ['#8f7420', '#4c3b0c'], ['#a84a63', '#5c2033'], ['#4a68a8', '#24355f'], ['#5d7a2c', '#2e4012']];
function paintAvatar(node, id, name) {
  let hash = 7;
  for (const ch of id) hash = (hash * 33 + ch.codePointAt(0)) >>> 0;
  const [a, b] = GRADIENTS[hash % GRADIENTS.length];
  node.style.background = `linear-gradient(${120 + (hash % 5) * 15}deg, ${a}, ${b})`;
  node.textContent = ([...name.trim()][0] || '?').toUpperCase();
  return node;
}
const avatar = (id, name, small) => paintAvatar(el('span', { class: 'avatar' + (small ? ' s' : ''), 'aria-hidden': 'true' }), id, name);

function saveFile(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = el('a', { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
function fileName(clip, ext) {
  const voice = clip.voice.name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase() || 'voice';
  const d = new Date(clip.when), two = (n) => String(n).padStart(2, '0');
  return `neutts-${voice}-${clip.lang}-${d.getFullYear()}${two(d.getMonth() + 1)}${two(d.getDate())}-${two(d.getHours())}${two(d.getMinutes())}${two(d.getSeconds())}.${ext}`;
}

/* ---------- server ---------- */

async function api(path, options = {}) {
  let r;
  try {
    r = await fetch(path, { ...options, headers: { 'Accept-Language': uiLang, ...options.headers } });
  } catch (e) {
    if (e.name === 'AbortError') throw e;
    setConn('offline');
    poll(1500);
    throw new Error(t('errOffline'));
  }
  if (!r.ok) {
    let message;
    try { message = (await r.json()).error; } catch { /* not JSON */ }
    const error = new Error((message && fromServer(message)) || t('errHttp', { n: r.status }));
    error.status = r.status;
    throw error;
  }
  return r;
}
const post = (path, body, signal) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal });

let pollTimer;
function poll(delay = 0) {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(checkStatus, delay);
}
async function checkStatus() {
  try {
    const r = await fetch('/api/status', { signal: AbortSignal.timeout(8000), cache: 'no-store' });
    if (!r.ok) throw new Error();
    state.status = await r.json();
    Object.assign(state.limits, state.status.limits);
    if (!state.languages.length || state.conn === 'offline') await loadVoices();
    setConn(state.status.state);
  } catch {
    if (!state.gen) setConn('offline');
  }
  poll({ loading: 1000, offline: 2000, connecting: 1000, error: 5000 }[state.conn] || (document.hidden ? 60000 : 20000));
}
async function loadVoices() {
  const r = await fetch('/api/voices', { cache: 'no-store' });
  if (!r.ok) throw new Error();
  const data = await r.json();
  state.languages = data.languages;
  state.builtin = data.builtin;
  state.cloned = data.cloned;
  if (!language(state.lang)) state.lang = language(uiLang) ? uiLang : state.languages[0].code;
  if (!voiceById(state.voice)) state.voice = voiceById(store.get('voice')) ? store.get('voice') : defaultVoice();
  renderLanguages();
  renderVoices();
  if (!$('script').value) setExample(0);
  if (!$('refLang').value) $('refLang').value = state.lang;
  if (!creator.sample && !$('transcript').value) restorePrompt();
}
function setConn(next) {
  const before = state.conn;
  state.conn = next;
  if (before !== next && next === 'ready') {
    say(t('liveReady'));
    renderVoices(); // cloned voices may have been read while the model loaded
    prepare(state.mood);
    if (before === 'loading') loadVoices().catch(() => {});
  }
  renderStatus();
}
function renderStatus() {
  const s = state.status, c = state.conn;
  $('status').dataset.state = c;
  $('statusText').textContent = t({ connecting: 'stConnecting', loading: 'stLoading', ready: 'stReady', error: 'stError', offline: 'stOffline' }[c]);
  $('status').title = s && c === 'ready' ? [s.model, s.cpu, s.memoryMB ? num(s.memoryMB) + ' MB' : ''].filter(Boolean).join(' · ') : '';
  $('footCpu').textContent = s?.cpu ? ' · ' + s.cpu : '';
  const texts = { loading: ['loadingTitle', 'loadingText'], offline: ['offlineTitle', 'offlineText'], error: ['errorTitle', 'errorHelp'] }[c];
  $('banner').hidden = !texts;
  if (texts) {
    $('banner').classList.toggle('bad', c !== 'loading');
    setIcon($('banner'), c === 'loading' ? 'info' : 'warn');
    $('bannerTitle').textContent = t(texts[0]);
    $('bannerText').textContent = (c === 'error' && s?.error ? s.error + ' ' : '') + t(texts[1]);
  }
  renderGo();
  renderSaveVoice();
}

/* ---------- language and voice ---------- */

function defaultVoice() {
  const last = store.get('voice.' + state.lang);
  const list = state.builtin.filter((v) => v.language === state.lang);
  return (list.find((v) => v.id === last) || list[0] || {}).id || null;
}
function renderLanguages() {
  const noJapanese = state.status && state.status.japanese === false;
  $('langs').replaceChildren(...state.languages.map((l) => el('label', { class: 'pick', title: l.code === 'ja' && noJapanese ? t('japaneseOff') : null },
    el('input', { type: 'radio', name: 'lang', value: l.code, checked: l.code === state.lang, disabled: l.code === 'ja' && noJapanese, onchange: () => setLanguage(l.code) }),
    el('span', { class: 'face' }, el('b', { lang: l.code }, l.native), el('small', {}, langName(l.code))))));
  const ref = $('refLang'), keep = ref.value;
  ref.replaceChildren(...state.languages.map((l) => el('option', { value: l.code }, langName(l.code))));
  ref.value = keep || state.lang;
}
function setLanguage(code) {
  const wasExample = isExample($('script').value);
  state.lang = code;
  store.set('lang', code);
  if (!isClone(state.voice)) setVoice(defaultVoice());
  if (wasExample) setExample(0);
  renderVoices();
}
function setVoice(id) {
  state.voice = id;
  store.set('voice', id || '');
  const v = voiceById(id);
  if (v && !isClone(id)) store.set('voice.' + v.language, id);
  renderSpeaking();
  prepare(state.mood);
}
function voiceRadio(v) {
  return el('input', { type: 'radio', name: 'voice', value: v.id, checked: v.id === state.voice && !state.creating, onchange: () => {
    setVoice(v.id);
    if (state.creating) setCreating(false);
  } });
}
const tick = () => el('span', { class: 'tick', 'aria-hidden': 'true' }, icon('check'));

function renderVoices() {
  const cloneMode = state.mode === 'clone';
  $('modeBuiltin').setAttribute('aria-pressed', String(!cloneMode));
  $('modeClone').setAttribute('aria-pressed', String(cloneMode));
  $('builtinGroup').hidden = cloneMode;
  $('voices').replaceChildren(...state.builtin.filter((v) => v.language === state.lang).map((v) => el('label', { class: 'pick' },
    voiceRadio(v), el('span', { class: 'face' }, avatar(v.id, v.name), el('b', {}, v.name), el('small', {}, t(v.gender))), tick())));
  const any = state.cloned.length > 0;
  $('clonedGroup').hidden = !cloneMode && !any;
  $('clonedEmpty').hidden = any;
  $('clonedHint').hidden = !any;
  $('newVoice').hidden = state.creating || (!cloneMode && any);
  $('cloned').replaceChildren(...state.cloned.map((v) => {
    const remove = el('button', { type: 'button', class: 'icon-btn', onclick: () => askDelete(v) }, icon('trash'));
    label(remove, t('deleteVoice', { name: v.name }));
    return el('div', { class: 'clone-row' }, el('label', { class: 'pick' }, voiceRadio(v),
      el('span', { class: 'face' }, avatar(v.id, v.name, true),
        el('span', {}, el('b', {}, v.name), el('small', {}, `${langName(v.language)} · ${num(v.seconds, 1)} s`))), tick()), remove);
  }));
  renderSpeaking();
}
function renderSpeaking() {
  const v = voiceById(state.voice);
  $('speakingAs').textContent = v ? t('speakingAs', { voice: v.name, language: uiLang === 'es' ? langName(state.lang).toLowerCase() : langName(state.lang) }) : t('noVoice');
  $('script').lang = state.lang;
}
function setMode(mode) {
  if (recorder.active) return cloneError(t('errRecording'));
  state.mode = mode;
  if (mode === 'builtin') {
    if (isClone(state.voice) || !voiceById(state.voice)) setVoice(defaultVoice());
    setCreating(false);
  } else if (state.cloned.length) {
    if (!isClone(state.voice)) setVoice(state.cloned[0].id);
    setCreating(false);
  } else setCreating(true);
}
function setCreating(on) {
  if (!on && recorder.active) recorder.stop();
  state.creating = on;
  $('creator').hidden = !on;
  $('composer').hidden = on;
  $('result').hidden = on && !state.clip;
  if (!on) samplePlayer.pause();
  if (on && !creator.sample) {
    $('refLang').value = state.lang;
    restorePrompt();
  }
  renderVoices();
  requestDraw();
  if (on) requestAnimationFrame(drawSample);
}

const confirmBox = $('confirm');
let toDelete = null;
function askDelete(voice) {
  toDelete = voice;
  $('confirmTitle').textContent = t('delTitle', { name: voice.name });
  $('confirmText').textContent = t('delText');
  confirmBox.showModal();
}
async function deleteVoice() {
  const voice = toDelete;
  confirmBox.close();
  if (!voice) return;
  try {
    await api('/api/voices/' + encodeURIComponent(voice.id), { method: 'DELETE' });
  } catch (e) {
    if (e.status !== 404) return show(state.creating ? 'cloneError' : 'error', e.message);
  }
  state.cloned = state.cloned.filter((v) => v.id !== voice.id);
  $('advice').hidden = true;
  say(t('deleted'));
  if (state.voice === voice.id) {
    const next = state.mode === 'clone' ? state.cloned[0] : null;
    setVoice(next ? next.id : defaultVoice());
  }
  if (state.mode === 'clone' && !state.cloned.length) setCreating(true);
  else renderVoices();
  $(state.mode === 'clone' ? 'modeClone' : 'modeBuiltin').focus();
}

/* ---------- text ---------- */

let exampleAt = 0;
const isExample = (text) => !text.trim() || state.languages.some((l) => l.samples.includes(text));
function setExample(index) {
  const samples = language(state.lang)?.samples;
  if (!samples?.length) return;
  exampleAt = index % samples.length;
  $('script').value = samples[exampleAt];
  renderCount();
}
function nextExample() {
  const at = language(state.lang)?.samples.indexOf($('script').value) ?? -1;
  setExample(at + 1);
  show('error', '');
}
function renderCount() {
  const n = $('script').value.length, max = state.limits.text;
  $('count').textContent = t('count', { n: num(n), max: num(max) });
  $('count').title = t('countLabel', { n: num(n), max: num(max) });
  $('count').classList.toggle('over', n > max);
}
/* ---------- moods and tags ---------- */

const picked = () => { const s = $('script'); return s.selectionStart !== s.selectionEnd && s.value.slice(s.selectionStart, s.selectionEnd).trim() ? s : null; };
function renderMoods() {
  const part = !!picked();
  $('moodFor').textContent = t(part ? 'moodPart' : 'moodAll');
  if ($('moods').dataset.lang !== uiLang) {
    $('moods').dataset.lang = uiLang;
    $('moods').replaceChildren(...MOODS.map((id) => el('button', { type: 'button', class: 'chip', 'data-mood': id,
      onmousedown: (e) => e.preventDefault(), onclick: () => chooseMood(id) }, I18N[uiLang].moods[id]))); // the text keeps its selection
  }
  for (const b of $('moods').children) {
    b.setAttribute('aria-pressed', String(!part && b.dataset.mood === state.mood));
    b.hidden = part && b.dataset.mood === 'plain';
  }
}
function chooseMood(id) {
  const box = picked(), tag = I18N[uiLang].tags[id];
  if (box) {
    const raw = box.value.slice(box.selectionStart, box.selectionEnd), words = raw.trim(), at = box.selectionStart + raw.indexOf(words);
    typeIn(box, `[${tag}]${words}[/${tag}]`, at, at + words.length);
  } else {
    state.mood = id;
    store.set('mood', id);
  }
  renderMoods();
  prepare(id);
}
function insertTag(id) {
  const box = $('script'), at = box.selectionEnd, tag = `[${I18N[uiLang].tags[id]}]`;
  typeIn(box, (at && !/\s/.test(box.value[at - 1]) ? ' ' : '') + tag + (/\s/.test(box.value[at] || '') ? '' : ' '), at, at);
  if (id === 'laugh') prepare('happy');
}
/** As if it had been typed, so that Ctrl+Z undoes it. */
function typeIn(box, text, from, to) {
  box.focus();
  box.setSelectionRange(from, to);
  if (!document.execCommand('insertText', false, text)) {
    box.setRangeText(text, from, to, 'end');
    box.dispatchEvent(new Event('input'));
  }
}
/** Have the server make the voice's mood now, so that it is ready when the text is. Only the last one asked
    for matters: somebody trying one voice after another must not leave a queue behind. */
let prepareTimer, prepareNow = false, prepareNext = null;
function prepare(mood) {
  prepareNext = mood;
  clearTimeout(prepareTimer);
  if (!prepareNow) prepareTimer = setTimeout(prepareLast, 400);
}
async function prepareLast() {
  const mood = prepareNext, voice = voiceById(state.voice);
  if (state.conn !== 'ready' || state.gen || !voice || mood === 'plain') return;
  prepareNow = true;
  prepareNext = null;
  const slow = setTimeout(() => { $('moodNote').textContent = t('moodPreparing', { voice: voice.name }); }, 250);
  try { await post('/api/prepare', { voice: voice.id, mood, strength: $('strength').value }); } catch { /* speaking says what is wrong */ }
  clearTimeout(slow);
  $('moodNote').textContent = '';
  prepareNow = false;
  if (prepareNext) prepare(prepareNext);
}

function readSeed() {
  if (document.querySelector('[name=seedMode]:checked').value === 'random') return null;
  const raw = $('seed').value.trim(), seed = Number(raw);
  if (!raw || !Number.isInteger(seed) || seed < 0 || seed > 2147483647) throw new Error(t('errSeed'));
  return seed;
}
function renderGo() {
  const busy = !!state.gen, go = $('go');
  go.disabled = !busy && state.conn !== 'ready';
  go.classList.toggle('stopping', busy);
  setIcon($('goIcon').parentNode, busy ? 'stop' : 'play');
  $('goText').textContent = busy ? t('stop') : state.conn === 'loading' ? t('stLoading') : t('generate');
  $('goKbd').hidden = busy || go.disabled;
}

/* ---------- generating ---------- */

async function generate() {
  if (state.gen) return stopGenerating();
  if (state.conn !== 'ready' || state.creating) return;
  show('error', '');
  $('advice').hidden = true;
  const text = $('script').value, voice = voiceById(state.voice), max = state.limits.text;
  let seed;
  try {
    if (!text.trim()) { $('script').focus(); throw new Error(t('errNoText')); }
    if (!/[\p{L}\p{N}]/u.test(text)) { $('script').focus(); throw new Error(t('errNoWords')); }
    if (text.length > max) { $('script').focus(); throw new Error(t('errLongText', { n: num(text.length), max: num(max) })); }
    if (!voice) throw new Error(t('errNoVoice'));
    seed = readSeed();
  } catch (e) { return show('error', e.message); }

  samplePlayer.pause();
  const before = state.clip, lang = state.lang;
  const clip = new Clip({ id: null, text, lang, when: Date.now(), stats: null, notices: [],
    voice: { id: voice.id, name: voice.name }, guess: Math.max(1, text.length / (CJK.has(lang) ? 5.5 : 14)) });
  const gen = state.gen = { clip, abort: new AbortController(), segments: 0, part: 0, started: false };
  player.startStream(clip);
  showClip(clip);
  renderGo();
  if (matchMedia('(max-width: 960px)').matches) $('result').scrollIntoView({ block: 'nearest' });
  say(t('liveStart'));

  let failure = '';
  try {
    const options = { mood: state.mood, strength: $('strength').value, pauses: $('pauses').value, breaths: $('breaths').checked };
    const response = await post('/api/speak', { text, voice: voice.id, language: lang, seed, ...options }, gen.abort.signal);
    await readLines(response, (m) => receive(gen, m));
    if (!clip.stats) failure = t('errLost');
  } catch (e) {
    if (e.name !== 'AbortError') failure = e instanceof TypeError ? t('errLost') : e.message;
  }
  state.gen = null;
  renderGo();
  if (failure) { show('error', failure); if (failure === t('errLost')) poll(0); }

  if (!clip.length) { // nothing to hear: go back to the clip that was there
    player.stop();
    if (before) { player.load(before); showClip(before); } else { state.clip = null; renderResult(); }
    if (gen.stopped) say(t('liveStopped'));
    return;
  }
  clip.partial = !clip.stats;
  clip.finish();
  if (player.clip === clip) {
    if (gen.stopped) player.toFile(Math.min(gen.stoppedAt, clip.duration), false);
    else player.endStream();
  }
  remember(clip);
  if (state.clip === clip) renderResult();
  say(gen.stopped ? t('liveStopped') : failure || t('liveDone', { s: num(clip.duration, 1) }));
}
function stopGenerating() {
  const gen = state.gen;
  if (!gen || gen.stopped) return;
  gen.stopped = true;
  gen.stoppedAt = player.position;
  player.pause();
  gen.abort.abort();
}
async function readLines(response, handle) {
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let rest = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    const lines = (rest + decoder.decode(value, { stream: true })).split('\n');
    rest = lines.pop();
    for (const line of lines) if (line.trim()) handle(JSON.parse(line));
  }
  if (rest.trim()) handle(JSON.parse(rest));
}
function receive(gen, m) {
  const { clip } = gen;
  if (m.type === 'start') {
    clip.id = m.id;
    clip.seed = m.seed;
    clip.rate = m.sampleRate;
    gen.segments = m.segments;
    gen.started = true;
    gen.tags = m.tags || [];
    if (gen.tags.length) { // the words without their mood tags
      clip.text = gen.tags.reduceRight((text, [from, to]) => text.slice(0, from) + text.slice(to), clip.text);
      words = null;
      renderResult();
    }
    renderResState();
  } else if (m.type === 'preparing') {
    gen.preparing = true;
    renderResState();
  } else if (m.type === 'audio') {
    if (gen.preparing) { gen.preparing = false; renderResState(); }
    const first = !clip.length;
    clip.append(base64ToInt16(m.pcm));
    if (player.clip === clip) player.pump();
    if (first) renderTransport(); // there is something to pause and seek now
    requestDraw();
  } else if (m.type === 'marks') {
    clip.setMarks(m.segment, m.marks.map(([from, to, ...times]) => [untagged(gen, from), untagged(gen, to), ...times]));
    if (m.segment + 1 !== gen.part) { gen.part = m.segment + 1; renderResState(); }
    requestDraw();
  } else if (m.type === 'done') {
    clip.stats = m;
    clip.notices = m.notices || [];
  } else if (m.type === 'error') throw new Error(fromServer(m.message));
}

/** A place in the text sent, in the text shown. */
const untagged = (gen, at) => at - gen.tags.reduce((cut, [from, to]) => cut + Math.max(0, Math.min(at, to) - from), 0);

/* ---------- result card ---------- */

const player = new Player(() => { renderTransport(); requestDraw(); });
player.rate = [0.75, 1, 1.25, 1.5].includes(Number(store.get('rate'))) ? Number(store.get('rate')) : 1;
player.setRate(player.rate);

let shownMark = -2, words = null, userScrolled = 0;
function showClip(clip) {
  state.clip = clip;
  state.resNotice = '';
  $('result').hidden = false;
  renderResult();
  renderHistory();
}
function renderResult() {
  const clip = state.clip, box = $('words');
  $('resAvatar').hidden = !clip;
  $('resTitle').textContent = clip ? clip.voice.name : t('resEmptyTitle');
  $('resSub').textContent = clip ? langName(clip.lang) : t('resEmptySub');
  if (clip) paintAvatar($('resAvatar'), clip.voice.id, clip.voice.name);
  box.classList.toggle('idle', !clip);
  shownMark = -2;
  if (clip) {
    if (words?.clip !== clip) {
      words = { clip, said: el('span', { class: 'said' }), on: el('mark'), rest: el('span') };
      words.rest.textContent = clip.text;
      box.lang = clip.lang;
      box.replaceChildren(words.said, words.on, words.rest);
      box.scrollTop = 0;
    }
  } else { words = null; box.removeAttribute('lang'); box.textContent = t('resEmptyText'); }
  renderResState();
  renderStats();
  renderTransport();
  requestDraw();
}
function renderResState() {
  const clip = state.clip, gen = state.gen, tag = $('resState');
  let text = '';
  if (gen && gen.clip === clip)
    text = gen.preparing ? t('resPreparing') : !gen.started ? t('resWaiting') : gen.segments > 1 ? t('resPart', { n: num(Math.max(1, gen.part)), total: num(gen.segments) }) : t('resGenerating');
  else if (clip?.partial) text = t('resStopped');
  tag.textContent = text;
  tag.hidden = !text;
}
function renderStats() {
  const clip = state.clip, s = clip?.stats, list = $('stats');
  list.hidden = !s;
  if (s) {
    const cell = (name, value, key) => el('div', { class: key ? 'key' : null }, el('dt', {}, t(name)), el('dd', {}, value));
    list.replaceChildren(
      cell('sDuration', num(s.duration, 2) + ' s'), cell('sElapsed', num(s.elapsed, 2) + ' s'),
      cell('sSpeed', t('realtime', { x: num(s.speed, 1) }), true), cell('sFirst', num(s.firstAudio, 2) + ' s'),
      cell('sCpu', state.status?.cpu || 'CPU'));
  }
  show('resNotice', [state.resNotice, ...(clip?.notices || []).map(fromServer)].filter(Boolean).join(' '));
}
function renderTransport() {
  const clip = state.clip, streaming = player.mode === 'stream' && clip && !clip.done, ready = clip && clip.length > 0;
  $('play').disabled = !ready;
  setIcon($('play'), player.playing && ready ? 'pause' : 'play');
  label($('play'), t(player.playing && ready ? 'pause' : 'play'));
  for (const b of $('speed').children) {
    b.setAttribute('aria-pressed', String(Number(b.dataset.rate) === player.rate));
    b.textContent = num(Number(b.dataset.rate), String(b.dataset.rate).split('.')[1]?.length || 0) + '×';
    b.disabled = !!streaming;
    b.title = streaming ? t('speedWait') : '';
  }
  $('dlWav').disabled = !(clip && clip.done);
  $('dlMp3').disabled = !(clip && clip.done && !clip.partial && clip.id);
  $('dlWav').title = t('dlWavLabel');
  $('dlMp3').title = t(clip?.partial ? 'mp3Partial' : 'dlMp3Label');
  $('dlWav').setAttribute('aria-label', t('dlWavLabel'));
  $('dlMp3').setAttribute('aria-label', t('dlMp3Label'));
  $('wave').setAttribute('aria-disabled', String(!ready));
  $('words').classList.toggle('can-seek', !!ready);
}

/* One drawing loop, alive only while something plays. */
let frame = 0, lastDraw = 0, colors = null;
function requestDraw() { if (!frame) frame = requestAnimationFrame(draw); }
function draw(now) {
  frame = 0;
  const live = player.playing;
  if (live && now - lastDraw < 30) return requestDraw(); // about 30 pictures a second is enough
  lastDraw = now;
  const clip = state.clip, has = clip && player.clip === clip, position = has ? player.position : 0;
  const duration = clip ? clip.duration : 0;
  let span = duration || 1;
  if (clip && !clip.done) {
    if (duration > clip.guess * 0.94) clip.guess = duration * 1.25;
    span = clip.guess;
  }
  colors ||= { played: '#c4fa77', rest: '#7f9688', empty: '#3a5044' };
  drawWave($('waveCanvas'), { peaks: clip?.peaks || [], loudest: clip?.loudest, duration, span, position, ...colors });
  $('tNow').textContent = clock(position);
  $('tAll').textContent = clock(duration);
  const wave = $('wave');
  wave.setAttribute('aria-valuemax', duration.toFixed(1));
  wave.setAttribute('aria-valuenow', position.toFixed(1));
  wave.setAttribute('aria-valuetext', t('seekValue', { now: clock(position), all: clock(duration) }));
  if (has) follow(clip, position, duration);
  if (live && has) requestDraw();
}
function follow(clip, position, duration) {
  const ended = clip.done && position >= duration - 0.03, marks = clip.marks;
  const at = position <= 0 && !player.playing ? -1 : ended ? marks.length : clip.markAt(position);
  const key = at < 0 || at >= marks.length ? at : marks[at][0] + (marks[at][1] << 14);
  if (key === shownMark || !words) return;
  shownMark = key;
  const text = clip.text;
  if (at < 0) { words.said.textContent = words.on.textContent = ''; words.rest.textContent = text; $('words').scrollTop = 0; return; }
  if (at >= marks.length) { words.said.textContent = text; words.on.textContent = words.rest.textContent = ''; return; }
  const [from, to] = marks[at];
  words.said.textContent = text.slice(0, from);
  words.on.textContent = text.slice(from, to);
  words.rest.textContent = text.slice(to);
  const box = $('words');
  if (box.scrollHeight > box.clientHeight && performance.now() - userScrolled > 2500) {
    const top = words.on.offsetTop, height = words.on.offsetHeight;
    if (top < box.scrollTop + 8 || top + height > box.scrollTop + box.clientHeight - 24)
      box.scrollTop = top - box.clientHeight / 3;
  }
}
/** Character of the original text under the pointer, or -1. */
function charAt(x, y) {
  let node, offset;
  if (document.caretPositionFromPoint) { const p = document.caretPositionFromPoint(x, y); node = p?.offsetNode; offset = p?.offset; }
  else if (document.caretRangeFromPoint) { const r = document.caretRangeFromPoint(x, y); node = r?.startContainer; offset = r?.startOffset; }
  if (!words || node?.nodeType !== 3) return -1;
  const said = words.said.textContent.length, on = words.on.textContent.length;
  if (node.parentNode === words.said) return offset;
  if (node.parentNode === words.on) return said + offset;
  return node.parentNode === words.rest ? said + on + offset : -1;
}
function seekToWord(event) {
  if (!player.clip || player.clip !== state.clip || String(getSelection())) return;
  const at = charAt(event.clientX, event.clientY);
  const mark = at < 0 ? null : state.clip.marks.find((m) => at >= m[0] && at <= m[1]);
  if (mark) player.seek(mark[2] + 0.001);
}

/* ---------- history ---------- */

function remember(clip) {
  state.history.unshift(clip);
  let bytes = 0;
  state.history = state.history.filter((c, i) => { bytes += c.bytes; return i === 0 || (i < HISTORY_MAX && bytes <= HISTORY_BYTES); });
  renderHistory();
}
function renderHistory() {
  $('histEmpty').hidden = state.history.length > 0;
  $('histClear').hidden = !state.history.length;
  $('histList').replaceChildren(...state.history.map((clip) => {
    const snippet = clip.text.replace(/\s+/g, ' ').trim().slice(0, 90);
    const get = el('button', { type: 'button', class: 'icon-btn', onclick: () => saveFile(clip.wav(), fileName(clip, 'wav')) }, icon('download'));
    const drop = el('button', { type: 'button', class: 'icon-btn', onclick: () => { state.history = state.history.filter((c) => c !== clip); renderHistory(); $('histTitle').tabIndex = -1; $('histTitle').focus(); } }, icon('close'));
    label(get, t('histDownload'));
    label(drop, t('histRemove'));
    return el('li', { class: clip === state.clip ? 'now' : null },
      el('button', { type: 'button', class: 'clip', 'aria-label': t('histPlay', { voice: clip.voice.name, text: snippet }), 'aria-current': clip === state.clip ? 'true' : null, onclick: () => replay(clip) },
        avatar(clip.voice.id, clip.voice.name, true),
        el('span', {}, el('b', {}, el('span', {}, clip.voice.name), el('span', { class: 'mono' }, clock(clip.duration))), el('small', { lang: clip.lang }, snippet))),
      get, drop);
  }));
}
function replay(clip) {
  if (state.gen) return;
  player.load(clip, true);
  showClip(clip);
  if (matchMedia('(max-width: 960px)').matches) $('result').scrollIntoView({ block: 'nearest' });
}

/* ---------- cloning ---------- */

const creator = { sample: null, uploaded: false, saving: false };
const cloneError = (text) => show('cloneError', text);

function restorePrompt() {
  const l = language($('refLang').value);
  if (!l) return;
  $('transcript').value = l.readingPrompt;
  $('transcript').lang = l.code;
  renderSteps();
}
function changeRefLang() {
  const text = $('transcript').value;
  $('transcript').lang = $('refLang').value;
  if (!creator.sample && (!text.trim() || state.languages.some((l) => l.readingPrompt === text))) restorePrompt();
}
function renderCreator() {
  const up = creator.uploaded;
  $('transcriptLabel').textContent = t(up ? 'promptExact' : 'promptRead');
  $('transcriptHint').textContent = t(up ? 'promptExactHint' : 'promptReadHint');
  $('transcript').placeholder = t('promptPh');
  $('restore').hidden = up;
  if (!recorder.active) {
    $('recTitle').textContent = t('recStart');
    $('recHint').textContent = t('recStartHint');
    label($('record'), t('recStart'));
  } else label($('record'), t('recStop'));
  const s = creator.sample;
  $('sample').hidden = !s;
  $('sampleHint').textContent = !s ? '' : [t(up ? 'sampleFile' : 'sampleMic'),
    s.seconds < 4 ? t('sampleShort') : s.seconds > 12 ? t('sampleLong') : '', s.quiet ? t('sampleQuiet') : ''].filter(Boolean).join(' ');
  renderSteps();
  renderSaveVoice();
  drawSample();
}
function renderSteps() {
  const words = !!$('transcript').value.trim();
  $('step1').classList.toggle('ok', words);
  $('step2').classList.toggle('ok', !!creator.sample);
  $('step3').classList.toggle('ok', !!$('cloneName').value.trim() && $('consent').checked);
  $('transcript').classList.toggle('attention', creator.uploaded && !words);
}
function renderSaveVoice() {
  const off = state.status?.cloning === false;
  $('saveVoiceText').textContent = t(creator.saving ? 'savingVoice' : 'saveVoice');
  $('saveVoice').disabled = creator.saving || state.conn !== 'ready' || off;
  if (off && state.creating) cloneError(t('cloneOff'));
}

/** Decode a recording or a file to mono 24 kHz, check it and offer it for listening. */
async function useAudio(blob, uploaded) {
  cloneError('');
  clearSample();
  $('sampleHint').textContent = t('decoding');
  $('record').disabled = $('drop').disabled = true;
  try {
    if (blob.size > 25 * 1024 * 1024) throw new Error(t('errBig'));
    let audio;
    try { audio = await new OfflineAudioContext(1, 1, SAMPLE_RATE).decodeAudioData(await blob.arrayBuffer()); }
    catch { throw new Error(t('errDecode')); }
    const { referenceMin: min, referenceMax: max } = state.limits;
    if (audio.duration < min || audio.duration > max) throw new Error(t('errLength', { s: num(audio.duration, 1), min, max }));
    const mono = new Float32Array(audio.length), channels = audio.numberOfChannels;
    for (let c = 0; c < channels; c++) {
      const data = audio.getChannelData(c);
      for (let i = 0; i < mono.length; i++) mono[i] += data[i] / channels;
    }
    const wave = new Clip({});
    wave.append(floatToInt16(mono));
    wave.finish();
    const top = wave.loudest / 32767;
    if (top < 0.012) throw new Error(t('errSilent'));
    creator.sample = { pcm: mono, wave, seconds: audio.duration, quiet: top < 0.08, url: URL.createObjectURL(wave.wav()) };
    samplePlayer.src = creator.sample.url;
    creator.uploaded = uploaded;
    if (uploaded) $('transcript').value = '';
    renderCreator();
    if (uploaded) $('transcript').focus();
  } catch (e) {
    cloneError(e.message);
    renderCreator();
  } finally {
    $('record').disabled = $('drop').disabled = false;
    $('file').value = '';
  }
}
function clearSample() {
  samplePlayer.pause();
  if (creator.sample) { URL.revokeObjectURL(creator.sample.url); samplePlayer.removeAttribute('src'); samplePlayer.load(); }
  creator.sample = null;
}

const samplePlayer = new Audio();
let sampleFrame = 0;
for (const name of ['play', 'pause', 'ended', 'loadedmetadata']) samplePlayer.addEventListener(name, drawSample);
function drawSample() {
  cancelAnimationFrame(sampleFrame);
  const s = creator.sample;
  if (!s || !state.creating) return;
  const on = !samplePlayer.paused && !samplePlayer.ended, css = getComputedStyle(document.documentElement);
  setIcon($('samplePlay'), on ? 'pause' : 'play');
  label($('samplePlay'), t(on ? 'samplePause' : 'samplePlay'));
  $('sampleTime').textContent = num(s.seconds, 1) + ' s';
  const probe = getComputedStyle($('sampleTime')), hint = getComputedStyle($('sampleHint'));
  drawWave($('sampleWave'), { peaks: s.wave.peaks, loudest: s.wave.loudest, duration: s.seconds, span: s.seconds,
    position: on || samplePlayer.currentTime ? samplePlayer.currentTime : -1, played: getComputedStyle($('sampleClear')).color, rest: hint.color, empty: probe.color || css.color });
  if (on) sampleFrame = requestAnimationFrame(drawSample);
}

const recorder = {
  active: false,
  async start() {
    cloneError('');
    player.pause();
    samplePlayer.pause();
    if (!$('transcript').value.trim() || creator.uploaded) { creator.uploaded = false; clearSample(); restorePrompt(); renderCreator(); }
    $('record').disabled = $('drop').disabled = true;
    $('recTitle').textContent = t('recAsk');
    let stream;
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new DOMException('', 'NotSupportedError');
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: true, autoGainControl: true } });
      this.begin(stream);
    } catch (e) {
      stream?.getTracks().forEach((track) => track.stop());
      this.active = false;
      cloneError(t({ NotAllowedError: 'micDenied', SecurityError: 'micDenied', NotFoundError: 'micNone', OverconstrainedError: 'micNone', NotReadableError: 'micBusy' }[e.name] || 'micOther'));
      $('drop').disabled = false;
      renderCreator();
    }
    $('record').disabled = false;
  },
  begin(stream) {
    const chunks = [], media = new MediaRecorder(stream), ctx = new AudioContext(), analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(analyser);
    media.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    media.onstop = () => {
      this.active = false;
      cancelAnimationFrame(this.frame);
      clearTimeout(this.timer);
      stream.getTracks().forEach((track) => track.stop());
      ctx.close();
      $('capture').classList.remove('recording');
      $('record').classList.remove('live');
      $('recLive').hidden = true;
      setIcon($('record'), 'mic');
      renderCreator();
      useAudio(new Blob(chunks, { type: media.mimeType }), false);
    };
    clearSample();
    this.active = true;
    this.media = media;
    renderCreator();
    $('capture').classList.add('recording');
    $('record').classList.add('live');
    $('recLive').hidden = false;
    setIcon($('record'), 'stop');
    $('recTitle').textContent = t('recStop');
    media.start();
    const began = performance.now(), data = new Float32Array(analyser.fftSize), levels = [];
    this.timer = setTimeout(() => this.stop(), REC_MAX * 1000);
    let last = 0, hint = '';
    const meter = (now) => {
      if (!this.active) return;
      this.frame = requestAnimationFrame(meter);
      if (now - last < 50) return;
      last = now;
      const seconds = (performance.now() - began) / 1000;
      analyser.getFloatTimeDomainData(data);
      let top = 0;
      for (const v of data) if (Math.abs(v) > top) top = Math.abs(v);
      levels.push(top);
      const next = t(seconds < 5 ? 'recShort' : seconds < 11 ? 'recGood' : 'recLong');
      if (next !== hint) $('recHint').textContent = hint = next;
      $('recTime').textContent = num(seconds, 1) + ' s';
      this.drawMeter(levels);
    };
    this.frame = requestAnimationFrame(meter);
  },
  drawMeter(levels) {
    const canvas = $('meter'), w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    const g = canvas.getContext('2d'), count = Math.floor(w / 5), from = Math.max(0, levels.length - count);
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    g.fillStyle = getComputedStyle($('sampleClear')).color;
    for (let i = from; i < levels.length; i++) {
      const size = Math.max(3, Math.min(1, Math.sqrt(levels[i]) * 1.15) * h);
      g.fillRect((i - from) * 5, (h - size) / 2, 3, size);
    }
  },
  stop() { if (this.media?.state === 'recording') this.media.stop(); },
};

async function saveVoice() {
  cloneError('');
  const words = $('transcript').value.trim(), name = $('cloneName').value.trim(), max = state.limits.transcript;
  const fail = (key, focus, values) => { cloneError(t(key, values)); $(focus).focus(); };
  if (recorder.active) return fail('errRecording', 'record');
  if (!creator.sample) return fail('errNoSample', 'record');
  if (!words) return fail('errNoTranscript', 'transcript');
  if (words.length > max) return fail('errTranscriptLong', 'transcript', { n: num(max) });
  if (!name) return fail('errNoName', 'cloneName');
  if (!$('consent').checked) return fail('errNoConsent', 'consent');
  creator.saving = true;
  samplePlayer.pause();
  renderSaveVoice();
  try {
    const { pcm } = creator.sample, lang = $('refLang').value;
    const answer = await (await post('/api/clone', { name, language: lang, transcript: words, consent: true,
      audio: bytesToBase64(new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength)) })).json();
    state.cloned.unshift(answer.voice);
    clearSample();
    creator.uploaded = false;
    $('cloneName').value = '';
    $('consent').checked = false;
    if (state.lang !== lang) {
      setLanguage(lang);
      const radio = document.querySelector(`[name=lang][value="${CSS.escape(lang)}"]`);
      if (radio) radio.checked = true;
    }
    state.mode = 'clone';
    setVoice(answer.voice.id);
    setCreating(false);
    restorePrompt();
    renderCreator();
    $('adviceTitle').textContent = t('savedTitle', { name: answer.voice.name });
    const tips = [...new Set([...(answer.notices || []), ...(answer.voice.notices || [])])];
    $('adviceList').replaceChildren(...tips.map((tip) => el('li', {}, fromServer(tip))));
    $('advice').hidden = false;
    $('script').focus();
    if (isExample($('script').value)) $('script').select();
  } catch (e) {
    cloneError(e.message);
  } finally {
    creator.saving = false;
    renderSaveVoice();
  }
}

/* ---------- interface language and theme ---------- */

const darkQuery = matchMedia('(prefers-color-scheme: dark)');
const isDark = () => (document.documentElement.dataset.theme || (darkQuery.matches ? 'dark' : 'light')) === 'dark';
function renderTheme() {
  setIcon($('theme'), isDark() ? 'sun' : 'moon');
  label($('theme'), t(isDark() ? 'themeToLight' : 'themeToDark'));
  drawSample();
}
function setUiLang(code) {
  uiLang = code;
  store.set('ui', code);
  renderAll();
}
function renderAll() {
  document.documentElement.lang = uiLang;
  $('moodNote').textContent = '';
  for (const n of document.querySelectorAll('[data-i18n]')) n.textContent = t(n.dataset.i18n);
  for (const n of document.querySelectorAll('[data-i18n-label]')) n.setAttribute('aria-label', t(n.dataset.i18nLabel));
  for (const n of document.querySelectorAll('[data-i18n-placeholder]')) n.placeholder = t(n.dataset.i18nPlaceholder);
  for (const b of document.querySelectorAll('[data-ui]')) b.setAttribute('aria-pressed', String(b.dataset.ui === uiLang));
  $('advice').hidden = true;
  show('error', '');
  cloneError('');
  renderTheme();
  renderStatus();
  renderLanguages();
  renderVoices();
  renderCount();
  renderMoods();
  renderCreator();
  renderResult();
  renderHistory();
}

/* ---------- events ---------- */

function wire() {
  const on = (id, event, fn) => $(id).addEventListener(event, fn);
  on('modeBuiltin', 'click', () => setMode('builtin'));
  on('modeClone', 'click', () => setMode('clone'));
  on('newVoice', 'click', () => { state.mode = 'clone'; setCreating(true); $('creatorTitle').scrollIntoView({ block: 'nearest' }); });
  on('closeCreator', 'click', () => setMode(state.cloned.length ? 'clone' : 'builtin'));
  on('script', 'input', () => { renderCount(); show('error', ''); });
  on('example', 'click', nextExample);
  for (const b of document.querySelectorAll('[data-insert]')) {
    b.addEventListener('mousedown', (e) => e.preventDefault());
    b.addEventListener('click', () => insertTag(b.dataset.insert));
  }
  document.addEventListener('selectionchange', () => { if (document.activeElement === $('script')) renderMoods(); });
  for (const [id, usual] of [['strength', 'normal'], ['pauses', 'natural']]) {
    $(id).value = store.get(id) || usual;
    if (!$(id).value) $(id).value = usual;
    on(id, 'change', () => { store.set(id, $(id).value); if (id === 'strength') prepare(state.mood); });
  }
  $('breaths').checked = store.get('breaths') !== 'off';
  on('breaths', 'change', () => store.set('breaths', $('breaths').checked ? 'on' : 'off'));
  on('go', 'click', generate);
  on('adviceClose', 'click', () => { $('advice').hidden = true; $('script').focus(); });
  for (const r of document.querySelectorAll('[name=seedMode]'))
    r.addEventListener('change', () => { $('seed').disabled = document.querySelector('[name=seedMode]:checked').value === 'random'; });

  on('play', 'click', () => { samplePlayer.pause(); player.toggle(); });
  on('speed', 'click', (e) => {
    const rate = Number(e.target.closest('[data-rate]')?.dataset.rate);
    if (rate) { player.setRate(rate); store.set('rate', rate); renderTransport(); requestDraw(); }
  });
  on('dlWav', 'click', () => saveFile(state.clip.wav(), fileName(state.clip, 'wav')));
  on('dlMp3', 'click', async () => {
    const clip = state.clip;
    state.resNotice = '';
    try {
      saveFile(await (await api(`/api/clips/${encodeURIComponent(clip.id)}.mp3`)).blob(), fileName(clip, 'mp3'));
    } catch (e) { state.resNotice = e.status === 404 ? t('errMp3Gone') : e.message; }
    if (state.clip === clip) renderStats();
  });
  const wave = $('wave');
  const seekTo = (e) => {
    const clip = state.clip, box = wave.getBoundingClientRect();
    if (clip?.length && player.clip === clip) player.seek(((e.clientX - box.left) / box.width) * (clip.done ? clip.duration : clip.guess));
  };
  wave.addEventListener('pointerdown', (e) => { if (e.button === 0) { wave.setPointerCapture(e.pointerId); seekTo(e); } });
  wave.addEventListener('pointermove', (e) => { if (wave.hasPointerCapture(e.pointerId) && player.mode === 'file') seekTo(e); });
  wave.addEventListener('keydown', (e) => {
    const at = player.position, move = { ArrowLeft: at - 1, ArrowDown: at - 1, ArrowRight: at + 1, ArrowUp: at + 1, PageDown: at - 5, PageUp: at + 5, Home: 0, End: Infinity }[e.key];
    if (move !== undefined && state.clip?.length) { e.preventDefault(); player.seek(move); }
    else if ((e.key === ' ' || e.key === 'Enter') && !e.ctrlKey && state.clip?.length) { e.preventDefault(); player.toggle(); }
  });
  on('words', 'click', seekToWord);
  for (const name of ['wheel', 'touchmove']) $('words').addEventListener(name, () => { userScrolled = performance.now(); }, { passive: true });
  on('histClear', 'click', () => { state.history = []; renderHistory(); });

  on('refLang', 'change', changeRefLang);
  on('restore', 'click', restorePrompt);
  on('transcript', 'input', renderSteps);
  on('cloneName', 'input', renderSteps);
  on('consent', 'change', renderSteps);
  on('record', 'click', () => (recorder.active ? recorder.stop() : recorder.start()));
  on('drop', 'click', () => $('file').click());
  on('file', 'change', () => { if ($('file').files[0]) useAudio($('file').files[0], true); });
  on('samplePlay', 'click', () => { if (samplePlayer.paused) { player.pause(); samplePlayer.play().catch(() => {}); } else samplePlayer.pause(); });
  on('sampleClear', 'click', () => { clearSample(); if (creator.uploaded) { creator.uploaded = false; restorePrompt(); } renderCreator(); $('record').focus(); });
  on('saveVoice', 'click', saveVoice);
  // A file dropped anywhere on the cloning card counts; elsewhere the browser must not open it.
  for (const name of ['dragover', 'drop', 'dragleave']) document.addEventListener(name, (e) => {
    if (!e.dataTransfer?.types.includes('Files')) return;
    const inside = !$('creator').hidden && $('creator').contains(e.target);
    if (name !== 'dragleave') e.preventDefault();
    $('drop').classList.toggle('over', name === 'dragover' && inside);
    if (name === 'drop' && inside && !recorder.active && e.dataTransfer.files[0]) useAudio(e.dataTransfer.files[0], true);
  });

  on('confirmNo', 'click', () => confirmBox.close());
  on('confirmYes', 'click', deleteVoice);
  for (const b of document.querySelectorAll('[data-ui]')) b.addEventListener('click', () => setUiLang(b.dataset.ui));
  on('theme', 'click', () => {
    const next = isDark() ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    store.set('theme', next);
    renderTheme();
  });
  darkQuery.addEventListener('change', renderTheme);
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !e.repeat && !confirmBox.open && !state.gen) { e.preventDefault(); generate(); }
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(0); });
  new ResizeObserver(() => { requestDraw(); drawSample(); }).observe($('result').parentElement);
}

wire();
renderAll();
poll();
