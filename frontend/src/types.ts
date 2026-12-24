export type Decision = 'yes' | 'maybe' | 'no' | 'seen';
export type TriageDecision = Exclude<Decision, 'seen'>;
export type Interested = 'yes' | 'maybe' | 'no' | null;
export type ListMode = 'novos' | 'yes' | 'maybe' | 'no';
export type SortKey = 'recent' | 'price' | 'ppm2';

export interface SessionInfo {
  authenticated: boolean;
  configured: boolean;
  csrf: string;
  version: string;
  backup_enabled: boolean;
  tz: string;
  city: string;
  min_password: number;
  login_required: boolean;
  require_login: boolean;
  database_epoch: string;
}

export interface Card {
  id: number;
  title: string;
  price: number | null;
  price_per_sqm: number | null;
  median_ppm2: number | null;
  ppm2_delta_pct: number | null;
  neighborhood: string;
  property_type: string;
  area_usable: number | null;
  area_land: number | null;
  bedrooms: number | null;
  bathrooms: number | null;
  parking: number | null;
  source_id: string;
  url: string;
  photo_url: string;
  photo_large_url: string;
  sources_count: number;
  seen: boolean;
  interested: Interested;
  notes: string;
  has_notes: boolean;
  notes_preview: string;
  is_new: boolean;
  price_drop: number | null;
  is_stale: boolean;
  missing: string[];
  first_seen_at: string | null;
  is_active: boolean;
}

export interface FiltersPayload {
  min_price: string | null;
  max_price: string | null;
  bedrooms: number | null;
  parking: number | null;
  area_min: string | null;
  land_min: string | null;
  max_ppm2: string | null;
  property_type: string | null;
  source_id: string | null;
  q: string | null;
  neighborhoods: string[];
  new_only: boolean;
  has_drop: boolean;
  complete_only: boolean;
  is_empty: boolean;
}

export interface Options {
  neighborhoods: string[];
  sources: string[];
}

export interface SavedFilter {
  id: number;
  name: string;
  query: string;
  is_default: boolean;
}

export interface ListResponse {
  mode: string;
  sort: SortKey;
  cards: Card[];
  has_next: boolean;
  total: number;
  page: number;
  next_cursor: string | null;
  query: string;
  filters: FiltersPayload;
  options: Options;
  saved_filters: SavedFilter[];
  health_banner: string;
  applied_default: boolean;
}

export interface DeckResponse {
  mode: 'deck';
  cards: Card[];
  total: number;
  query: string;
  filters: FiltersPayload;
  options: Options;
  health_banner: string;
}

export interface TriageResponse {
  ok: boolean;
  listing_id: number;
  card: Card;
  interested: Interested;
  label?: string;
  decision?: Decision;
}

export interface ListingDetail {
  id: number;
  source_id: string;
  external_id: string;
  url: string;
  title: string | null;
  description: string | null;
  purpose: string;
  property_type: string | null;
  city: string | null;
  neighborhood: string | null;
  address: string | null;
  price: string | null;
  condo_fee: string | null;
  iptu: string | null;
  area_usable: string | null;
  area_land: string | null;
  area_total: string | null;
  price_per_sqm: string | null;
  bedrooms: number | null;
  bathrooms: number | null;
  parking: number | null;
  advertiser: string | null;
  photos: string[];
  photo_large: string | null;
  group_key: string | null;
  group_key_override: string | null;
  group_key_override_reason: string | null;
  is_active: boolean;
  deactivated_reason: string | null;
  first_seen_at: string | null;
  last_seen_at: string | null;
}

export interface TriageInfo {
  seen: boolean;
  interested: Interested;
  notes: string | null;
  classified_at: string | null;
}

export interface DetailInfo {
  title: string | null;
  description: string | null;
  photos: string[];
  condo_fee: string | null;
  iptu: string | null;
  area_land: string | null;
  error: string | null;
  fetched_at: string | null;
}

export interface GroupListing {
  id: number;
  source_id: string;
  title: string | null;
  price: string | null;
  price_per_sqm: string | null;
  area_usable: string | null;
  url: string;
}

export interface PricePoint {
  seen_at: string | null;
  price: string | null;
}

export interface MergeTarget {
  id: number;
  title: string | null;
  source_id: string;
}

export interface DetailResponse {
  listing: ListingDetail;
  triage: TriageInfo;
  detail: DetailInfo | null;
  photos: string[];
  group: GroupListing[];
  history: PricePoint[];
  description: string;
  gone: boolean;
  enriched: boolean;
  merge_search: string;
  merge_targets: MergeTarget[];
}

export interface BulkPreview {
  count: number;
  decision: 'yes' | 'no' | 'maybe';
  decision_label: string;
  q: string;
  filters?: FiltersPayload;
  too_many: boolean;
  limit: number;
  token: string;
  error: string | null;
}

export interface SourceHealth {
  id: string;
  name: string;
  enabled: boolean;
  status: string | null;
  last_run_at: string | null;
  age_hours: number | null;
  kept: number;
  failed_requests: number;
  error: string;
  verdict: string;
}

export interface DigestInfo {
  created_at: string | null;
  channel: string | null;
  status: string | null;
  error: string | null;
}

export interface ImageStats {
  cache_mb?: number;
  misses?: number;
  success?: number;
  failure?: number;
  rejected?: number;
  last_error?: string | null;
}

export interface StatusResponse {
  sources: SourceHealth[];
  degraded: SourceHealth[];
  banner: string;
  image_stats: ImageStats;
  digest: DigestInfo | null;
  tz: string;
}

export interface TelegramSettings {
  enabled: boolean;
  chat_id: string;
  hint: string;
  token_source: string;
  hour: number;
  ready: boolean;
  env_disabled: boolean;
  last_test: string;
  digest: DigestInfo | null;
  tz: string;
  message?: string | null;
  error?: string | null;
}

export interface SafetyDump {
  name: string;
  when: string;
  size: number;
}

export interface BackupInfo {
  safety: SafetyDump[];
  max_mb: number;
  tz: string;
}
