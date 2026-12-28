// Apply the saved choice before the first stylesheet paints.
(() => {
  const key = 'landslide-theme';
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  let choice;
  try { choice = localStorage.getItem(key); } catch {}
  function apply() {
    const dark = choice === 'dark' || (choice !== 'light' && system.matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    const button = document.getElementById('theme-toggle');
    if (button) {
      const action = dark ? 'Switch to light mode' : 'Switch to dark mode';
      button.title = action;
      button.setAttribute('aria-label', action);
      button.setAttribute('aria-pressed', String(dark));
    }
  }
  apply();
  document.addEventListener('DOMContentLoaded', () => {
    apply();
    document.getElementById('theme-toggle').onclick = () => {
      choice = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem(key, choice); } catch {}
      apply();
    };
  });
  system.addEventListener?.('change', apply);
  window.addEventListener('storage', e => {
    if (e.key === key) { choice = e.newValue; apply(); }
  });
  window.addEventListener('pageshow', e => {
    if (e.persisted) {
      try { choice = localStorage.getItem(key); } catch {}
      apply();
    }
  });
})();
