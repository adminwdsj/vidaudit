<script lang="ts">
  type BadgeSize = 'sm' | 'md' | 'lg';

  interface Props {
    value?: string | null;
    size?: BadgeSize;
  }

  let { value = '—', size = 'md' }: Props = $props();

  function getTone(grade: string) {
    if (grade === 'SSS') return 'sss';
    if (grade.startsWith('S')) return 's';
    if (grade.startsWith('A')) return 'a';
    if (grade.startsWith('B')) return 'b';
    if (grade.startsWith('C')) return 'c';
    return 'd';
  }

  let normalized = $derived(String(value || '—').trim().toUpperCase() || '—');
  let tone = $derived(getTone(normalized));
  let badgeClass = $derived(['grade-badge', `grade-badge--${tone}`, `grade-badge--${size}`].join(' '));
</script>

<span class={badgeClass}>{normalized}</span>

<style>
  .grade-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: var(--radius-md);
    font-weight: 700;
    letter-spacing: 0.05em;
    white-space: nowrap;
    text-shadow: 0 1px 3px rgba(0, 0, 0, 0.8);
  }

  .grade-badge--sm { min-width: 2rem; padding: 0.15rem 0.5rem; font-size: 0.7rem; }
  .grade-badge--md { min-width: 2.5rem; padding: 0.25rem 0.625rem; font-size: 0.75rem; }
  .grade-badge--lg { min-width: 3rem; padding: 0.35rem 0.75rem; font-size: 1.25rem; border-radius: 0; }

  .grade-badge--sss { background: var(--grade-sss-bg); color: var(--grade-sss-fg); border: 1px solid var(--grade-sss-border); box-shadow: var(--grade-sss-glow); font-weight: 900; letter-spacing: 0.1em; }
  .grade-badge--s { background: var(--grade-s-bg); color: var(--grade-s-fg); border: 1px solid var(--grade-s-border); box-shadow: var(--grade-s-glow); font-weight: 800; letter-spacing: 0.08em; }
  .grade-badge--a { background: var(--grade-a-bg); color: var(--grade-a-fg); border: 1px solid var(--grade-a-border); box-shadow: var(--grade-a-glow); }
  .grade-badge--b { background: var(--grade-b-bg); color: var(--grade-b-fg); border: 1px solid var(--grade-b-border); box-shadow: var(--grade-b-glow); }
  .grade-badge--c { background: var(--grade-c-bg); color: var(--grade-c-fg); border: 1px solid var(--grade-c-border); box-shadow: var(--grade-c-glow); }
  .grade-badge--d { background: var(--grade-d-bg); color: var(--grade-d-fg); border: 1px solid var(--grade-d-border); box-shadow: var(--grade-d-glow); }
</style>
