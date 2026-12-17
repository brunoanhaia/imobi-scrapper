import type { SyntheticEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import type { DomImage } from '../dom';
import { brl, intOrDash, typeLabel } from '../format';
import type { Card, Decision, Interested } from '../types';
import { Icon } from './Icon';

const DECISIONS = ['no', 'maybe', 'yes'] as const;
type TriageDecision = Exclude<Decision, 'seen'>;

export function handleImageFallback(event: SyntheticEvent<DomImage>): void {
  const image = event.currentTarget;
  if (!image.src.endsWith('/static/placeholder.svg')) {
    image.src = '/static/placeholder.svg';
  }
}

function pickedLabel(interested: Interested): string {
  if (interested === 'yes') return 'interessa';
  if (interested === 'maybe') return 'talvez';
  return 'não';
}

function decisionLabel(decision: TriageDecision): string {
  if (decision === 'no') return 'Não';
  if (decision === 'maybe') return 'Talvez';
  return 'Interessa';
}

function SourceBadges({ sourceId, count }: Readonly<{ sourceId: string; count: number }>) {
  return (
    <>
      <span className="badge source">{sourceId}</span>
      {count > 1 && <span className="badge multi">{count} sites</span>}
    </>
  );
}

function CardBadges({ card }: Readonly<{ card: Card }>) {
  const drop = card.price_drop;
  return (
    <>
      <SourceBadges sourceId={card.source_id} count={card.sources_count} />
      <span className="card-badges">
        {card.interested && (
          <span className={`badge picked picked-${card.interested}`}>
            {pickedLabel(card.interested)}
          </span>
        )}
        {card.is_new && <span className="badge new">novo</span>}
        {drop !== null && drop > 0 && <span className="badge drop">↓ R$ {brl(drop)}</span>}
        {card.ppm2_delta_pct !== null && card.ppm2_delta_pct < -5 && (
          <span className="badge deal">{Math.abs(Math.round(card.ppm2_delta_pct))}% abaixo</span>
        )}
        {card.has_notes && (
          <span className="badge note" title={card.notes_preview}>
            nota
          </span>
        )}
        {!card.is_active && <span className="badge stale">fora do ar</span>}
        {card.is_stale && <span className="badge stale">antigo</span>}
      </span>
    </>
  );
}

function CardBody({ card }: Readonly<{ card: Card }>) {
  return (
    <div className="body">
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
      {card.missing.length > 0 && <p className="meta">Falta: {card.missing.join(', ')}</p>}
    </div>
  );
}

interface CardActionsProps {
  card: Card;
  busy: boolean;
  // eslint-disable-next-line no-unused-vars
  onDecide: (decision: TriageDecision) => void;
}

function CardActions({ card, busy, onDecide }: Readonly<CardActionsProps>) {
  return (
    <div className="actions">
      {DECISIONS.map((decision) => (
        <button
          key={decision}
          type="button"
          className={`btn ${decision}`}
          data-decision={decision}
          data-listing-id={card.id}
          disabled={busy}
          aria-label={decisionLabel(decision)}
          title={decisionLabel(decision)}
          onClick={(event) => {
            event.stopPropagation();
            onDecide(decision);
          }}
        >
          <Icon name={decision} />
        </button>
      ))}
    </div>
  );
}

interface ListingCardProps {
  card: Card;
  busy: boolean;
  // eslint-disable-next-line no-unused-vars
  onDecide: (decision: TriageDecision) => void;
}

export function ListingCard({ card, busy, onDecide }: Readonly<ListingCardProps>) {
  const navigate = useNavigate();
  const open = card.photo_url || '/static/placeholder.svg';

  const handleCardClick = (event: React.MouseEvent<HTMLElement>) => {
    const target = event.target;
    if (target instanceof Element && target.closest('a, button')) return;
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    navigate(`/imovel/${card.id}`);
  };

  const handleCardKeyDown = (event: React.KeyboardEvent<HTMLElement>) => {
    if (event.target !== event.currentTarget) return;
    if (event.key !== 'Enter' && event.key !== ' ') return;
    event.preventDefault();
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    navigate(`/imovel/${card.id}`);
  };

  return (
    <article
      className="card"
      id={`card-${card.id}`}
      data-href={`/imovel/${card.id}`}
      role="link"
      tabIndex={0}
      onClick={handleCardClick}
      onKeyDown={handleCardKeyDown}
    >
      <Link className="media" to={`/imovel/${card.id}`}>
        <img
          src={open}
          alt={card.title || 'Foto do imóvel'}
          loading="lazy"
          width={640}
          height={480}
          onError={handleImageFallback}
        />
        <CardBadges card={card} />
      </Link>
      <CardBody card={card} />
      <CardActions card={card} busy={busy} onDecide={onDecide} />
    </article>
  );
}
