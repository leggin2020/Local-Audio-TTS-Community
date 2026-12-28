'use strict';
/* Updates: the notice at the top, its progress, and the window behind the version in the footer.
   Apart from app.js, and using only i18n.js, so that a fault there can't block the update that fixes it. */
(() => {
  const EVERY = 6 * 3600e3, LATER = 24 * 3600e3;
  const PROGRESS = { download: 12, components: 40, test: 75 };
  const $ = (id) => document.getElementById(id);
  const keep = (key, value, box = localStorage) => { try { box.setItem('neutts.' + key, value); } catch { /* storage blocked */ } };
  const kept = (key, box = localStorage) => { try { return box.getItem('neutts.' + key); } catch { return null; } };

  let info = null;           // the server's last report
  let loaded;                // the version this page came from
  let restarting = 0;        // when the app was told to restart
  let done = null;           // the update that has just been installed, to announce it
  let checking = false, checkError = '', shownNotes = '', timer;

  /* ---------- server ---------- */

  async function ask(path, body) {
    const options = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
    const r = await fetch(path, { ...options, cache: 'no-store', signal: AbortSignal.timeout(60000) });
    const answer = await r.json();
    if (!r.ok) throw Object.assign(new Error(fromServer(answer.error)), { status: r.status });
    return answer;
  }
  async function refresh() {
    clearTimeout(timer);
    try {
      take(await ask('/api/update'));
    } catch { /* closed or restarting: app.js says so when it isn't an update */ }
    render();
    const busy = restarting || info?.state === 'working' || info?.state === 'ready';
    timer = setTimeout(refresh, busy ? 800 : document.hidden ? 60000 : 15000);
  }
  function take(report) {
    info = report;
    if (loaded === undefined) loaded = info.version.commit;
    if (info.version.commit !== loaded) return reload();
    if (restarting && info.state !== 'ready') restarting = 0; // it came back as it was: info.error says why
    if (info.state === 'ready' && info.restarts && !restarting && idle()) restart(false);
  }
  async function check(force) {
    if (checking) return;
    checking = true;
    checkError = '';
    render();
    try {
      take(await ask('/api/update/check', { force }));
    } catch (e) {
      if (force) checkError = e.status ? e.message : t('errOffline');
    }
    checking = false;
    render();
    if (force && $('updates').open) $('updatesGo').focus(); // it was off while checking
  }
  async function start() {
    $('updates').close();
    keep('updateLater', '');
    try {
      take(await ask('/api/update/start', {}));
    } catch { /* refresh() shows what happened */ }
    refresh();
  }
  async function restart(force) {
    restarting = Date.now();
    render();
    try {
      await ask('/api/update/restart', { force });
    } catch (e) {
      if (e.status) restarting = 0; // busy: refresh() tries again
    }
  }

  /** Whether a restart would interrupt nothing on this page. */
  function idle() {
    try {
      return !state.gen && !player.playing && !recorder.active && !creator.sample && !creator.saving;
    } catch { return true; } // app.js did not start
  }
  function reload() {
    keep('draft', $('script').value, sessionStorage);
    try { keep('lang', state.lang); keep('voice', state.voice); } catch { /* app.js did not start */ }
    keep('updated', JSON.stringify(info.version), sessionStorage);
    location.reload();
  }

  /* ---------- page ---------- */

  function versionName(version) {
    if (!version?.commit) return t('versionUnknown');
    const date = new Date(typeof version.date === 'number' ? version.date * 1000 : version.date);
    return `${date.toLocaleDateString(uiLang, { dateStyle: 'medium' })} (${version.commit.slice(0, 7)})`;
  }
  function snoozed() {
    const [commit, until] = (kept('updateLater') || '').split(' ');
    return commit === info.latest?.commit && Date.now() < Number(until);
  }
  /** What the notice says now, or null when there is nothing to say. */
  function notice() {
    if (restarting) return { title: 'updRestarting', text: info?.installer ? 'updInstaller' : Date.now() - restarting > 60000 ? 'updSlow' : 'updBack', progress: 95 };
    if (!info) return null;
    if (info.state === 'working') return { title: 'updWorking', text: { download: 'updDownload', components: 'updComponents', test: 'updTest' }[info.step] || 'updDownload', extra: 'updKeepUsing', progress: PROGRESS[info.step] || 5 };
    if (info.state === 'ready' && !info.restarts) return { title: 'updReady', text: 'updReopen' };
    if (info.state === 'ready') return { title: 'updReady', text: 'updWaiting', go: 'updRestartNow' };
    if (info.state === 'available' && (info.error || !snoozed())) return { title: 'updAvailable', text: 'updText', notes: info.latest.notes, go: info.error ? 'updRetry' : 'updGo', later: 'updLater', error: info.error };
    if (info.error) return { title: 'updFailed', text: '', error: info.error, later: 'updClose' };
    if (done) return { title: 'updDone', text: 'updDoneText', good: true, later: 'updClose' };
    return null;
  }
  function put(at, text) { // only when it changes, because screen readers announce it
    const node = typeof at === 'string' ? $(at) : at;
    if (node.textContent !== text) node.textContent = text;
  }
  function render() {
    const now = notice();
    document.documentElement.toggleAttribute('data-restarting', !!restarting);
    $('update').hidden = !now;
    if (now) {
      $('update').querySelector('use').setAttribute('href', now.good ? '#i-check' : '#i-update');
      put('updateTitle', t(now.title));
      put('updateText', [now.text && t(now.text), now.extra && t(now.extra)].filter(Boolean).join(' '));
      put('updateError', now.error ? fromServer(now.error) : '');
      $('updateError').hidden = !now.error;
      $('updateProgress').hidden = !now.progress;
      $('updateProgress').value = now.progress || 0;
      $('updateProgress').setAttribute('aria-label', t('updWorking'));
      const notes = now.notes || [];
      $('updateNews').hidden = !notes.length;
      if (shownNotes !== notes.join('\n')) {
        shownNotes = notes.join('\n');
        $('updateNotes').replaceChildren(...notes.map((text) => Object.assign(document.createElement('li'), { textContent: text })));
      }
      for (const [id, key] of [['updateGo', now.go], ['updateLater', now.later]]) {
        $(id).hidden = !key;
        if (key) put(id, t(key));
      }
    }
    for (const n of document.querySelectorAll('#update [data-i18n], #updates [data-i18n]')) put(n, t(n.dataset.i18n));
    const waiting = info?.state === 'available';
    put('version', waiting ? t('updAvailable') : t('version', { v: versionName(info?.version) }));
    $('version').classList.toggle('new', waiting);
    put('updatesVersion', t('version', { v: versionName(info?.version) }));
    put('updatesState', checking ? t('updChecking') : checkError || (waiting ? t('updNewest', { v: versionName(info.latest) }) : t({ current: 'updCurrent', working: 'updWorking', ready: 'updReady' }[info?.state] || 'updNotChecked')));
    put('updatesGo', t(waiting ? 'updGo' : 'updCheck'));
    $('updatesGo').disabled = checking || !['idle', 'current', 'available'].includes(info?.state);
  }

  /* ---------- start ---------- */

  const automatic = () => kept('autoUpdate') !== 'off';
  $('updateGo').addEventListener('click', () => (info.state === 'ready' ? restart(true) : start()));
  $('updateLater').addEventListener('click', () => {
    if (info.state === 'available') keep('updateLater', `${info.latest.commit} ${Date.now() + LATER}`);
    info.error = done = null;
    render();
  });
  $('version').addEventListener('click', () => { checkError = ''; render(); $('updates').showModal(); });
  $('updatesClose').addEventListener('click', () => $('updates').close());
  $('updatesGo').addEventListener('click', () => (info.state === 'available' ? start() : check(true)));
  $('autoUpdate').checked = automatic();
  $('autoUpdate').addEventListener('change', () => { keep('autoUpdate', $('autoUpdate').checked ? 'on' : 'off'); if (automatic()) check(false); });
  for (const b of document.querySelectorAll('[data-ui]')) b.addEventListener('click', () => setTimeout(render));

  const draft = kept('draft', sessionStorage), updated = kept('updated', sessionStorage);
  try { sessionStorage.removeItem('neutts.draft'); sessionStorage.removeItem('neutts.updated'); } catch { /* storage blocked */ }
  if (draft) { $('script').value = draft; $('script').dispatchEvent(new Event('input')); }
  if (updated) done = JSON.parse(updated);

  refresh().then(() => { if (automatic()) check(false); });
  setInterval(() => { if (automatic()) check(false); }, EVERY);
})();
