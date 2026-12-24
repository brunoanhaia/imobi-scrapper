export interface SessionSnapshot {
  database_epoch: string;
  csrf: string;
}

export interface SessionEpochDeps {
  currentEpoch: () => string;
  markLegacyBaseline: (_epoch: string) => boolean;
  reload: () => void;
  publish: (_info: SessionSnapshot) => void;
}

export type SessionEpochOutcome = 'applied' | 'reloading' | 'blocked';

export function applySessionEpoch(
  info: SessionSnapshot,
  deps: SessionEpochDeps,
): SessionEpochOutcome {
  const current = deps.currentEpoch();
  if (current && info.database_epoch && current !== info.database_epoch) {
    if (!deps.markLegacyBaseline(current)) return 'blocked';
    deps.reload();
    return 'reloading';
  }
  deps.publish(info);
  return 'applied';
}
