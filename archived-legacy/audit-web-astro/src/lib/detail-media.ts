import type { SubtitleCue, TimelineMarker } from './report-types';

const RANGE_PATTERN = /\[(\d{2}:\d{2}(?::\d{2})?)(?:-(\d{2}:\d{2}(?::\d{2})?))?\]/g;

export function parseTimestampToSeconds(input: string): number {
  const parts = input.split(':').map((part) => Number(part));
  if (parts.some((part) => !Number.isFinite(part))) return 0;

  if (parts.length === 3) {
    return parts[0] * 3600 + parts[1] * 60 + parts[2];
  }

  if (parts.length === 2) {
    return parts[0] * 60 + parts[1];
  }

  return parts[0] || 0;
}

export function formatSecondsAsTimestamp(value: number): string {
  const safe = Math.max(0, Math.floor(value));
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const seconds = safe % 60;

  if (hours > 0) {
    return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
  }

  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

export function parseSubtitleCues(text: string): SubtitleCue[] {
  const lines = (text || '').split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const rawCues = lines
    .map((line) => {
      const matched = /^\[(\d{2}:\d{2}(?::\d{2})?)\]\s*(.+)$/.exec(line);
      if (!matched) return null;
      return {
        timecode: matched[1],
        startSec: parseTimestampToSeconds(matched[1]),
        text: matched[2].trim(),
      };
    })
    .filter((item): item is { timecode: string; startSec: number; text: string } => Boolean(item));

  return rawCues.map((cue, index) => {
    const nextStart = rawCues[index + 1]?.startSec;
    const endSec = typeof nextStart === 'number' && nextStart > cue.startSec ? nextStart : cue.startSec + 4;
    return {
      index,
      startSec: cue.startSec,
      endSec,
      timecode: cue.timecode,
      text: cue.text,
    };
  });
}

function normalizeLabel(line: string): string {
  return line
    .replace(RANGE_PATTERN, '')
    .replace(/[*_`>#-]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function deriveMarkerKind(line: string): TimelineMarker['kind'] {
  if (/冷场|低热区|拖进度条|流失|断链/.test(line)) return 'warning';
  if (/高峰|峰值|热点|回看|最高峰|亮点|爽点|承诺兑现|回报|反转/.test(line)) return 'highlight';
  return 'neutral';
}

function deriveIntensity(line: string, kind: TimelineMarker['kind']): number {
  const numericMatch = /(?:heatmap\s*value|峰值|value)\s*[=:]?\s*(0?\.\d+|1(?:\.0+)?)/i.exec(line);
  if (numericMatch) {
    const parsed = Number(numericMatch[1]);
    if (Number.isFinite(parsed)) return Math.max(0.08, Math.min(1, parsed));
  }

  if (kind === 'warning') return 0.24;
  if (kind === 'highlight') return 0.84;
  return 0.56;
}

export function extractTimelineMarkers(markdown: string, duration = 0): TimelineMarker[] {
  const lines = (markdown || '').split(/\r?\n/);
  const markers: TimelineMarker[] = [];
  const dedupe = new Set<string>();

  lines.forEach((line, lineIndex) => {
    const matches = Array.from(line.matchAll(RANGE_PATTERN));
    if (matches.length === 0) return;

    matches.forEach((match, matchIndex) => {
      const startSec = parseTimestampToSeconds(match[1]);
      const endSec = match[2] ? parseTimestampToSeconds(match[2]) : Math.min(startSec + 8, duration || startSec + 8);
      const kind = deriveMarkerKind(line);
      const intensity = deriveIntensity(line, kind);
      const source = /重播热点校准补充|来源：重播热点校准/.test(line) ? 'supplement' : 'report';
      const label = normalizeLabel(line).slice(0, 72) || `片段 ${markers.length + 1}`;
      const id = `${startSec}-${endSec}-${matchIndex}`;
      if (dedupe.has(id)) return;
      dedupe.add(id);

      markers.push({
        id: `${lineIndex}-${id}`,
        startSec,
        endSec: Math.max(endSec, startSec + 1),
        label,
        detail: line.trim(),
        intensity,
        kind,
        source,
      });
    });
  });

  return markers
    .sort((left, right) => left.startSec - right.startSec)
    .slice(0, 14);
}
