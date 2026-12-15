import { Link, useNavigate } from 'react-router-dom';
import { brl, intOrDash, typeLabel } from '../format';
import type { Card, Decision } from '../types';
import { Icon } from './Icon';

function pickedLabel(interested: string): string {
  if (interested === 'yes') return 'interessa';
  if (interested === 'maybe') return 'talvez';
  return 'não';
}

export function ListingCard({
  card,
  busy,
  onDecide,
}: {
  card: Card;
  busy: boolean;
  onDecide: (decision: Exclude<Decision, 'seen'>) => void;
}) {
  const navigate = useNavigate();
  const open = card.photo_url || '/static/placeholder.svg';

  return (
    <article
      className="card"
      id={`card-${card.id}`}
      data-href={`/imovel/${card.id}`}
      onClick={(event) => {
        if ((event.target as HTMLElement).closest('a, button')) return;
        navigate(`/imovel/${card.id}`);
      }}
    >
      <Link className="media" to={`/imovel/${card.id}`}>
        <img
          src={open}
          alt={card.title || 'Foto do imóvel'}
          loading="lazy"
          width={640}
          height={480}
          onError={(event) => {
            if (!event.currentTarget.src.endsWith('/static/placeholder.svg')) {
              event.currentTarget.src = '/static/placeholder.svg';
            }
          }}
        />
        <span className="badge source">{card.source_id}</span>
        {card.sources_count > 1 && <span className="badge multi">{card.sources_count} sites</span>}
        <span className="card-badges">
          {card.interested && (
            <span className={`badge picked picked-${card.interested}`}>
              {pickedLabel(card.interested)}
            </span>
          )}
          {card.is_new && <span className="badge new">novo</span>}
          {card.price_drop !== null && card.price_drop !== undefined && card.price_drop > 0 && (
            <span className="badge drop">↓ R$ {brl(card.price_drop)}</span>
          )}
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
      </Link>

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
          {intOrDash(card.bedrooms)} q · {intOrDash(card.bathrooms)} ban ·{' '}
          {intOrDash(card.parking)} vaga · {intOrDash(card.area_usable)} m²
          {card.area_land ? ` · terreno ${intOrDash(card.area_land)} m²` : ''}
        </p>
        {card.missing.length > 0 && <p className="meta">Falta: {card.missing.join(', ')}</p>}
      </div>

      <div className="actions">
        {(['no', 'maybe', 'yes'] as const).map((decision) => (
          <button
            key={decision}
            type="button"
            className={`btn ${decision}`}
            data-decision={decision}
            data-listing-id={card.id}
            disabled={busy}
            aria-label={decision === 'no' ? 'Não' : decision === 'maybe' ? 'Talvez' : 'Interessa'}
            title={decision === 'no' ? 'Não' : decision === 'maybe' ? 'Talvez' : 'Interessa'}
            onClick={(event) => {
              event.stopPropagation();
              onDecide(decision);
            }}
          >
            <Icon name={decision} />
          </button>
        ))}
      </div>
    </article>
  );
}
