const TYPE_LABELS: Record<string, string> = {
  house: 'Casa',
  apartment: 'Apartamento',
  land: 'Terreno',
  farm: 'Chácara',
  commercial: 'Comercial',
};

function toNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

export function brl(value: unknown): string {
  const number = toNumber(value);
  if (number === null) return '—';
  return new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 }).format(number);
}

export function brlOrDash(value: unknown): string {
  const number = toNumber(value);
  return number === null ? '—' : `R$ ${brl(number)}`;
}

export function intOrDash(value: unknown): string {
  const number = toNumber(value);
  return number === null ? '—' : String(Math.trunc(number));
}

export function areaOrDash(value: unknown): string {
  const number = toNumber(value);
  return number === null ? '—' : `${new Intl.NumberFormat('pt-BR').format(number)} m²`;
}

export function typeLabel(value: string | null | undefined): string {
  if (!value) return 'Imóvel';
  const key = value.toLowerCase();
  if (Object.hasOwn(TYPE_LABELS, key)) return TYPE_LABELS[key];
  return value.charAt(0).toUpperCase() + value.slice(1);
}

export function formatDateTime(iso: string | null | undefined, tz: string): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  try {
    return new Intl.DateTimeFormat('pt-BR', {
      timeZone: tz,
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date);
  } catch {
    return date.toLocaleString('pt-BR');
  }
}

export function formatDate(iso: string | null | undefined, tz: string): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  try {
    return new Intl.DateTimeFormat('pt-BR', {
      timeZone: tz,
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    }).format(date);
  } catch {
    return date.toLocaleDateString('pt-BR');
  }
}

export function formatBytes(size: number): string {
  if (!Number.isFinite(size) || size <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = size;
  let index = 0;
  while (value >= 1024 && index < units.length - 1 && units[index] !== 'GB') {
    value /= 1024;
    index += 1;
  }
  return index === 0 ? `${value} B` : `${value.toFixed(1)} ${units[index]}`;
}

export function safeHttpUrl(value: string | null | undefined): string {
  const url = value ?? '';
  return /^https?:\/\//i.test(url) ? url : '#';
}

export function imageProxyUrl(url: string, width: number): string {
  return `/img?u=${encodeURIComponent(url)}&w=${width}`;
}
