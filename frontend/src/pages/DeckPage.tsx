import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { keyframes } from '@emotion/react';
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  IconButton,
  Stack,
  Typography,
} from '@mui/material';
import FormatListBulletedRoundedIcon from '@mui/icons-material/FormatListBulletedRounded';
import StyleRoundedIcon from '@mui/icons-material/StyleRounded';
import { Link as RouterLink, useSearchParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { Filters } from '../components/Filters';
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

const flashFade = keyframes`
  0%, 82% { opacity: 1; }
  100% { opacity: 0; visibility: hidden; pointer-events: none; }
`;

function savedLabel(tone: TriageDecision): string {
  if (tone === 'yes') return 'Interessa';
  if (tone === 'maybe') return 'Talvez';
  return 'Não';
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

function DeckHeader({ query, total }: Readonly<{ query: string; total: number }>) {
  const suffix = query ? `?${query}` : '';
  return (
    <Stack
      direction="row"
      spacing={1}
      sx={{
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        mb: 1,
        width: '100%',
        maxWidth: { sm: 420 },
        mx: { sm: 'auto' },
      }}
    >
      <Box>
        <Typography variant="h1" component="h1">
          Descobrir
        </Typography>
        <Typography variant="body2" color="text.secondary">
          <Box component="span" id="deck-progress">
            {total}
          </Box>{' '}
          restantes
        </Typography>
      </Box>
      <Stack direction="row" spacing={1}>
        <IconButton
          component={RouterLink}
          to={`/novos${suffix}`}
          title="Ver em lista"
          aria-label="Ver em lista"
          sx={{ border: 1, borderColor: 'divider' }}
        >
          <FormatListBulletedRoundedIcon />
        </IconButton>
        <IconButton
          component={RouterLink}
          to={`/deck${suffix}`}
          title="Modo deck"
          aria-label="Modo deck"
          sx={{ border: 1, borderColor: 'primary.main' }}
        >
          <StyleRoundedIcon />
        </IconButton>
      </Stack>
    </Stack>
  );
}

function DeckFlash({ flash, onUndo }: Readonly<{ flash: FlashState; onUndo: () => void }>) {
  const severity =
    flash.tone === 'error'
      ? 'error'
      : flash.tone === 'yes'
        ? 'success'
        : flash.tone === 'maybe'
          ? 'warning'
          : 'info';
  return (
    <Alert
      severity={severity}
      className={`flash flash-${flash.tone}`}
      aria-live="polite"
      role={flash.tone === 'error' ? 'alert' : undefined}
      action={
        flash.tone !== 'error' && flash.decidedId ? (
          <Button color="inherit" size="small" className="flash-undo" onClick={onUndo}>
            Desfazer
          </Button>
        ) : undefined
      }
      sx={{
        position: 'absolute',
        top: 10,
        left: 10,
        right: 10,
        zIndex: 30,
        boxShadow: '0 8px 20px rgba(15, 23, 42, 0.18)',
        animation: flash.tone === 'error' ? 'none' : `${flashFade} 6s forwards`,
      }}
    >
      {flash.tone === 'error' ? (
        <span>Não deu para salvar. Tente de novo.</span>
      ) : (
        <span>✓ {savedLabel(flash.tone)} salvo</span>
      )}
    </Alert>
  );
}

interface DeckStageProps {
  deckRef: RefObject<DomDiv | null>;
  data: DeckResponse | null;
  loading: boolean;
  flash: FlashState | null;
  busy: boolean;
  activeCardRef: RefObject<DomForm | null>;
  suppressClickRef: RefObject<number>;
  onUndo: () => void;
  onDecide: Callback<[Card, TriageDecision, DomForm | null]>;
}

function DeckStage({
  deckRef,
  data,
  loading,
  flash,
  busy,
  activeCardRef,
  suppressClickRef,
  onUndo,
  onDecide,
}: Readonly<DeckStageProps>) {
  return (
    <Box
      id="deck"
      className="deck"
      ref={deckRef}
      data-total={data?.total ?? 0}
      sx={{
        position: 'relative',
        flex: 1,
        minHeight: 0,
        width: '100%',
        maxWidth: { sm: 420 },
        mx: { sm: 'auto' },
        perspective: '1200px',
      }}
    >
      {flash && <DeckFlash flash={flash} onUndo={onUndo} />}
      {data?.cards.map((card, index) => {
        const active = index === 0;
        const failed = flash?.tone === 'error' && active;
        return (
          <DeckCard
            key={card.id}
            card={card}
            index={index}
            total={data.total}
            active={active}
            failed={failed}
            busy={busy}
            activeCardRef={activeCardRef}
            suppressClickRef={suppressClickRef}
            onDecide={onDecide}
          />
        );
      })}
      {loading && !data && (
        <Stack sx={{ alignItems: 'center', justifyContent: 'center', position: 'absolute', inset: 0 }}>
          <CircularProgress />
        </Stack>
      )}
      {!loading && data?.cards.length === 0 && (
        <Typography color="text.secondary" sx={{ p: 4, textAlign: 'center' }}>
          Nenhum imóvel novo com esses filtros.
        </Typography>
      )}
    </Box>
  );
}

export function DeckPage() {
  const [searchParams] = useSearchParams();
  const navigate = useSafeNavigate();
  const { setHealthBanner } = useLayoutContext();
  const { showToast } = useToast();
  const { enqueue } = useOfflineQueue();
  const [busy, setBusy] = useState(false);
  const [flash, setFlash] = useState<FlashState | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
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

  useEffect(() => {
    if (!flash) return;
    const timer = window.setTimeout(() => {
      setFlash(null);
    }, 6000);
    return () => {
      window.clearTimeout(timer);
    };
  }, [flash]);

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
        setFlash({ tone: decision, decidedId: card.id });
        notifyListingMutated(card.id);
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

  const undo = useCallback(async () => {
    const decided = flash?.decidedId;
    if (!decided) return;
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
  }, [flash?.decidedId, showToast]);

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
  }, [dataRef, decide]);

  const applyFilters = (params: URLSearchParams) => {
    const query = params.toString();
    navigate(query ? `/deck?${query}` : '/deck');
  };

  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        height: { xs: 'calc(100dvh - 148px)', sm: 'calc(100dvh - 156px)' },
        minHeight: 360,
      }}
    >
      <DeckHeader query={data?.query ?? ''} total={data?.total ?? 0} />
      {data && (
        <Filters
          key={data.query || 'empty'}
          filters={data.filters}
          options={data.options}
          savedFilters={[]}
          query={data.query}
          sort=""
          onApply={applyFilters}
          onClear={() => {
            navigate('/deck');
          }}
          onSavedChange={() => {
            setReloadTick((tick) => tick + 1);
          }}
        />
      )}
      {error && (
        <Alert
          severity="warning"
          sx={{ mb: 1 }}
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
        flash={flash}
        busy={busy}
        activeCardRef={activeCardRef}
        suppressClickRef={suppressClickRef}
        onUndo={() => {
          void undo();
        }}
        onDecide={(chosen, decision, el) => {
          void decide(chosen, decision, el);
        }}
      />
    </Box>
  );
}
