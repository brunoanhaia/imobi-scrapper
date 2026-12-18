import { useCallback } from 'react';
import { useNavigate, type NavigateOptions, type To } from 'react-router-dom';
import type { Callback } from './callbacks';

export function useSafeNavigate() {
  const navigate = useNavigate();
  return useCallback(
    (to: To | number, options?: NavigateOptions): void => {
      const navigateSafe = navigate as unknown as Callback<
        [To | number, NavigateOptions?],
        Promise<void> | undefined
      >;
      const result = navigateSafe(to, options);
      if (result) result.catch(() => undefined);
    },
    [navigate],
  );
}
