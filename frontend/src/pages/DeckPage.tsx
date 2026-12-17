import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type RefObject,
} from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { Filters } from '../components/Filters';
import { Icon } from '../components/Icon';
import { handleImageFallback } from '../components/Card';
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
import { brl, intOrDash, safeHttpUrl, typeLabel } from '../format';
import { useToast } from '../state';
import type { Card, DeckResponse } from '../types';

const DECISIONS: readonly TriageDecision[] = ['no', 'maybe', 'yes'];

function savedLabel(tone: TriageDecision): string {
  if (tone === 'yes') return 'Interessa';
  if (tone === 'maybe') return 'Talvez';
  return 'Não';
}

interface FlashState {
  tone: TriageDecision | 'error';
  decidedId?: number;
}

function useDeckRequest(
  searchString: string,
  reloadTick: number,
  // eslint-disable-next-line no-unused-vars
  setHealthBanner: (value: string) => void,
  // eslint-disable-next-line no-unused-vars
  showToast: (message: string) => void,
) {
  const [data, setData] = useState<DeckResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const dataRef = useRef<DeckResponse | null>(null);
  const generation = useRef(0);
  dataRef.current = data;

  useEffect(() => {
    const request = ++generation.current;
    setLoading(true);
    const query = searchString ? `?${searchString}` : '';
    api<DeckResponse>(`/api/deck${query}`)
      .then((response) => {
        if (request !== generation.current) return;
        dataRef.current = response;
        setData(response);
        setHealthBanner(response.health_banner);
      })
      .catch((err: unknown) => {
        if (request !== generation.current) return;
        showToast(err instanceof ApiError ? err.message : 'Não foi possível carregar o deck.');
      })
      .finally(() => {
        if (request === generation.current) setLoading(false);
      });
    return () => {
      // eslint-disable-next-line react-hooks/exhaustive-deps -- cleanup invalidates in-flight requests
      generation.current++;
    };
  }, [searchString, reloadTick, setHealthBanner, showToast]);

  return { data, setData, dataRef, generation, loading };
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

function DeckCardBody({ card }: Readonly<{ card: Card }>) {
  return (
    <div className="deck-body">
      <div className="row">
        <strong className="price">R$ {brl(card.price)}</strong>
        {card.price_per_sqm !== null && (
          <span className="ppm2">R$ {brl(card.price_per_sqm)}/m²</span>
        )}
      </div>
      <p className="meta strong">
        {card.neighborhood} · {typeLabel(card.property_type)}
      </p>
      <p className="meta">
        {intOrDash(card.bedrooms)} q · {intOrDash(card.bathrooms)} ban · {intOrDash(card.parking)}{' '}
        vaga · {intOrDash(card.area_usable)} m²
        {card.area_land ? ` · terreno ${intOrDash(card.area_land)} m²` : ''}
      </p>
    </div>
  );
}

interface DeckCardActionsProps {
  busy: boolean;
  // eslint-disable-next-line no-unused-vars
  onDecide: (decision: TriageDecision) => void;
}

function decisionText(decision: TriageDecision): { label: string; title: string } {
  if (decision === 'no') return { label: 'Não', title: 'Não (←)' };
  if (decision === 'maybe') return { label: 'Talvez', title: 'Talvez (Shift+↑)' };
  return { label: 'Interessa', title: 'Interessa (→)' };
}

function DeckCardActions({ busy, onDecide }: Readonly<DeckCardActionsProps>) {
  return (
    <div className="deck-actions">
      {DECISIONS.map((decision) => {
        const text = decisionText(decision);
        return (
          <button
            key={decision}
            type="button"
            className={`btn ${decision}`}
            data-decision={decision}
            disabled={busy}
            aria-label={text.label}
            title={text.title}
            onClick={() => {
              onDecide(decision);
            }}
          >
            <Icon name={decision} />
          </button>
        );
      })}
    </div>
  );
}

interface DeckCardProps {
  card: Card;
  index: number;
  total: number;
  active: boolean;
  failed: boolean;
  busy: boolean;
  activeCardRef: RefObject<DomForm | null>;
  suppressClickRef: RefObject<number>;
  // eslint-disable-next-line no-unused-vars
  onDecide: (card: Card, decision: TriageDecision, el: DomForm | null) => void;
}

function DeckCard({
  card,
  index,
  total,
  active,
  failed,
  busy,
  activeCardRef,
  suppressClickRef,
  onDecide,
}: Readonly<DeckCardProps>) {
  const navigate = useNavigate();
  const remaining = total - index;

  const openCard = () => {
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    navigate(`/imovel/${card.id}`);
  };

  const handleClick = (event: MouseEvent<DomForm>) => {
    if (Date.now() < suppressClickRef.current || !active) return;
    const target = eventElement(event.target);
    if (target?.closest('a, button, .deck-actions')) return;
    openCard();
  };

  const handleKeyDown = (event: ReactKeyboardEvent<DomForm>) => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    event.preventDefault();
    event.stopPropagation();
    openCard();
  };

  return (
    <form
      ref={active ? activeCardRef : undefined}
      className={`deck-card${active ? ' is-active' : ''}${failed ? ' card-failed' : ''}`}
      data-id={card.id}
      data-href={`/imovel/${card.id}`}
      data-remaining={remaining}
      role="link"
      tabIndex={0}
      onSubmit={(event) => {
        event.preventDefault();
      }}
      onClick={handleClick}
      onKeyDown={handleKeyDown}
    >
      <Link className="media" to={`/imovel/${card.id}`}>
        <img
          className="deck-photo"
          draggable={false}
          src={card.photo_large_url || '/static/placeholder.svg'}
          alt=""
          fetchPriority={active ? 'high' : 'low'}
          onDragStart={(event) => {
            event.preventDefault();
          }}
          onError={handleImageFallback}
        />
        <span className="badge source">{card.source_id}</span>
        {card.sources_count > 1 && (
          <span className="badge multi">{card.sources_count} sites</span>
        )}
      </Link>
      <DeckCardBody card={card} />
      <DeckCardActions
        busy={busy}
        onDecide={(decision) => {
          onDecide(card, decision, active ? activeCardRef.current : null);
        }}
      />
    </form>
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
  // eslint-disable-next-line no-unused-vars
  onDecide: (card: Card, decision: TriageDecision, el: DomForm | null) => void;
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
  const navigate = useNavigate();
  const { setHealthBanner } = useLayoutContext();
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [flash, setFlash] = useState<FlashState | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const deckRef = useRef<DomDiv | null>(null);
  const activeCardRef = useRef<DomForm | null>(null);
  const dragRef = useRef<DragState | null>(null);
  const suppressClickRef = useRef(0);
  const busyRef = useRef(false);
  const searchString = searchParams.toString();
  const { data, setData, dataRef, generation, loading } = useDeckRequest(
    searchString,
    reloadTick,
    setHealthBanner,
    showToast,
  );

  useEffect(() => {
    return () => {
      setHealthBanner('');
    };
  }, [setHealthBanner]);

  useEffect(() => {
    if (!flash) return;
    const timer = window.setTimeout(() => {
      setFlash(null);
    }, 6000);
    return () => {
      window.clearTimeout(timer);
    };
  }, [flash]);

  const decide = useCallback(
    async (card: Card, decision: TriageDecision, el: DomForm | null) => {
      if (busyRef.current || dataRef.current?.cards.at(0)?.id !== card.id) return;
      busyRef.current = true;
      setBusy(true);
      if (el) el.classList.add('flying', flyClass(decision));
      try {
        await api(`/api/listings/${card.id}/triage`, {
          method: 'POST',
          json: { decision },
        });
        generation.current++;
        const current = dataRef.current;
        if (current.cards.at(0)?.id === card.id) {
          const next = {
            ...current,
            cards: current.cards.slice(1),
            total: Math.max(0, current.total - 1),
          };
          dataRef.current = next;
          setData(next);
        }
        setFlash({ tone: decision, decidedId: card.id });
        setReloadTick((tick) => tick + 1);
      } catch {
        if (el) clearDragState(el);
        setFlash({ tone: 'error' });
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [dataRef, generation, setData],
  );

  const undo = useCallback(async () => {
    const decided = flash?.decidedId;
    if (!decided) return;
    try {
      await api(`/api/listings/${decided}/undo`, { method: 'POST', json: {} });
      setFlash(null);
      setReloadTick((tick) => tick + 1);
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
      el.classList.add('dragging');
      el.setPointerCapture(event.pointerId);
    };

    const onPointerMove = (event: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag) return;
      if (drag.pointerId !== event.pointerId) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (Math.abs(dx) > 8 || Math.abs(dy) > 8) drag.moved = true;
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
    deck.addEventListener('pointerup', finishDrag);
    deck.addEventListener('pointercancel', onPointerCancel);
    const preventDrag = (event: Event) => {
      event.preventDefault();
    };
    deck.addEventListener('dragstart', preventDrag);
    return () => {
      deck.removeEventListener('pointerdown', onPointerDown);
      deck.removeEventListener('pointermove', onPointerMove);
      deck.removeEventListener('pointerup', finishDrag);
      deck.removeEventListener('pointercancel', onPointerCancel);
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
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    navigate(query ? `/deck?${query}` : '/deck');
  };

  return (
    <>
      <DeckHeader query={data?.query ?? ''} total={data?.total ?? 0} />
      {data && (
        <Filters
          filters={data.filters}
          options={data.options}
          savedFilters={[]}
          query={data.query}
          sort=""
          onApply={applyFilters}
          onClear={() => {
            // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
            navigate('/deck');
          }}
          onSavedChange={() => {
            setReloadTick((tick) => tick + 1);
          }}
        />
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
