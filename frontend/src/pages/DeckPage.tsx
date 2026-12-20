import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { Filters } from '../components/Filters';
import { Icon } from '../components/Icon';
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
    <div className="page-head deck-head">
      <div>
        <h1>Descobrir</h1>
        <p className="deck-progress">
          <span id="deck-progress">{total}</span> restantes
        </p>
      </div>
      <div className="deck-head-actions">
        <Link className="icon-btn" to={`/novos${suffix}`} title="Ver em lista" aria-label="Ver em lista">
          <Icon name="list" />
        </Link>
        <Link className="icon-btn active" to={`/deck${suffix}`} title="Modo deck" aria-label="Modo deck">
          <Icon name="deck" />
        </Link>
      </div>
    </div>
  );
}

function DeckFlash({ flash, onUndo }: Readonly<{ flash: FlashState; onUndo: () => void }>) {
  return (
    <div
      className={`flash flash-${flash.tone}`}
      aria-live="polite"
      role={flash.tone === 'error' ? 'alert' : undefined}
    >
      {flash.tone === 'error' ? (
        <span>Não deu para salvar. Tente de novo.</span>
      ) : (
        <>
          <span>✓ {savedLabel(flash.tone)} salvo</span>
          {flash.decidedId && (
            <button type="button" className="flash-undo" onClick={onUndo}>
              Desfazer
            </button>
          )}
        </>
      )}
    </div>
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
    <div id="deck" className="deck" ref={deckRef} data-total={data?.total ?? 0}>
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
      {loading && !data && <p className="deck-empty">Carregando…</p>}
      {!loading && data?.cards.length === 0 && (
        <p className="deck-empty">Nenhum imóvel novo com esses filtros.</p>
      )}
    </div>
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
    <>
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
        <p className="warn" role="alert">
          {error}{' '}
          <button
            type="button"
            className="link-button"
            onClick={() => {
              setReloadTick((tick) => tick + 1);
            }}
          >
            Tentar novamente
          </button>
        </p>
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
    </>
  );
}
