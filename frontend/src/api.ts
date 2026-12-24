let csrfToken = '';

export function setCsrfToken(token: string): void {
  csrfToken = token;
}

let databaseEpoch = '';

export const DATABASE_RESTORED_EVENT = 'imovel:database-restored';

export function setDatabaseEpoch(epoch: string): void {
  databaseEpoch = epoch;
}

export function getDatabaseEpoch(): string {
  return databaseEpoch;
}

export function reloadOnEpochChange(epoch: string): boolean {
  if (databaseEpoch && epoch && databaseEpoch !== epoch) {
    window.location.reload();
    return true;
  }
  return false;
}

export class ApiError extends Error {
  status: number;
  body: unknown;

  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
  }
}

interface RequestOptions {
  method?: string;
  json?: unknown;
  form?: FormData;
}

function resolveMethod(options: RequestOptions): string {
  if (options.method) return options.method;
  return options.json !== undefined || options.form ? 'POST' : 'GET';
}

function buildHeaders(method: string, options: RequestOptions): Record<string, string> {
  const headers: Record<string, string> = {};
  if (method !== 'GET' && method !== 'HEAD') {
    if (csrfToken) headers['X-CSRF-Token'] = csrfToken;
    if (databaseEpoch) headers['X-Database-Epoch'] = databaseEpoch;
  }
  if (options.json !== undefined && !options.form) {
    headers['Content-Type'] = 'application/json';
  }
  return headers;
}

function buildBody(options: RequestOptions): BodyInit | undefined {
  if (options.form) return options.form;
  if (options.json !== undefined) return JSON.stringify(options.json);
  return undefined;
}

function isJsonResponse(response: Response): boolean {
  return (response.headers.get('content-type') ?? '').includes('application/json');
}

async function readPayload(response: Response, method: string): Promise<unknown> {
  if (isJsonResponse(response)) {
    if (!response.ok) {
      try {
        const payload: unknown = await response.json();
        return payload;
      } catch {
        return null;
      }
    }
    const payload: unknown = await response.json();
    return payload;
  }
  if (response.ok && method !== 'GET' && method !== 'HEAD') {
    return response.text();
  }
  return null;
}

function errorDetail(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object' || !('detail' in payload)) return null;
  return typeof payload.detail === 'string' ? payload.detail : null;
}

function notifyUnauthorized(response: Response, path: string): void {
  const ignored = path.startsWith('/api/login') || path.startsWith('/api/session');
  if (response.status === 401 && !ignored) {
    window.dispatchEvent(new Event('imovel:unauthorized'));
  }
}

async function requestResponse(
  path: string,
  method: string,
  options: RequestOptions,
): Promise<Response> {
  try {
    return await fetch(path, {
      method,
      headers: buildHeaders(method, options),
      body: buildBody(options),
      credentials: 'same-origin',
    });
  } catch (error) {
    throw new ApiError(0, 'Sem conexão com o servidor.', error);
  }
}

function notifyRestoredDatabase(response: Response, payload: unknown): void {
  if (response.status === 409 && errorDetail(payload) === 'banco de dados restaurado') {
    window.dispatchEvent(new Event(DATABASE_RESTORED_EVENT));
  }
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = resolveMethod(options);
  const response = await requestResponse(path, method, options);
  const payload = await readPayload(response, method);
  if (!response.ok) {
    notifyUnauthorized(response, path);
    notifyRestoredDatabase(response, payload);
    throw new ApiError(
      response.status,
      errorDetail(payload) ?? `Erro ${response.status}`,
      payload,
    );
  }
  return payload as T;
}

async function downloadErrorMessage(response: Response): Promise<string> {
  const payload = await readPayload(response, 'GET');
  return errorDetail(payload) ?? `Erro ${response.status}`;
}

type AnchorTarget = HTMLAnchorElement;

function saveBlob(blob: Blob, anchor: AnchorTarget, filename: string): void {
  const url = URL.createObjectURL(blob);
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  const headers: Record<string, string> = {};
  if (csrfToken) headers['X-CSRF-Token'] = csrfToken;
  const response = await fetch(path, {
    method: 'POST',
    headers,
    credentials: 'same-origin',
  });
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event('imovel:unauthorized'));
    throw new ApiError(response.status, await downloadErrorMessage(response));
  }
  const blob = await response.blob();
  const disposition = response.headers.get('content-disposition') ?? '';
  const match = /filename="?([^";]+)"?/.exec(disposition);
  const filename = match ? match[1] : fallbackName;
  saveBlob(blob, document.createElement('a'), filename);
}
