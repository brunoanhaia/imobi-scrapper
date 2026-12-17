import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { Filters } from '../components/Filters';
import { useLayoutContext } from '../components/Layout';
import type { DomDiv } from '../dom';
import { useToast } from '../state';
import type { ListMode } from '../types';
import {
  defaultSortForMode,
  isSortKey,
  titleForMode,
} from './listHelpers';
import { useBulkActions, useListings, useListActions } from './listHooks';
import { BulkArea, ListCards, ListHeader } from './ListParts';

export function ListPage({ mode }: Readonly<{ mode: ListMode }>) {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { setHealthBanner } = useLayoutContext();
  const { showToast } = useToast();
  const path = location.pathname;
  const title = titleForMode(mode);
  const requestedSort = searchParams.get('sort');
  const sort = isSortKey(requestedSort) ? requestedSort : defaultSortForMode(mode);
  const [reloadTick, setReloadTick] = useState(0);
  const sentinelRef = useRef<DomDiv | null>(null);
  const reloadList = useCallback(() => {
    setReloadTick((tick) => tick + 1);
  }, []);
  const listings = useListings(mode, searchParams, sort, reloadTick, setHealthBanner);
  const bulk = useBulkActions(listings.data, setReloadTick, showToast);
  const actions = useListActions(mode, listings.setData, reloadList);

  useEffect(() => {
    return () => {
      setHealthBanner('');
    };
  }, [setHealthBanner]);

  useEffect(() => {
    const onFlushed = () => {
      setReloadTick((tick) => tick + 1);
    };
    window.addEventListener('imovel:queue-flushed', onFlushed);
    return () => {
      window.removeEventListener('imovel:queue-flushed', onFlushed);
    };
  }, []);

  const { data: listData, loading: listLoading, moreFailed: listMoreFailed } = listings;
  const listLoadMore = listings.loadMore;
  useEffect(() => {
    const node = sentinelRef.current;
    if (!node || !listData?.has_next || listLoading || listMoreFailed) {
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
  }, [listData?.has_next, listData?.next_cursor, listLoading, listMoreFailed, listLoadMore]);

  const applyFilters = (params: URLSearchParams) => {
    const query = params.toString();
    bulk.clearNotice();
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    navigate(query ? `${path}?${query}` : path);
  };

  const clearFilters = () => {
    bulk.clearNotice();
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    if (mode === 'novos') navigate(`${path}?limpar=1`);
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    else navigate(path);
  };

  const retryMore = () => {
    void listings.loadMore();
  };

  return (
    <>
      <ListHeader
        title={title}
        data={listings.data}
        path={path}
        searchParams={searchParams}
        sort={sort}
      />
      {listings.data && (
        <Filters
          filters={listings.data.filters}
          options={listings.data.options}
          savedFilters={listings.data.saved_filters}
          query={listings.data.query}
          sort={sort}
          onApply={applyFilters}
          onClear={clearFilters}
          onSavedChange={() => {
            setReloadTick((tick) => tick + 1);
          }}
        />
      )}
      <BulkArea mode={mode} data={listings.data} bulk={bulk} />
      {listings.error && (
        <p className="warn" role="alert">
          {listings.error}
        </p>
      )}
      <ListCards
        data={listings.data}
        loading={listings.loading}
        loadingMore={listings.loadingMore}
        moreFailed={listings.moreFailed}
        busyIds={actions.busyIds}
        sentinelRef={sentinelRef}
        onRetryMore={retryMore}
        onDecide={(card, decision) => {
          void actions.decide(card, decision);
        }}
      />
    </>
  );
}
