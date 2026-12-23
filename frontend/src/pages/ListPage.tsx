import { useEffect, useId, useRef, useState } from 'react';
import { Alert, Stack } from '@mui/material';
import { useLocation, useSearchParams } from 'react-router-dom';
import { FilterDrawer } from '../components/FilterDrawer';
import { activeFilterCount } from '../filters';
import { useLayoutContext } from '../components/Layout';
import type { DomDiv } from '../dom';
import { LISTING_MUTATED_EVENT, mutatedOrigin } from '../mutations';
import { useSafeNavigate } from '../navigation';
import { useToast } from '../state';
import type { ListMode } from '../types';
import {
  defaultSortForMode,
  isSortKey,
  titleForMode,
} from './listHelpers';
import { useBulkActions, useListings, useListActions } from './listHooks';
import { BulkArea } from './BulkArea';
import { ListCards } from './ListCards';
import { ListHeader } from './ListHeader';

export function ListPage({ mode }: Readonly<{ mode: ListMode }>) {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useSafeNavigate();
  const { setHealthBanner } = useLayoutContext();
  const { showToast } = useToast();
  const mutationOrigin = useId();
  const path = location.pathname;
  const title = titleForMode(mode);
  const requestedSort = searchParams.get('sort');
  const sort = isSortKey(requestedSort) ? requestedSort : defaultSortForMode(mode);
  const [reloadTick, setReloadTick] = useState(0);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const sentinelRef = useRef<DomDiv | null>(null);
  const listings = useListings(mode, searchParams, sort, reloadTick, setHealthBanner);
  const bulk = useBulkActions(listings.data, setReloadTick, showToast);
  const actions = useListActions(mode, listings.setData, mutationOrigin);

  useEffect(() => {
    return () => {
      setHealthBanner('');
    };
  }, [setHealthBanner]);

  useEffect(() => {
    const bump = () => {
      setReloadTick((tick) => tick + 1);
    };
    const onMutated = (event: Event) => {
      if (mutatedOrigin(event) === mutationOrigin) return;
      bump();
    };
    window.addEventListener('imovel:queue-flushed', bump);
    window.addEventListener(LISTING_MUTATED_EVENT, onMutated);
    return () => {
      window.removeEventListener('imovel:queue-flushed', bump);
      window.removeEventListener(LISTING_MUTATED_EVENT, onMutated);
    };
  }, [mutationOrigin]);

  const {
    data: listData,
    loading: listLoading,
    moreFailed: listMoreFailed,
    canPaginate: listCanPaginate,
  } = listings;
  const listLoadMore = listings.loadMore;
  useEffect(() => {
    const node = sentinelRef.current;
    if (!node || !listData?.has_next || listLoading || listMoreFailed || !listCanPaginate) {
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          void listLoadMore();
        }
      },
      { rootMargin: '400px' },
    );
    observer.observe(node);
    return () => {
      observer.disconnect();
    };
  }, [
    listData?.has_next,
    listData?.next_cursor,
    listLoading,
    listMoreFailed,
    listCanPaginate,
    listLoadMore,
  ]);

  const applyFilters = (params: URLSearchParams) => {
    const query = params.toString();
    bulk.clearNotice();
    navigate(query ? `${path}?${query}` : path);
  };

  const clearFilters = () => {
    bulk.clearNotice();
    if (mode === 'novos') navigate(`${path}?limpar=1`);
    else navigate(path);
  };

  const retryMore = () => {
    void listings.loadMore();
  };

  return (
    <>
      <Stack spacing={2}>
        <ListHeader
          title={title}
          data={listings.data}
          path={path}
          searchParams={searchParams}
          sort={sort}
          filterCount={listings.data ? activeFilterCount(listings.data.filters) : 0}
          onOpenFilters={listings.data ? () => { setFiltersOpen(true); } : undefined}
          onClearFilters={clearFilters}
        />
        <BulkArea mode={mode} data={listings.data} bulk={bulk} />
        {listings.error && <Alert severity="warning">{listings.error}</Alert>}
        <ListCards
          data={listings.data}
          loading={listings.loading}
          loadingMore={listings.loadingMore}
          moreFailed={listings.moreFailed}
          canPaginate={listings.canPaginate}
          busyIds={actions.busyIds}
          sentinelRef={sentinelRef}
          onRetryMore={retryMore}
          onClearFilters={clearFilters}
          onDecide={(card, decision) => {
            void actions.decide(card, decision);
          }}
        />
      </Stack>
      {listings.data && (
        <FilterDrawer
          open={filtersOpen}
          onClose={() => {
            setFiltersOpen(false);
          }}
          filters={listings.data.filters}
          options={listings.data.options}
          savedFilters={listings.data.saved_filters}
          query={listings.data.query}
          sort={sort}
          onApply={(params) => {
            applyFilters(params);
            setFiltersOpen(false);
          }}
          onClear={() => {
            clearFilters();
            setFiltersOpen(false);
          }}
          onSavedChange={() => {
            setReloadTick((tick) => tick + 1);
          }}
          showSavedSearches
        />
      )}
    </>
  );
}
