import type { ReportKindFilter, ReportSortKey, ReportViewMode } from './report-types';

const STORAGE_KEY = 'audit-home-feed-state-v1';

export interface FeedUiStateSnapshot {
  keyword: string;
  kindFilter: ReportKindFilter;
  categoryFilter: string;
  sortKey: ReportSortKey;
  viewMode: ReportViewMode;
}

export const DEFAULT_FEED_UI_STATE: FeedUiStateSnapshot = {
  keyword: '',
  kindFilter: 'all',
  categoryFilter: 'all',
  sortKey: 'recent',
  viewMode: 'cards',
};

function canUseStorage() {
  return typeof window !== 'undefined' && typeof localStorage !== 'undefined';
}

export function readFeedUiState(): FeedUiStateSnapshot {
  if (!canUseStorage()) return { ...DEFAULT_FEED_UI_STATE };

  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_FEED_UI_STATE };
    const parsed = JSON.parse(raw) as Partial<FeedUiStateSnapshot>;
    return {
      keyword: typeof parsed.keyword === 'string' ? parsed.keyword : DEFAULT_FEED_UI_STATE.keyword,
      kindFilter: (parsed.kindFilter as ReportKindFilter) || DEFAULT_FEED_UI_STATE.kindFilter,
      categoryFilter: typeof parsed.categoryFilter === 'string' ? parsed.categoryFilter : DEFAULT_FEED_UI_STATE.categoryFilter,
      sortKey: (parsed.sortKey as ReportSortKey) || DEFAULT_FEED_UI_STATE.sortKey,
      viewMode: (parsed.viewMode as ReportViewMode) || DEFAULT_FEED_UI_STATE.viewMode,
    };
  } catch {
    return { ...DEFAULT_FEED_UI_STATE };
  }
}

export function persistFeedUiState(snapshot: FeedUiStateSnapshot) {
  if (!canUseStorage()) return;

  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(snapshot));
  } catch {
    // ignore persistence issues
  }
}
