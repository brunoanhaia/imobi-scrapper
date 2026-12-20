const chains = new Map<number, Promise<void>>();

export const LISTING_MUTATED_EVENT = 'imovel:listing-mutated';

interface ListingMutationDetail {
  listingId: number;
  origin: string | null;
}

export function notifyListingMutated(listingId: number, origin?: string): void {
  window.dispatchEvent(
    new CustomEvent<ListingMutationDetail>(LISTING_MUTATED_EVENT, {
      detail: { listingId, origin: origin ?? null },
    }),
  );
}

function mutationDetail(event: Event): Partial<ListingMutationDetail> | null {
  if (!(event instanceof CustomEvent)) return null;
  const detail: unknown = event.detail;
  if (typeof detail === 'number') return { listingId: detail };
  if (!detail || typeof detail !== 'object') return null;
  return detail;
}

export function mutatedListingId(event: Event): number | null {
  const detail = mutationDetail(event);
  return detail && typeof detail.listingId === 'number' ? detail.listingId : null;
}

export function mutatedOrigin(event: Event): string | null {
  const detail = mutationDetail(event);
  return detail && typeof detail.origin === 'string' ? detail.origin : null;
}

export function runListingMutation<T>(listingId: number, task: () => Promise<T>): Promise<T> {
  const previous = chains.get(listingId) ?? Promise.resolve();
  const next = previous.then(task, task);
  const settled = next.then(
    () => undefined,
    () => undefined,
  );
  chains.set(listingId, settled);
  void settled.then(() => {
    if (chains.get(listingId) === settled) chains.delete(listingId);
  });
  return next;
}
