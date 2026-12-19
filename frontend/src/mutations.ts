const chains = new Map<number, Promise<void>>();

export const LISTING_MUTATED_EVENT = 'imovel:listing-mutated';

export function notifyListingMutated(listingId: number): void {
  window.dispatchEvent(new CustomEvent<number>(LISTING_MUTATED_EVENT, { detail: listingId }));
}

export function mutatedListingId(event: Event): number | null {
  if (!(event instanceof CustomEvent)) return null;
  const detail: unknown = event.detail;
  return typeof detail === 'number' ? detail : null;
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
