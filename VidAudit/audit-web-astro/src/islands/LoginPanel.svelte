<script lang="ts">
  import { onMount } from 'svelte';
  import { fetchSessionState, loginWithPassword, logoutSession } from '../lib/api';
  import type { SessionState } from '../lib/report-types';

  type Tone = 'neutral' | 'success' | 'danger' | 'attention';

  let password = $state('');
  let loading = $state(true);
  let submitting = $state(false);
  let loggingOut = $state(false);
  let session = $state<SessionState>({ authenticated: false, mode: 'none', session_enabled: false, token_enabled: false });
  let noticeMessage = $state('');
  let noticeTone = $state<Tone>('neutral');

  let nextHref = $derived.by(() => {
    if (typeof window === 'undefined') return '/';
    const raw = new URLSearchParams(window.location.search).get('next') || '/';
    if (!raw.startsWith('/')) return '/';
    return raw;
  });
  let canSubmit = $derived(!submitting && password.trim().length > 0);
  let isLoggedIn = $derived(Boolean(session.authenticated));
  let hasLegacyTokenMode = $derived(session.mode === 'token');
  let statusTitle = $derived.by(() => {
    if (isLoggedIn) return '已登录';
    if (session.session_enabled) return '请输入管理员密码';
    if (session.token_enabled) return '当前仅启用了兼容 token';
    return '当前服务未启用登录保护';
  });
  let statusDescription = $derived.by(() => {
    if (isLoggedIn && session.mode === 'session') {
      return session.expires_at ? `当前会话有效期到 ${formatTime(session.expires_at)}。` : '当前浏览器已经完成登录。';
    }
    if (isLoggedIn && hasLegacyTokenMode) {
      return '当前浏览器是通过兼容 token 访问进来的。网页登录已不是主流程，但仍可继续使用。';
    }
    if (session.session_enabled) {
      return '登录成功后，这个浏览器会自动带上会话，不用再手填访问令牌。';
    }
    if (session.token_enabled) {
      return '后端还没启用管理员密码登录，只保留了旧 token 兼容入口。';
    }
    return '当前服务没有启用额外鉴权，直接进入系统即可。';
  });

  onMount(() => {
    void refreshSession();
  });

  async function refreshSession() {
    loading = true;
    try {
      session = await fetchSessionState();
      if (!session.session_enabled && !session.token_enabled) {
        noticeTone = 'success';
        noticeMessage = '当前服务没有额外登录门槛，你可以直接进入首页或系统设置。';
      }
    } catch (error) {
      noticeTone = 'danger';
      noticeMessage = toErrorMessage(error, '登录状态读取失败，请刷新页面再试。');
    } finally {
      loading = false;
    }
  }

  async function handleLogin() {
    if (!canSubmit) return;
    submitting = true;
    noticeMessage = '';

    try {
      session = await loginWithPassword(password.trim());
      password = '';
      noticeTone = 'success';
      noticeMessage = '登录成功，正在带你回到系统。';
      window.setTimeout(() => {
        window.location.href = nextHref || '/';
      }, 240);
    } catch (error) {
      noticeTone = 'danger';
      noticeMessage = toErrorMessage(error, '登录失败，请稍后重试。');
    } finally {
      submitting = false;
    }
  }

  async function handleLogout() {
    if (loggingOut) return;
    loggingOut = true;
    noticeMessage = '';

    try {
      await logoutSession();
      session = await fetchSessionState();
      noticeTone = 'success';
      noticeMessage = '已退出登录。';
    } catch (error) {
      noticeTone = 'danger';
      noticeMessage = toErrorMessage(error, '退出登录失败，请刷新后再试。');
    } finally {
      loggingOut = false;
    }
  }

  function formatTime(value?: string | null) {
    if (!value) return '—';
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return '—';
    return new Intl.DateTimeFormat('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(parsed);
  }

  function toErrorMessage(error: unknown, fallback: string) {
    if (error instanceof Error && error.message.trim()) return error.message;
    return fallback;
  }
</script>

<section class="login-shell surface-panel-strong">
  <div class="login-head">
    <div>
      <div class="ui-kicker">Admin access</div>
      <h2>{statusTitle}</h2>
      <p>{statusDescription}</p>
    </div>

    <div class="login-actions-top">
      <a class="login-link" href="/">回首页</a>
      <a class="login-link" href="/settings">去系统设置</a>
    </div>
  </div>

  {#if noticeMessage}
    <div class="login-notice" data-tone={noticeTone}>{noticeMessage}</div>
  {/if}

  {#if loading}
    <div class="login-loading">正在读取当前登录状态…</div>
  {:else if isLoggedIn}
    <div class="login-card-grid">
      <div class="login-status-card">
        <div class="login-status-label">当前状态</div>
        <div class="login-status-value">{session.mode === 'session' ? '管理员会话已生效' : '兼容 token 访问中'}</div>
        <div class="login-status-meta">Next：{nextHref || '/'}</div>
      </div>

      <div class="login-button-row">
        <a class="login-button login-button--primary" href={nextHref || '/'}>进入系统</a>
        <a class="login-button login-button--secondary" href="/settings">进入系统设置</a>
        {#if session.mode === 'session'}
          <button class="login-button login-button--ghost" type="button" onclick={handleLogout} disabled={loggingOut}>
            {loggingOut ? '退出中…' : '退出登录'}
          </button>
        {/if}
      </div>
    </div>
  {:else if session.session_enabled}
    <form class="login-form" onsubmit={(event) => {
      event.preventDefault();
      void handleLogin();
    }}>
      <label class="login-field">
        <span>管理员密码</span>
        <input
          type="password"
          bind:value={password}
          placeholder="输入 AUDIT_ADMIN_PASSWORD"
          autocomplete="current-password"
          spellcheck="false"
        />
      </label>

      <div class="login-button-row">
        <button class="login-button login-button--primary" type="submit" disabled={!canSubmit}>
          {submitting ? '登录中…' : '登录'}
        </button>
        <a class="login-button login-button--secondary" href="/">先回首页看看</a>
      </div>
    </form>
  {:else}
    <div class="login-card-grid">
      <div class="login-status-card">
        <div class="login-status-label">当前状态</div>
        <div class="login-status-value">未启用管理员密码登录</div>
        <div class="login-status-meta">请先在服务端 .env 配置 `AUDIT_ADMIN_PASSWORD` 和 `AUDIT_SESSION_SECRET`。</div>
      </div>
      <div class="login-button-row">
        <a class="login-button login-button--primary" href="/">直接进入首页</a>
        <a class="login-button login-button--secondary" href="/settings">去系统设置</a>
      </div>
    </div>
  {/if}
</section>

<style>
  .login-shell {
    display: grid;
    gap: 18px;
    padding: 24px;
    border: 1px solid var(--border);
    background: var(--surface-card);
  }

  .login-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
  }

  .login-head h2 {
    margin: 4px 0 8px;
    font-size: 28px;
    line-height: 1.15;
    color: var(--text-primary);
  }

  .login-head p {
    margin: 0;
    max-width: 760px;
    color: var(--text-secondary);
    line-height: 1.7;
  }

  .login-actions-top {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }

  .login-link {
    display: inline-flex;
    align-items: center;
    min-height: 36px;
    padding: 0 14px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text-secondary);
    font-size: 13px;
  }

  .login-link:hover {
    color: var(--text-primary);
    background: var(--surface-card-hover);
  }

  .login-notice,
  .login-loading,
  .login-status-card {
    border: 1px solid var(--border);
    background: var(--surface);
    padding: 14px 16px;
    color: var(--text-secondary);
    line-height: 1.7;
  }

  .login-notice[data-tone='success'] {
    border-color: rgba(142, 182, 148, 0.24);
    background: rgba(142, 182, 148, 0.08);
    color: #dbeedc;
  }

  .login-notice[data-tone='danger'] {
    border-color: rgba(203, 143, 134, 0.28);
    background: rgba(203, 143, 134, 0.12);
    color: #f1cdc7;
  }

  .login-form,
  .login-card-grid {
    display: grid;
    gap: 16px;
  }

  .login-field {
    display: grid;
    gap: 8px;
  }

  .login-field span,
  .login-status-label {
    font-size: 12px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--text-muted);
  }

  .login-field input {
    width: 100%;
    min-height: 48px;
    border: 1px solid var(--border-strong, var(--border));
    background: color-mix(in srgb, var(--surface) 72%, black 28%);
    color: var(--text-primary);
    padding: 0 14px;
    font-size: 15px;
  }

  .login-field input::placeholder {
    color: var(--text-muted);
  }

  .login-status-value {
    margin-top: 4px;
    font-size: 20px;
    color: var(--text-primary);
  }

  .login-status-meta {
    margin-top: 6px;
    color: var(--text-muted);
    font-size: 13px;
  }

  .login-button-row {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

  .login-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 42px;
    padding: 0 16px;
    border: 1px solid var(--border);
    font-size: 14px;
    color: var(--text-primary);
    background: var(--surface);
  }

  .login-button--primary {
    background: var(--text-primary);
    color: var(--surface);
    border-color: var(--text-primary);
  }

  .login-button--secondary:hover,
  .login-button--ghost:hover,
  .login-button--primary:hover,
  .login-button:hover,
  .login-button:focus-visible {
    opacity: 0.92;
  }

  .login-button:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }
</style>
