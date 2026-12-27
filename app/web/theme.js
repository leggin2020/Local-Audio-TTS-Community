/* Runs before the first paint so the saved theme and language never flash. */
(function () {
  var root = document.documentElement, theme = null, ui = null;
  try { theme = localStorage.getItem('neutts.theme'); ui = localStorage.getItem('neutts.ui'); } catch (e) { /* storage blocked */ }
  if (theme === 'light' || theme === 'dark') root.dataset.theme = theme;
  root.lang = ui === 'en' || ui === 'es' ? ui : /^es\b/i.test(navigator.language || '') ? 'es' : 'en';
})();
