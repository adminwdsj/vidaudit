<script lang="ts">
  import { onMount } from 'svelte';

  type Theme = 'dark' | 'light';

  const STORAGE_KEY = 'audit-ui-theme';
  const DEFAULT_THEME: Theme = 'light';

  function normalizeTheme(value: string | null | undefined): Theme | null {
    if (value === 'dark' || value === 'light') {
      return value;
    }

    return null;
  }

  function readStoredTheme(): Theme | null {
    if (typeof localStorage === 'undefined') {
      return null;
    }

    try {
      return normalizeTheme(localStorage.getItem(STORAGE_KEY));
    } catch {
      return null;
    }
  }

  function resolveTheme(): Theme {
    if (typeof document === 'undefined') {
      return DEFAULT_THEME;
    }

    const root = document.documentElement;

    return normalizeTheme(root.dataset.theme) ?? readStoredTheme() ?? DEFAULT_THEME;
  }

  let theme = $state<Theme>(resolveTheme());
  let switchLabel = $derived(
    theme === 'dark' ? '当前为深色主题，点击切换到浅色主题' : '当前为浅色主题，点击切换到深色主题',
  );

  function applyTheme(nextTheme: Theme) {
    theme = nextTheme;

    if (typeof document !== 'undefined') {
      const root = document.documentElement;
      root.dataset.theme = nextTheme;
      root.style.colorScheme = nextTheme === 'light' ? 'light' : 'dark';
    }

    if (typeof localStorage !== 'undefined') {
      try {
        localStorage.setItem(STORAGE_KEY, nextTheme);
      } catch {
        return;
      }
    }
  }

  function handleToggle() {
    applyTheme(theme === 'dark' ? 'light' : 'dark');
  }

  function handleStorage(event: StorageEvent) {
    if (event.key !== STORAGE_KEY) {
      return;
    }

    applyTheme(normalizeTheme(event.newValue) ?? DEFAULT_THEME);
  }

  onMount(() => {
    applyTheme(resolveTheme());
  });
</script>

<svelte:window onstorage={handleStorage} />

<button
  type="button"
  class="theme-toggle"
  data-theme={theme}
  role="switch"
  aria-checked={theme === 'light'}
  aria-label={switchLabel}
  title={switchLabel}
  onclick={handleToggle}
>
  <span class="toggle-label">Theme</span>
  <span class="toggle-track" aria-hidden="true">
    <span class={theme === 'dark' ? 'toggle-option is-active' : 'toggle-option'}>Dark</span>
    <span class={theme === 'light' ? 'toggle-option is-active' : 'toggle-option'}>Light</span>
  </span>
</button>

<style>
  .theme-toggle {
    display: inline-grid;
    grid-template-columns: auto auto;
    align-items: center;
    gap: 8px;
    min-height: 30px;
    padding: 4px 6px 4px 10px;
    border: 1px solid var(--panel-border-strong);
    border-radius: 2px;
    background: var(--panel-bg-strong);
    color: var(--text-secondary);
    font-family: var(--font-label);
    font-size: 10px;
    line-height: 1;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    cursor: pointer;
    user-select: none;
    touch-action: manipulation;
    transition:
      border-color 160ms ease,
      background-color 160ms ease,
      color 160ms ease;
  }

  .theme-toggle:hover {
    border-color: var(--outline);
    color: var(--text-primary);
  }

  .theme-toggle:focus-visible {
    outline: none;
    border-color: var(--accent);
    box-shadow: 0 0 0 1px var(--accent);
  }

  .toggle-label {
    white-space: nowrap;
    opacity: 0.82;
  }

  .toggle-track {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 2px;
    min-width: 76px;
    padding: 2px;
    border: 1px solid var(--panel-border);
    border-radius: 2px;
    background: var(--surface-container-high);
  }

  .toggle-option {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 18px;
    padding: 0 8px;
    color: var(--text-dim);
    transition:
      color 160ms ease,
      background-color 160ms ease,
      box-shadow 160ms ease;
  }

  .toggle-option.is-active {
    color: var(--text-primary);
    background: var(--highlight-bg);
    box-shadow: inset 0 0 0 1px var(--highlight-border);
  }

  .theme-toggle[data-theme='light'] .toggle-option.is-active {
    color: var(--accent);
  }

  @media (prefers-reduced-motion: reduce) {
    .theme-toggle,
    .toggle-option {
      transition: none;
    }
  }
</style>
