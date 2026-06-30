export function toNumber(value: unknown, fallback = 0): number {
  if (value === null || value === undefined || value === '') {
    return fallback;
  }

  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : fallback;
}

export function toNullableNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === '') {
    return null;
  }

  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : null;
}

export function toBoolean(value: unknown): boolean {
  if (typeof value === 'boolean') return value;
  if (typeof value === 'number') return value > 0;
  const text = String(value || '').trim().toLowerCase();
  return ['1', 'true', 'yes', 'on'].includes(text);
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function parseLooseDate(value: unknown): number {
  const text = String(value || '').trim();
  if (!text) return 0;

  if (/^\d{8}$/.test(text)) {
    const year = Number(text.slice(0, 4));
    const month = Number(text.slice(4, 6)) - 1;
    const day = Number(text.slice(6, 8));
    return new Date(year, month, day).getTime();
  }

  const timestamp = Date.parse(text);
  return Number.isFinite(timestamp) ? timestamp : 0;
}

export function formatDate(value: unknown): string {
  const text = String(value || '').trim();
  if (!text) return '—';

  if (/^\d{8}$/.test(text)) {
    return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`;
  }

  const timestamp = parseLooseDate(text);
  if (!timestamp) return text;

  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(timestamp);
}

export function formatDateTime(value: unknown): string {
  const timestamp = parseLooseDate(value);
  if (!timestamp) return '—';

  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(timestamp);
}

export function formatRelativeTime(value: unknown): string {
  const timestamp = parseLooseDate(value);
  if (!timestamp) return '';

  const diffMs = Date.now() - timestamp;
  const absMs = Math.abs(diffMs);
  const minute = 60 * 1000;
  const hour = 60 * minute;
  const day = 24 * hour;

  if (absMs < minute) return '刚刚生成';
  if (absMs < hour) return `${Math.max(1, Math.round(absMs / minute))} 分钟前`;
  if (absMs < day) return `${Math.max(1, Math.round(absMs / hour))} 小时前`;
  if (absMs < 7 * day) return `${Math.max(1, Math.round(absMs / day))} 天前`;
  return formatDateTime(value);
}

export function formatCompactCount(value: number | null | undefined): string {
  const numeric = toNumber(value, 0);
  if (!numeric) return '—';
  if (numeric >= 100000000) return `${(numeric / 100000000).toFixed(1)}亿`;
  if (numeric >= 10000) return `${(numeric / 10000).toFixed(1)}万`;
  return numeric.toLocaleString('zh-CN');
}

export function formatDuration(value: number | null | undefined): string {
  const totalSeconds = Math.max(0, Math.round(toNumber(value, 0)));
  if (!totalSeconds) return '—';

  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const remain = totalSeconds % 60;

  if (hours > 0) {
    return `${hours} 小时 ${minutes} 分 ${remain} 秒`;
  }

  if (minutes > 0) {
    return `${minutes} 分 ${remain} 秒`;
  }

  return `${remain} 秒`;
}

export function formatDurationShort(value: number | null | undefined): string {
  const totalSeconds = Math.max(0, Math.round(toNumber(value, 0)));
  if (!totalSeconds) return '—';

  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const remain = totalSeconds % 60;

  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0 && remain === 0) return `${minutes}m`;
  if (minutes > 0) return `${minutes}m ${remain}s`;
  return `${remain}s`;
}

export function formatRiskLevel(value: unknown): string {
  const text = String(value || '').trim().toLowerCase();
  if (!text) return '未标注';
  if (text === 'low') return '低';
  if (text === 'medium') return '中';
  if (text === 'high') return '高';
  return String(value || '未标注');
}

export function formatLearningValue(value: unknown): string {
  const text = String(value || '').trim().toLowerCase();
  if (!text) return '未标注';
  if (text === 'low') return '低';
  if (text === 'medium') return '中';
  if (text === 'high') return '高';
  return String(value || '未标注');
}

export function formatScore(value: unknown): string {
  const text = String(value || '').trim();
  return text || '—';
}

export function formatPlainTextSummary(value: unknown): string {
  const text = String(value || '').trim();
  if (!text) return '';

  return text
    .replace(/\*\*(.*?)\*\*/g, '$1')
    .replace(/__(.*?)__/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\[(.*?)\]\((.*?)\)/g, '$1')
    .replace(/^#{1,6}\s*/gm, '')
    .replace(/\r?\n+/g, ' ')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

export function formatPercentage(value: unknown, digits = 0): string {
  const numeric = toNullableNumber(value);
  if (numeric === null) return '—';
  return `${(numeric * 100).toFixed(digits)}%`;
}

export function formatPredictionLabel(label: string, value: unknown): string {
  const text = String(value || '').trim();
  return text ? `${label}：${text}` : `${label}：暂无预测`;
}
