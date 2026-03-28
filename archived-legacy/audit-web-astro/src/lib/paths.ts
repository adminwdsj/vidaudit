export function reportHref(vid: string): string {
  return `/r/${vid}`;
}

export function compareHref(vids: string[] = []): string {
  const filtered = vids.filter(Boolean);
  if (filtered.length === 0) return '/compare';
  return `/compare?vids=${encodeURIComponent(filtered.join(','))}`;
}
