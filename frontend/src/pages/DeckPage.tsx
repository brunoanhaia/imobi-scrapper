import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import {
  Alert,
  Badge,
  Box,
  Chip,
  CircularProgress,
  Paper,
  Stack,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import { AppButton as Button, AppIconButton as IconButton, AppToggleButton as ToggleButton } from '../components/controls';
import FormatListBulletedRoundedIcon from '@mui/icons-material/FormatListBulletedRounded';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import StyleRoundedIcon from '@mui/icons-material/StyleRounded';
import { Link as RouterLink, useSearchParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { activeFilterCount, FilterDrawer } from '../components/Filters';
import { DeckCard } from '../components/DeckCard';
import { useLayoutContext } from '../components/Layout';
import {
  applyDragFeedback,
  clearDragState,
  dragFeedback,
  eventElement,
  finalSwipeDecision,
  flyClass,
  isEditableTarget,
  isInteractiveTarget,
  keyboardDecision,
  type DragState,
  type TriageDecision,
} from '../deck';
import type { DomDiv, DomForm } from '../dom';
import { safeHttpUrl } from '../format';
import { useSafeNavigate } from '../navigation';
import {
  LISTING_MUTATED_EVENT,
  notifyListingMutated,
  runListingMutation,
} from '../mutations';
import { discardQueuedDecisions, useOfflineQueue, useToast } from '../state';
import type { Card, DeckResponse } from '../types';
import type { Callback } from '../callbacks';

function savedLabel(tone: TriageDecision): string {
  if (tone === 'yes') return 'Interessa';
  if (tone === 'maybe') return 'Talvez';
  return 'Não';
}

function filterCountLabel(filterCount: number): string {
  const noun = filterCount === 1 ? 'filtro ativo' : 'filtros ativos';
  return `${filterCount} ${noun}`;
}

interface FlashState {
  tone: TriageDecision | 'error';
  decidedId?: number;
}

function isConnectionFailure(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 0 || error.status >= 500);
}

function withoutTopCard(current: DeckResponse, cardId: number): DeckResponse | null {
  if (current.cards.at(0)?.id !== cardId) return null;
  return {
    ...current,
    cards: current.cards.slice(1),
    total: Math.max(0, current.total - 1),
  };
}

function useDeckRequest(
  searchString: string,
  reloadTick: number,
  setHealthBanner: Callback<[string]>,
) {
  const requestKey = `${searchString}#${reloadTick}`;
  const [data, setData] = useState<DeckResponse | null>(null);
  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [errorState, setErrorState] = useState<{ key: string; message: string } | null>(null);
  const dataRef = useRef<DeckResponse | null>(null);
  const generationRef = useRef(0);
  const loading = loadedKey !== requestKey;
  const error = errorState?.key === requestKey ? errorState.message : null;

  useEffect(() => {
    let cancelled = false;
    const request = ++generationRef.current;
    const query = searchString ? `?${searchString}` : '';
    api<DeckResponse>(`/api/deck${query}`)
      .then((response) => {
        if (cancelled || request !== generationRef.current) return;
        dataRef.current = response;
        setData(response);
        setLoadedKey(requestKey);
        setErrorState(null);
        setHealthBanner(response.health_banner);
      })
      .catch((err: unknown) => {
        if (cancelled || request !== generationRef.current) return;
        setLoadedKey(requestKey);
        setErrorState({
          key: requestKey,
          message: err instanceof ApiError ? err.message : 'Não foi possível carregar o deck.',
        });
      });
    return () => {
      cancelled = true;
    };
  }, [searchString, requestKey, setHealthBanner]);

  return { data, setData, dataRef, generationRef, loading, error };
}

function DeckHeader({
  query,
  total,
  filterCount,
  flash,
  headerRef,
  onOpenFilters,
  onClearFilters,
  onUndo,
}: Readonly<{
  query: string;
  total: number;
  filterCount: number;
  flash: FlashState | null;
  headerRef: RefObject<DomDiv | null>;
  onOpenFilters: () => void;
  onClearFilters: () => void;
  onUndo: () => void;
}>) {
  const suffix = query ? `?${query}` : '';
  return (
    <Stack
      ref={headerRef}
      direction="row"
      spacing={1}
      sx={{
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        width: '100%',
        maxWidth: { sm: 420 },
        mx: { sm: 'auto' },
      }}
    >
      <Box sx={{ minWidth: 0, flex: { xs: '1 1 0', sm: '0 0 auto' } }}>
        <Typography variant="h4" component="h1">
          Descobrir
        </Typography>
        <Typography variant="body2" component="div" aria-live="polite" sx={{ overflowWrap: 'anywhere' }}>
          {flash ? (
            <Box component="span" role={flash.tone === 'error' ? 'alert' : undefined}>
              {flash.tone === 'error' ? 'Não deu para salvar.' : `✓ ${savedLabel(flash.tone)} salvo`}
              {flash.tone !== 'error' && flash.decidedId && (
                <>
                  {' · '}
                  <Button
                    variant="text"
                    size="small"
                    onClick={onUndo}
                    sx={{
                      minWidth: 0,
                      minHeight: 0,
                      height: 'auto',
                      p: 0,
                      verticalAlign: 'baseline',
                      typography: 'body2',
                      fontWeight: 600,
                    }}
                  >
                    Desfazer
                  </Button>
                </>
              )}
            </Box>
          ) : (
            <>
              <Box component="span" id="deck-progress">
                {total}
              </Box>{' '}
              {total === 1 ? 'restante' : 'restantes'}
            </>
          )}
        </Typography>
      </Box>
      <Stack
        direction="row"
        spacing={1}
        sx={{
          alignItems: 'center',
          justifyContent: 'flex-end',
          flexWrap: 'wrap',
          flexShrink: 0,
        }}
      >
        <Tooltip title="Buscar e filtrar">
          <Badge
            badgeContent={filterCount}
            color="primary"
            invisible={filterCount === 0}
            sx={{ display: { xs: 'inline-flex', sm: 'none' } }}
          >
            <IconButton
              aria-label={
                filterCount > 0
                  ? `Buscar e filtrar (${filterCountLabel(filterCount)})`
                  : 'Buscar e filtrar'
              }
              onClick={onOpenFilters}
              sx={{ border: 1, borderColor: 'divider' }}
            >
              <SearchRoundedIcon />
            </IconButton>
          </Badge>
        </Tooltip>
        <Button
          variant="outlined"
          size="small"
          startIcon={<SearchRoundedIcon />}
          onClick={onOpenFilters}
          sx={{ display: { xs: 'none', sm: 'inline-flex' } }}
        >
          Buscar e filtrar
        </Button>
        {filterCount > 0 && (
          <Chip
            size="small"
            label={filterCountLabel(filterCount)}
            onClick={onOpenFilters}
            onDelete={onClearFilters}
            sx={{ display: { xs: 'none', sm: 'inline-flex' } }}
          />
        )}
        <ToggleButtonGroup exclusive value="deck">
          <Tooltip title="Lista">
            <ToggleButton
              component={RouterLink}
              to={`/novos${suffix}`}
              value="list"
              aria-label="Lista"
            >
              <FormatListBulletedRoundedIcon fontSize="small" />
            </ToggleButton>
          </Tooltip>
          <Tooltip title="Deck">
            <ToggleButton
              component={RouterLink}
              to={`/deck${suffix}`}
              value="deck"
              aria-label="Deck"
            >
              <StyleRoundedIcon fontSize="small" />
            </ToggleButton>
          </Tooltip>
        </ToggleButtonGroup>
      </Stack>
    </Stack>
  );
}

interface DeckStageProps {
  deckRef: RefObject<DomDiv | null>;
  data: DeckResponse | null;
  loading: boolean;
  busy: boolean;
  activeCardRef: RefObject<DomForm | null>;
  suppressClickRef: RefObject<number>;
  hasBanner: boolean;
  headerHeight: number;
  onClearFilters: () => void;
  onDecide: Callback<[Card, TriageDecision, DomForm | null]>;
}

function stageHeight(hasBanner: boolean, headerHeight: number): { xs: string; sm: string; md: string } {
  const headerPx = Math.max(0, Math.ceil(headerHeight));
  const bannerOffset = hasBanner ? ' - 56px' : '';
  const safeArea = 'env(safe-area-inset-bottom)';
  return {
    xs: `clamp(300px, calc(100dvh - 57px - 24px - ${headerPx}px - 16px - 57px${bannerOffset} - 4px - ${safeArea}), 620px)`,
    sm: `clamp(300px, calc(100dvh - 65px - 24px - ${headerPx}px - 16px - 57px${bannerOffset} - 4px - ${safeArea}), 620px)`,
    md: `clamp(300px, calc(100dvh - 65px - 24px - ${headerPx}px - 16px${bannerOffset} - 4px - ${safeArea}), 620px)`,
  };
}

function DeckStage({
  deckRef,
  data,
  loading,
  busy,
  activeCardRef,
  suppressClickRef,
  hasBanner,
  headerHeight,
  onClearFilters,
  onDecide,
}: Readonly<DeckStageProps>) {
  const listHref = data?.query ? `/novos?${data.query}` : '/novos';
  return (
    <Box
      id="deck"
      ref={deckRef}
      data-total={data?.total ?? 0}
      sx={{
        position: 'relative',
        height: stageHeight(hasBanner, headerHeight),
        width: '100%',
        maxWidth: { sm: 420 },
        mx: { sm: 'auto' },
        perspective: '1200px',
      }}
    >
      {data?.cards.map((card, index) => {
        const active = index === 0;
        return (
          <DeckCard
            key={card.id}
            card={card}
            index={index}
            total={data.total}
            active={active}
            busy={busy}
            activeCardRef={activeCardRef}
            suppressClickRef={suppressClickRef}
            onDecide={onDecide}
          />
        );
      })}
      {loading && !data && (
        <Stack sx={{ alignItems: 'center', justifyContent: 'center', position: 'absolute', inset: 0 }}>
          <CircularProgress aria-label="Carregando…" />
        </Stack>
      )}
      {!loading && data?.cards.length === 0 && (
        <Stack sx={{ alignItems: 'center', justifyContent: 'center', position: 'absolute', inset: 0, p: 2 }}>
          <Paper variant="outlined" sx={{ p: 3, textAlign: 'center', maxWidth: 360 }}>
            <Typography variant="h6" component="h2" sx={{ mb: 1 }}>
              Nenhum imóvel novo com esses filtros.
            </Typography>
            <Stack direction="row" spacing={1} sx={{ justifyContent: 'center', flexWrap: 'wrap' }}>
              <Button variant="contained" onClick={onClearFilters}>
                Limpar filtros
              </Button>
              <Button variant="outlined" component={RouterLink} to={listHref}>
                Ver em lista
              </Button>
            </Stack>
          </Paper>
        </Stack>
      )}
    </Box>
  );
}

export function DeckPage() {
  const [searchParams] = useSearchParams();
  const navigate = useSafeNavigate();
  const { setHealthBanner } = useLayoutContext();
  const { showToast } = useToast();
  const { online, enqueue } = useOfflineQueue();
  const [busy, setBusy] = useState(false);
  const [flash, setFlash] = useState<FlashState | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [reloadTick, setReloadTick] = useState(0);
  const [headerHeight, setHeaderHeight] = useState(52);
  const headerRef = useRef<DomDiv | null>(null);
  const deckRef = useRef<DomDiv | null>(null);
  const activeCardRef = useRef<DomForm | null>(null);
  const dragRef = useRef<DragState | null>(null);
  const suppressClickRef = useRef(0);
  const busyRef = useRef(false);
  const searchString = searchParams.toString();
  const { data, setData, dataRef, generationRef, loading, error } = useDeckRequest(
    searchString,
    reloadTick,
    setHealthBanner,
  );

  useEffect(() => {
    return () => {
      setHealthBanner('');
    };
  }, [setHealthBanner]);

  useEffect(() => {
    const bump = () => {
      setReloadTick((tick) => tick + 1);
    };
    window.addEventListener('imovel:queue-flushed', bump);
    window.addEventListener(LISTING_MUTATED_EVENT, bump);
    return () => {
      window.removeEventListener('imovel:queue-flushed', bump);
      window.removeEventListener(LISTING_MUTATED_EVENT, bump);
    };
  }, []);

  const removeTopCard = useCallback(
    (cardId: number) => {
      generationRef.current++;
      const current = dataRef.current;
      const next = current && withoutTopCard(current, cardId);
      if (!next) return;
      dataRef.current = next;
      setData(next);
    },
    [dataRef, generationRef, setData],
  );

  const undo = useCallback(
    async (decided: number) => {
      try {
        let startedAt = Date.now();
        await runListingMutation(decided, () => {
          startedAt = Date.now();
          return api(`/api/listings/${decided}/undo`, { method: 'POST', json: {} });
        });
        discardQueuedDecisions(decided, startedAt);
        notifyListingMutated(decided);
        setFlash((current) => (current?.decidedId === decided ? null : current));
      } catch (err) {
        showToast(err instanceof ApiError ? err.message : 'Não foi possível desfazer.');
      }
    },
    [showToast],
  );

  const decide = useCallback(
    async (card: Card, decision: TriageDecision, el: DomForm | null) => {
      if (busyRef.current || dataRef.current?.cards.at(0)?.id !== card.id) return;
      busyRef.current = true;
      setBusy(true);
      if (el) el.classList.add('flying', flyClass(decision));
      try {
        let startedAt = Date.now();
        await runListingMutation(card.id, () => {
          startedAt = Date.now();
          return api(`/api/listings/${card.id}/triage`, {
            method: 'POST',
            json: { decision },
          });
        });
        discardQueuedDecisions(card.id, startedAt);
        removeTopCard(card.id);
        notifyListingMutated(card.id);
        setFlash({ tone: decision, decidedId: card.id });
      } catch (err) {
        if (el) clearDragState(el);
        if (!isConnectionFailure(err)) {
          setFlash({ tone: 'error' });
        } else if (enqueue(card.id, decision)) {
          removeTopCard(card.id);
          setFlash(null);
          showToast('Sem conexão — decisão guardada, envio quando voltar', { tone: 'offline' });
        } else {
          showToast('Sem conexão — não foi possível guardar a decisão.', { tone: 'offline' });
        }
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [dataRef, enqueue, removeTopCard, showToast],
  );

  const bannerVisible = !online || Boolean(data?.health_banner);
  const filterCount = data ? activeFilterCount(data.filters) : 0;
  const query = data?.query ?? '';
  const total = data?.total ?? 0;

  useLayoutEffect(() => {
    const el = headerRef.current;
    if (!el) return;
    const measured = Math.ceil(el.getBoundingClientRect().height);
    setHeaderHeight((current) => (current === measured ? current : measured));
  }, [flash, filterCount, query, total]);

  useEffect(() => {
    const el = headerRef.current;
    if (!el) return;
    const update = () => {
      setHeaderHeight(Math.ceil(el.getBoundingClientRect().height));
    };
    update();
    window.addEventListener('resize', update);
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(update);
    observer?.observe(el);
    return () => {
      observer?.disconnect();
      window.removeEventListener('resize', update);
    };
  }, []);

  useEffect(() => {
    if (!flash) return;
    const timer = window.setTimeout(() => {
      setFlash(null);
    }, 6000);
    return () => {
      window.clearTimeout(timer);
    };
  }, [flash]);

  useEffect(() => {
    const deck = deckRef.current;
    if (!deck) return;

    const onPointerDown = (event: PointerEvent) => {
      const target = eventElement(event.target);
      const el = target?.closest<DomForm>('form.deck-card.is-active') ?? null;
      if (!el || target?.closest('.deck-actions')) return;
      if (event.pointerType === 'mouse' && event.button !== 0) return;
      const card = dataRef.current?.cards.find((item) => item.id === Number(el.dataset.id));
      if (!card) return;
      dragRef.current = {
        el,
        card,
        x: event.clientX,
        y: event.clientY,
        pointerId: event.pointerId,
        moved: false,
      };
    };

    const onPointerMove = (event: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag) return;
      if (drag.pointerId !== event.pointerId) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (!drag.moved && (Math.abs(dx) > 8 || Math.abs(dy) > 8)) {
        drag.moved = true;
        drag.el.classList.add('dragging');
        if (!drag.el.hasPointerCapture(event.pointerId)) {
          drag.el.setPointerCapture(event.pointerId);
        }
      }
      drag.el.style.transform = `translate3d(${dx}px, ${dy}px, 0) rotate(${dx / 20}deg)`;
      const feedback = dragFeedback(
        dx,
        dy,
        drag.el.offsetWidth || 1,
        drag.el.offsetHeight || 1,
      );
      applyDragFeedback(drag.el, feedback);
    };

    const finishDrag = (event: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag) return;
      if (drag.pointerId !== event.pointerId) return;
      dragRef.current = null;
      const { el, card, x, y, moved } = drag;
      const dx = event.clientX - x;
      const dy = event.clientY - y;
      if (moved) {
        suppressClickRef.current = Date.now() + 400;
        el.classList.remove('dragging');
      }
      const decision = finalSwipeDecision(
        dx,
        dy,
        el.offsetWidth || 1,
        el.offsetHeight || 1,
      );
      if (decision) {
        void decide(card, decision, el);
        return;
      }
      clearDragState(el);
      el.classList.add('snap-back');
      window.setTimeout(() => {
        el.classList.remove('snap-back');
      }, 220);
    };

    const onPointerCancel = (event: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag) return;
      if (drag.pointerId !== event.pointerId) return;
      dragRef.current = null;
      clearDragState(drag.el);
    };

    deck.addEventListener('pointerdown', onPointerDown);
    deck.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', finishDrag);
    window.addEventListener('pointercancel', onPointerCancel);
    const preventDrag = (event: Event) => {
      event.preventDefault();
    };
    deck.addEventListener('dragstart', preventDrag);
    return () => {
      deck.removeEventListener('pointerdown', onPointerDown);
      deck.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', finishDrag);
      window.removeEventListener('pointercancel', onPointerCancel);
      deck.removeEventListener('dragstart', preventDrag);
    };
  }, [dataRef, decide]);

  useEffect(() => {
    if (filtersOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const active = dataRef.current?.cards.at(0);
      if (!active) return;
      if (event.key === 'Enter') {
        if (isInteractiveTarget(event.target)) return;
        const external = safeHttpUrl(active.url);
        if (external !== '#') {
          event.preventDefault();
          window.open(external, '_blank', 'noopener');
        }
        return;
      }
      if (isEditableTarget(event.target)) return;
      const decision = keyboardDecision(event);
      if (!decision) return;
      event.preventDefault();
      void decide(active, decision, activeCardRef.current);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [dataRef, decide, filtersOpen]);

  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        gap: 2,
      }}
    >
      <DeckHeader
        query={query}
        total={total}
        filterCount={filterCount}
        flash={flash}
        headerRef={headerRef}
        onOpenFilters={() => {
          setFiltersOpen(true);
        }}
        onClearFilters={() => {
          navigate('/deck');
        }}
        onUndo={() => {
          const decided = flash?.decidedId;
          if (decided) void undo(decided);
        }}
      />
      {error && (
        <Alert
          severity="warning"
          action={
            <Button
              size="small"
              color="inherit"
              onClick={() => {
                setReloadTick((tick) => tick + 1);
              }}
            >
              Tentar novamente
            </Button>
          }
        >
          {error}
        </Alert>
      )}
      <DeckStage
        deckRef={deckRef}
        data={data}
        loading={loading}
        busy={busy}
        activeCardRef={activeCardRef}
        suppressClickRef={suppressClickRef}
        hasBanner={bannerVisible}
        headerHeight={headerHeight}
        onClearFilters={() => {
          navigate('/deck');
        }}
        onDecide={(chosen, decision, el) => {
          void decide(chosen, decision, el);
        }}
      />
      {data && (
        <FilterDrawer
          open={filtersOpen}
          onClose={() => {
            setFiltersOpen(false);
          }}
          filters={data.filters}
          options={data.options}
          query={data.query}
          sort=""
          onApply={(params) => {
            const query = params.toString();
            setFiltersOpen(false);
            navigate(query ? `/deck?${query}` : '/deck');
          }}
          onClear={() => {
            setFiltersOpen(false);
            navigate('/deck');
          }}
        />
      )}
    </Box>
  );
}
