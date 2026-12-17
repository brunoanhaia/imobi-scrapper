import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api, ApiError } from '../api';
import { Filters } from '../components/Filters';
import { Icon } from '../components/Icon';
import { useLayoutContext } from '../components/Layout';
import { brl, intOrDash, safeHttpUrl, typeLabel } from '../format';
import { useToast } from '../state';
import type { Card, DeckResponse, Decision } from '../types';

const DECISION_LABELS: Record<Exclude<Decision, 'seen'>, string> = {
  yes: 'Interessa',
  maybe: 'Talvez',
  no: 'Não',
};

interface FlashState {
  tone: 'yes' | 'maybe' | 'no' | 'error';
  decidedId?: number;
}

export function DeckPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { setHealthBanner } = useLayoutContext();
  const { showToast } = useToast();
  const [data, setData] = useState<DeckResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [flash, setFlash] = useState<FlashState | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const deckRef = useRef<HTMLDivElement | null>(null);
  const activeCardRef = useRef<HTMLFormElement | null>(null);
  const dragRef = useRef<{
    el: HTMLFormElement;
    card: Card;
    x: number;
    y: number;
    pointerId: number;
    moved: boolean;
  } | null>(null);
  const suppressClickRef = useRef(0);
  const busyRef = useRef(false);
  const dataRef = useRef<DeckResponse | null>(null);
  const generation = useRef(0);

  useEffect(() => {
    return () => setHealthBanner('');
  }, [setHealthBanner]);

  useEffect(() => {
    if (!flash) return;
    const timer = window.setTimeout(() => setFlash(null), 6000);
    return () => window.clearTimeout(timer);
  }, [flash]);

  const searchString = searchParams.toString();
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
      generation.current++;
    };
  }, [searchString, reloadTick, setHealthBanner, showToast]);

  const decide = useCallback(
    async (card: Card, decision: Exclude<Decision, 'seen'>, el?: HTMLFormElement | null) => {
      if (busyRef.current || dataRef.current?.cards[0]?.id !== card.id) return;
      busyRef.current = true;
      setBusy(true);
      if (el) el.classList.add('flying', `fly-${decision === 'yes' ? 'right' : decision === 'no' ? 'left' : 'up'}`);
      try {
        await api(`/api/listings/${card.id}/triage`, {
          method: 'POST',
          json: { decision },
        });
        generation.current++;
        const current = dataRef.current;
        if (current?.cards[0]?.id === card.id) {
          const next = { ...current, cards: current.cards.slice(1), total: Math.max(0, current.total - 1) };
          dataRef.current = next;
          setData(next);
        }
        setFlash({ tone: decision, decidedId: card.id });
        setReloadTick((tick) => tick + 1);
      } catch {
        if (el) {
          el.classList.remove('flying', 'fly-right', 'fly-left', 'fly-up');
          el.classList.remove('dragging', 'drag-left', 'drag-right', 'drag-up');
          delete el.dataset.decision;
          el.style.transform = '';
        }
        setFlash({ tone: 'error' });
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [],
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
      const target = event.target as HTMLElement;
      const el = target.closest('form.deck-card.is-active') as HTMLFormElement | null;
      if (!el) return;
      if (target.closest('.deck-actions')) return;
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
      el.setPointerCapture?.(event.pointerId);
    };

    const onPointerMove = (event: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== event.pointerId) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      const width = drag.el.offsetWidth || 1;
      const height = drag.el.offsetHeight || 1;
      if (Math.abs(dx) > 8 || Math.abs(dy) > 8) drag.moved = true;
      drag.el.style.transform = `translate3d(${dx}px, ${dy}px, 0) rotate(${dx / 20}deg)`;
      let feedback: string | null = null;
      if (Math.abs(dx) > width * 0.35) feedback = dx > 0 ? 'yes' : 'no';
      else if (dy < -height * 0.25) feedback = 'maybe';
      else if (dx > width * 0.12) feedback = 'yes';
      else if (dx < -width * 0.12) feedback = 'no';
      else if (dy < -height * 0.25 * 0.6) feedback = 'maybe';
      if (feedback) drag.el.dataset.decision = feedback;
      else delete drag.el.dataset.decision;
      drag.el.classList.toggle('drag-right', feedback === 'yes');
      drag.el.classList.toggle('drag-left', feedback === 'no');
      drag.el.classList.toggle('drag-up', feedback === 'maybe');
    };

    const finish = (event: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== event.pointerId) return;
      dragRef.current = null;
      const { el, card, x, y, moved } = drag;
      const dx = event.clientX - x;
      const dy = event.clientY - y;
      if (moved) {
        suppressClickRef.current = Date.now() + 400;
        el.classList.remove('dragging');
      }
      const width = el.offsetWidth || 1;
      const height = el.offsetHeight || 1;
      let decision: Exclude<Decision, 'seen'> | null = null;
      if (Math.abs(dx) > width * 0.35) decision = dx > 0 ? 'yes' : 'no';
      else if (dy < -height * 0.25) decision = 'maybe';
      if (decision) {
        decide(card, decision, el).catch(() => undefined);
        return;
      }
      el.classList.remove('dragging', 'drag-left', 'drag-right', 'drag-up');
      delete el.dataset.decision;
      el.classList.add('snap-back');
      window.setTimeout(() => {
        el.classList.remove('snap-back');
        el.style.transform = '';
      }, 220);
      el.style.transform = '';
    };

    const onPointerCancel = (event: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== event.pointerId) return;
      dragRef.current = null;
      drag.el.classList.remove('dragging', 'drag-left', 'drag-right', 'drag-up');
      delete drag.el.dataset.decision;
      drag.el.style.transform = '';
    };

    deck.addEventListener('pointerdown', onPointerDown);
    deck.addEventListener('pointermove', onPointerMove);
    deck.addEventListener('pointerup', finish);
    deck.addEventListener('pointercancel', onPointerCancel);
    const preventDrag = (event: Event) => event.preventDefault();
    deck.addEventListener('dragstart', preventDrag);
    return () => {
      deck.removeEventListener('pointerdown', onPointerDown);
      deck.removeEventListener('pointermove', onPointerMove);
      deck.removeEventListener('pointerup', finish);
      deck.removeEventListener('pointercancel', onPointerCancel);
      deck.removeEventListener('dragstart', preventDrag);
    };
  }, [decide]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const target = event.target as HTMLElement | null;
      const editable = Boolean(target?.closest?.('input, textarea, select, [contenteditable]'));
      const cards = dataRef.current?.cards ?? [];
      const active = cards[0];
      if (!active) return;
      if (event.key === 'Enter') {
        if (target?.closest?.('input, textarea, select, button, a, [contenteditable]')) return;
        const external = safeHttpUrl(active.url);
        if (external !== '#') {
          event.preventDefault();
          window.open(external, '_blank', 'noopener');
        }
        return;
      }
      if (editable) return;
      let decision: Exclude<Decision, 'seen'> | null = null;
      if (event.key === 'ArrowUp' && event.shiftKey) decision = 'maybe';
      else if (event.key === 'ArrowLeft') decision = 'no';
      else if (event.key === 'ArrowRight') decision = 'yes';
      if (!decision) return;
      event.preventDefault();
      decide(active, decision, activeCardRef.current).catch(() => undefined);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [decide]);

  const applyFilters = (params: URLSearchParams) => {
    const query = params.toString();
    navigate(query ? `/deck?${query}` : '/deck');
  };

  const sortParam = '';

  return (
    <>
      <div className="page-head deck-head">
        <div>
          <h1>Descobrir</h1>
          <p className="deck-progress">
            <span id="deck-progress">{data?.total ?? 0}</span> restantes
          </p>
        </div>
        <div className="deck-head-actions">
          <Link
            className="icon-btn"
            to={`/novos${data?.query ? `?${data.query}` : ''}`}
            title="Ver em lista"
            aria-label="Ver em lista"
          >
            <Icon name="list" />
          </Link>
          <Link
            className="icon-btn active"
            to={`/deck${data?.query ? `?${data.query}` : ''}`}
            title="Modo deck"
            aria-label="Modo deck"
          >
            <Icon name="deck" />
          </Link>
        </div>
      </div>

      {data && (
        <Filters
          filters={data.filters}
          options={data.options}
          savedFilters={[]}
          query={data.query}
          sort={sortParam}
          onApply={applyFilters}
          onClear={() => navigate('/deck')}
          onSavedChange={() => setReloadTick((tick) => tick + 1)}
        />
      )}

      <div id="deck" className="deck" ref={deckRef} data-total={data?.total ?? 0}>
        {flash && (
          <div
            className={`flash flash-${flash.tone}`}
            aria-live="polite"
            role={flash.tone === 'error' ? 'alert' : undefined}
          >
            {flash.tone === 'error' ? (
              <span>Não deu para salvar. Tente de novo.</span>
            ) : (
              <>
                <span>✓ {DECISION_LABELS[flash.tone]} salvo</span>
                {flash.decidedId && (
                  <button type="button" className="flash-undo" onClick={() => undo()}>
                    Desfazer
                  </button>
                )}
              </>
            )}
          </div>
        )}

        {data &&
          data.cards.map((card, index) => {
            const active = index === 0;
            const failed = flash?.tone === 'error' && active;
            const remaining = data.total - index;
            return (
              <form
                key={card.id}
                ref={active ? activeCardRef : undefined}
                className={`deck-card${active ? ' is-active' : ''}${failed ? ' card-failed' : ''}`}
                data-id={card.id}
                data-href={`/imovel/${card.id}`}
                data-remaining={remaining}
                onSubmit={(event) => event.preventDefault()}
                onClick={(event) => {
                  if (Date.now() < suppressClickRef.current) return;
                  if (!active) return;
                  const target = event.target as HTMLElement;
                  if (target.closest('a, button, .deck-actions')) return;
                  navigate(`/imovel/${card.id}`);
                }}
              >
                <Link className="media" to={`/imovel/${card.id}`}>
                  <img
                    className="deck-photo"
                    draggable={false}
                    src={card.photo_large_url || '/static/placeholder.svg'}
                    alt=""
                    fetchPriority={active ? 'high' : 'low'}
                    onDragStart={(event) => event.preventDefault()}
                    onError={(event) => {
                      if (!event.currentTarget.src.endsWith('/static/placeholder.svg')) {
                        event.currentTarget.src = '/static/placeholder.svg';
                      }
                    }}
                  />
                  <span className="badge source">{card.source_id}</span>
                  {card.sources_count > 1 && (
                    <span className="badge multi">{card.sources_count} sites</span>
                  )}
                </Link>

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
                    {intOrDash(card.bedrooms)} q · {intOrDash(card.bathrooms)} ban ·{' '}
                    {intOrDash(card.parking)} vaga · {intOrDash(card.area_usable)} m²
                    {card.area_land ? ` · terreno ${intOrDash(card.area_land)} m²` : ''}
                  </p>
                </div>

                <div className="deck-actions">
                  <button
                    type="button"
                    className="btn no"
                    data-decision="no"
                    disabled={busy}
                    aria-label="Não"
                    title="Não (←)"
                    onClick={() => decide(card, 'no', active ? activeCardRef.current : null)}
                  >
                    <Icon name="no" />
                  </button>
                  <button
                    type="button"
                    className="btn maybe"
                    data-decision="maybe"
                    disabled={busy}
                    aria-label="Talvez"
                    title="Talvez (Shift+↑)"
                    onClick={() => decide(card, 'maybe', active ? activeCardRef.current : null)}
                  >
                    <Icon name="maybe" />
                  </button>
                  <button
                    type="button"
                    className="btn yes"
                    data-decision="yes"
                    disabled={busy}
                    aria-label="Interessa"
                    title="Interessa (→)"
                    onClick={() => decide(card, 'yes', active ? activeCardRef.current : null)}
                  >
                    <Icon name="yes" />
                  </button>
                </div>
              </form>
            );
          })}

        {loading && !data && <p className="deck-empty">Carregando…</p>}
        {!loading && data && data.cards.length === 0 && (
          <p className="deck-empty">Nenhum imóvel novo com esses filtros.</p>
        )}
      </div>
    </>
  );
}
