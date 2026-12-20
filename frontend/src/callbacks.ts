export function callbackAnchor<Args extends unknown[], Result = void>(...args: Args): Result {
  throw new Error(`callback anchor called with ${args.length} arguments`);
}

export type Callback<Args extends unknown[], Result = void> = typeof callbackAnchor<Args, Result>;
