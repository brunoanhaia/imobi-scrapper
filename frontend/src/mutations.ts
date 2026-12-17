const chains = new Map<number, Promise<void>>();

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
