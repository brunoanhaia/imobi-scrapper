import { useCallback } from 'react';
import { useNavigate, type NavigateOptions, type To } from 'react-router-dom';

export function useSafeNavigate() {
  const navigate = useNavigate();
  return useCallback(
    (to: To | number, options?: NavigateOptions): void => {
      const result = typeof to === 'number' ? navigate(to) : navigate(to, options);
      if (result instanceof Promise) {
        result.catch(() => undefined);
      }
    },
    [navigate],
  );
}
