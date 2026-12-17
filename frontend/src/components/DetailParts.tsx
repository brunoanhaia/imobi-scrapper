import type { FormEvent } from 'react';
import { handleImageFallback } from './Card';
import { Icon } from './Icon';
import {
  areaOrDash,
  brl,
  brlOrDash,
  formatDate,
  formatDateTime,
  imageProxyUrl,
  intOrDash,
  safeHttpUrl,
} from '../format';
import type {
  DetailResponse,
  GroupListing,
  ListingDetail as ListingDetailData,
  MergeTarget,
  PricePoint,
  TriageDecision,
  TriageInfo,
} from '../types';

const DECISIONS: readonly TriageDecision[] = ['no', 'maybe', 'yes'];

function decisionLabel(decision: TriageDecision): string {
  if (decision === 'no') return 'Não';
  if (decision === 'maybe') return 'Talvez';
  return 'Interessa';
}

interface BackLinkProps {
  onBack: () => void;
}

export function BackLink({ onBack }: Readonly<BackLinkProps>) {
  return (
    <a
      className="back"
      href="/novos"
      onClick={(event) => {
        event.preventDefault();
        onBack();
      }}
    >
      ← voltar
    </a>
  );
}

interface TriageButtonsProps {
  listingId: number;
  interested: TriageInfo['interested'];
  busy: boolean;
  // eslint-disable-next-line no-unused-vars
  onDecide: (decision: TriageDecision) => void;
}

export function TriageButtons({ listingId, interested, busy, onDecide }: Readonly<TriageButtonsProps>) {
  return (
    <div className="actions detail-actions" id="triage-buttons">
      {DECISIONS.map((decision) => (
        <button
          key={decision}
          type="button"
          className={`btn ${decision}${interested === decision ? ' active' : ''}`}
          data-decision={decision}
          data-listing-id={listingId}
          disabled={busy}
          aria-pressed={interested === decision}
          aria-label={decisionLabel(decision)}
          title={decisionLabel(decision)}
          onClick={() => {
            onDecide(decision);
          }}
        >
          <Icon name={decision} />
        </button>
      ))}
    </div>
  );
}

export function Gallery({ photos }: Readonly<{ photos: string[] }>) {
  if (photos.length === 0) {
    return (
      <div className="gallery">
        <img src="/static/placeholder.svg" alt="" width={900} height={675} />
      </div>
    );
  }
  return (
    <div className="gallery">
      {photos.slice(0, 12).map((photo) => (
        <img
          key={photo}
          src={imageProxyUrl(photo, 900)}
          alt=""
          loading="lazy"
          width={900}
          height={675}
          onError={handleImageFallback}
        />
      ))}
    </div>
  );
}

interface FactsProps {
  listing: ListingDetailData;
  triage: TriageInfo;
  detail: DetailResponse['detail'];
  tz: string;
}

export function Facts({ listing, triage, detail, tz }: Readonly<FactsProps>) {
  const condo = detail?.condo_fee ?? listing.condo_fee;
  const iptu = detail?.iptu ?? listing.iptu;
  const land = detail?.area_land ?? listing.area_land;
  const areaLabel = listing.property_type === 'apartment' ? 'Área útil' : 'Área da casa';
  return (
    <ul className="facts">
      <li>
        <span>{areaLabel}</span>
        <b>{areaOrDash(listing.area_usable)}</b>
      </li>
      <li>
        <span>Terreno</span>
        <b>{areaOrDash(land)}</b>
      </li>
      <li>
        <span>Quartos</span>
        <b>{intOrDash(listing.bedrooms)}</b>
      </li>
      <li>
        <span>Banheiros</span>
        <b>{intOrDash(listing.bathrooms)}</b>
      </li>
      <li>
        <span>Vagas</span>
        <b>{intOrDash(listing.parking)}</b>
      </li>
      <li>
        <span>Condomínio</span>
        <b>{condo ? brlOrDash(condo) : '—'}</b>
      </li>
      <li>
        <span>IPTU</span>
        <b>{iptu ? brlOrDash(iptu) : '—'}</b>
      </li>
      <li>
        <span>Fonte</span>
        <b>{listing.source_id}</b>
      </li>
      <li>
        <span>Inserido</span>
        <b>{formatDateTime(listing.first_seen_at, tz)}</b>
      </li>
      {triage.classified_at && (
        <li>
          <span>Classificado</span>
          <b>{formatDateTime(triage.classified_at, tz)}</b>
        </li>
      )}
    </ul>
  );
}

export function GroupSection({ group }: Readonly<{ group: GroupListing[] }>) {
  if (group.length === 0) return null;
  return (
    <section className="block">
      <h2>Também anunciado em</h2>
      <ul className="group">
        {group.map((other) => {
          const url = safeHttpUrl(other.url);
          return (
            <li key={other.id}>
              <span className="tag">{other.source_id}</span>
              <span>R$ {brl(other.price)}</span>
              {other.price_per_sqm && <span>{brl(other.price_per_sqm)}/m²</span>}
              {other.area_usable && <span>{intOrDash(other.area_usable)} m²</span>}
              {url !== '#' && (
                <a href={url} target="_blank" rel="noopener">
                  abrir ↗
                </a>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function HistorySection({ history, tz }: Readonly<{ history: PricePoint[]; tz: string }>) {
  if (history.length <= 1) return null;
  return (
    <section className="block">
      <h2>Histórico de preço</h2>
      <ul className="history">
        {history.map((point, index) => (
          <li key={`${point.seen_at ?? ''}-${index}`}>
            <span>{formatDate(point.seen_at, tz)}</span>
            <b>R$ {brl(point.price)}</b>
          </li>
        ))}
      </ul>
    </section>
  );
}

interface GroupCorrectionProps {
  listing: ListingDetailData;
  hasGroup: boolean;
  mergeSearch: string;
  mergeTargets: MergeTarget[];
  mergeInput: string;
  mergeTargetId: string;
  // eslint-disable-next-line no-unused-vars
  onMergeInput: (value: string) => void;
  // eslint-disable-next-line no-unused-vars
  onSearch: (event: FormEvent) => void;
  // eslint-disable-next-line no-unused-vars
  onMerge: (event: FormEvent) => void;
  onSplit: () => void;
  onReset: () => void;
  // eslint-disable-next-line no-unused-vars
  onSelectTarget: (value: string) => void;
}

export function GroupCorrection({
  listing,
  hasGroup,
  mergeSearch,
  mergeTargets,
  mergeInput,
  mergeTargetId,
  onMergeInput,
  onSearch,
  onMerge,
  onSplit,
  onReset,
  onSelectTarget,
}: Readonly<GroupCorrectionProps>) {
  return (
    <section className="block">
      <h2>Corrigir agrupamento</h2>
      <div className="filter-actions">
        {hasGroup && (
          <button type="button" className="link-button" onClick={onSplit}>
            separar este anúncio
          </button>
        )}
        {listing.group_key_override && (
          <button type="button" className="link-button" onClick={onReset}>
            desfazer correção
          </button>
        )}
      </div>
      <form onSubmit={onSearch}>
        <label>
          Buscar anúncio para mesclar{' '}
          <input
            name="mesclar_busca"
            value={mergeInput}
            onChange={(event) => {
              onMergeInput(event.target.value);
            }}
            placeholder="Título ou endereço"
            maxLength={120}
            required
          />
        </label>
        <button className="btn ghost" type="submit">
          Buscar
        </button>
      </form>
      {mergeTargets.length > 0 ? (
        <form onSubmit={onMerge}>
          <label>
            Anúncio para mesclar{' '}
            <select
              name="target_id"
              required
              value={mergeTargetId}
              onChange={(event) => {
                onSelectTarget(event.target.value);
              }}
            >
              <option value="">Selecione um anúncio</option>
              {mergeTargets.map((other) => (
                <option key={other.id} value={other.id}>
                  #{other.id} — {other.title} · {other.source_id}
                </option>
              ))}
            </select>
          </label>
          <button className="btn ghost" type="submit">
            Mesclar
          </button>
        </form>
      ) : (
        mergeSearch && <p>Nenhum outro anúncio encontrado.</p>
      )}
    </section>
  );
}
