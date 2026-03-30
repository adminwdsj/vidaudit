import { writable } from 'svelte/store';

export interface PlayerState {
  currentTime: number;
  duration: number;
  isPlaying: boolean;
  vid: string;
  version: number;
}

const initialPlayerState: PlayerState = {
  currentTime: 0,
  duration: 0,
  isPlaying: false,
  vid: '',
  version: 0,
};

/**
 * 全局播放状态 store，供 VideoPlayer / HeatmapBar / SubtitlePanel 共享。
 * 用 store 而不是普通对象，确保跨组件更新能被 Svelte 正确追踪。
 */
export const playerState = writable<PlayerState>(initialPlayerState);

let _seekCallback: ((sec: number) => void) | null = null;

export function setPlayerState(partial: Partial<PlayerState>) {
  playerState.update((state) => {
    let changed = false;
    const next = { ...state };

    if (partial.currentTime !== undefined && next.currentTime !== partial.currentTime) {
      next.currentTime = partial.currentTime;
      changed = true;
    }
    if (partial.duration !== undefined && next.duration !== partial.duration) {
      next.duration = partial.duration;
      changed = true;
    }
    if (partial.isPlaying !== undefined && next.isPlaying !== partial.isPlaying) {
      next.isPlaying = partial.isPlaying;
      changed = true;
    }
    if (partial.vid !== undefined && next.vid !== partial.vid) {
      next.vid = partial.vid;
      changed = true;
    }

    if (!changed) {
      return state;
    }

    next.version += 1;
    return next;
  });
}

export function registerSeekCallback(cb: (sec: number) => void) {
  _seekCallback = cb;
}

export function unregisterSeekCallback() {
  _seekCallback = null;
}

export function seekTo(sec: number) {
  if (_seekCallback) {
    _seekCallback(sec);
  }
}
