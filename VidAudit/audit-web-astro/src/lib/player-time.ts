/**
 * 全局播放状态 store，供 VideoPlayer / HeatmapBar / SubtitlePanel 共享。
 * 使用方式：在 Svelte 5 组件中直接 import { playerState } 即可读写。
 */

export const playerState = {
  currentTime: 0,
  duration: 0,
  isPlaying: false,
  vid: '',
  version: 0,
};

let _seekCallback: ((sec: number) => void) | null = null;

export function setPlayerState(partial: Partial<typeof playerState>) {
  let changed = false;

  if (partial.currentTime !== undefined && playerState.currentTime !== partial.currentTime) {
    playerState.currentTime = partial.currentTime;
    changed = true;
  }
  if (partial.duration !== undefined && playerState.duration !== partial.duration) {
    playerState.duration = partial.duration;
    changed = true;
  }
  if (partial.isPlaying !== undefined && playerState.isPlaying !== partial.isPlaying) {
    playerState.isPlaying = partial.isPlaying;
    changed = true;
  }
  if (partial.vid !== undefined && playerState.vid !== partial.vid) {
    playerState.vid = partial.vid;
    changed = true;
  }

  if (changed) {
    playerState.version += 1;
  }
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
