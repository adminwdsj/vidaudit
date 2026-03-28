/**
 * 全局播放状态 store，供 VideoPlayer / HeatmapBar / SubtitlePanel 共享。
 * 使用方式：在 Svelte 5 组件中直接 import { playerState } 即可读写。
 */

export const playerState = {
  currentTime: 0,
  duration: 0,
  isPlaying: false,
  vid: '',
};

let _seekCallback: ((sec: number) => void) | null = null;

export function setPlayerState(partial: Partial<typeof playerState>) {
  if (partial.currentTime !== undefined) playerState.currentTime = partial.currentTime;
  if (partial.duration !== undefined) playerState.duration = partial.duration;
  if (partial.isPlaying !== undefined) playerState.isPlaying = partial.isPlaying;
  if (partial.vid !== undefined) playerState.vid = partial.vid;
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
