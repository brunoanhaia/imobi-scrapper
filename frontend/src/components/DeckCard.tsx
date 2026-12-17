import type { RefObject } from 'react';
import { Link } from 'react-router-dom';
import type { TriageDecision } from '../deck';
import type { DomForm } from '../dom';
import { brl, intOrDash, typeLabel } from '../format';
import type { Card } from '../types';
import { handleImageFallback } from './Card';
import { Icon } from './Icon';

const DECISIONS: readonly TriageDecision[] = ['no', 'maybe', 'yes'];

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

export function DeckCard({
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
  const remaining = total - index;

  return (
    <form
      ref={active ? activeCardRef : undefined}
      className={`deck-card${active ? ' is-active' : ''}${failed ? ' card-failed' : ''}`}
      data-id={card.id}
      data-href={`/imovel/${card.id}`}
      data-remaining={remaining}
    >
      <Link
        className="deck-main"
        to={`/imovel/${card.id}`}
        onClick={(event) => {
          if (Date.now() < suppressClickRef.current) event.preventDefault();
        }}
      >
        <div className="media">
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
        </div>
        <DeckCardBody card={card} />
      </Link>
      <DeckCardActions
        busy={busy}
        onDecide={(decision) => {
          onDecide(card, decision, active ? activeCardRef.current : null);
        }}
      />
    </form>
  );
}
