import type { Card, ListMode, ListResponse, SortKey } from '../types';

export function titleForMode(mode: ListMode): string {
  if (mode === 'novos') return 'Novos';
  if (mode === 'yes') return 'Interessados';
  if (mode === 'maybe') return 'Talvez';
  return 'Descartados';
}

export function defaultSortForMode(mode: ListMode): SortKey {
  if (mode === 'yes' || mode === 'maybe') return 'price';
  return 'recent';
}

export function isSortKey(value: string | null): value is SortKey {
  return value === 'recent' || value === 'price' || value === 'ppm2';
}

function sortLabel(key: SortKey): string {
  if (key === 'recent') return 'novos';
  if (key === 'price') return 'preço';
  return 'R$/m²';
}

export interface BulkNotice {
  kind: 'applied' | 'undone';
  text: string;
  batchId?: string;
}

export function belongsToMode(card: Card, mode: ListMode): boolean {
  if (mode === 'novos') return !card.seen && card.is_active;
  if (mode === 'yes' || mode === 'maybe') return card.interested === mode;
  return card.interested === 'no' && card.is_active;
}

export function applyDecisionUpdate(
  prev: ListResponse | null,
  cardId: number,
  updated: Card,
  mode: ListMode,
): ListResponse | null {
  if (!prev?.cards.some((item) => item.id === cardId)) return prev;
  if (belongsToMode(updated, mode)) {
    return {
      ...prev,
      cards: prev.cards.map((item) => (item.id === cardId ? updated : item)),
    };
  }
  return {
    ...prev,
    cards: prev.cards.filter((item) => item.id !== cardId),
    total: Math.max(0, prev.total - 1),
  };
}

export function currentFilterParams(
  searchParams: URLSearchParams,
  data: ListResponse | null,
): URLSearchParams {
  const params = new URLSearchParams(searchParams);
  if (data?.applied_default && params.toString() === '') {
    return new URLSearchParams(data.query);
  }
  return params;
}

export function sortHref(
  path: string,
  searchParams: URLSearchParams,
  data: ListResponse | null,
  key: SortKey,
): string {
  const params = currentFilterParams(searchParams, data);
  for (const name of ['page', 'cursor', 'before', 'limpar']) params.delete(name);
  params.set('sort', key);
  return `${path}?${params.toString()}`;
}

export function buildSortLinks(
  path: string,
  searchParams: URLSearchParams,
  data: ListResponse | null,
) {
  return (['recent', 'price', 'ppm2'] as const).map((key) => ({
    key,
    label: sortLabel(key),
    href: sortHref(path, searchParams, data, key),
  }));
}
