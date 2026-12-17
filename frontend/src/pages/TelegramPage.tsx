import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError } from '../api';
import { formatDateTime } from '../format';
import { useSession } from '../state';
import type { TelegramSettings } from '../types';

function TelegramBadge({ data }: Readonly<{ data: TelegramSettings }>) {
  if (data.ready) return <span className="badge ok">ativo</span>;
  if (data.enabled) return <span className="badge bad">incompleto</span>;
  return <span className="badge">inativo</span>;
}

function TelegramStatus({ data, tz }: Readonly<{ data: TelegramSettings; tz: string }>) {
  return (
    <section className="block">
      <p>
        <TelegramBadge data={data} /> · Token: {data.token_source}
        {data.hint ? ` (${data.hint})` : ''} · Último teste: {data.last_test}
      </p>
      {data.digest && (
        <p>
          Último digest: {formatDateTime(data.digest.created_at, tz)} · {data.digest.status}
          {data.digest.error && (
            <>
              <br />
              <small>{data.digest.error}</small>
            </>
          )}
        </p>
      )}
    </section>
  );
}

function useTelegramSettings() {
  const [data, setData] = useState<TelegramSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [enabled, setEnabled] = useState(false);
  const [chatId, setChatId] = useState('');
  const [token, setToken] = useState('');
  const [hour, setHour] = useState('8');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const apply = useCallback((response: TelegramSettings) => {
    setData(response);
    setEnabled(response.enabled);
    setChatId(response.chat_id);
    setHour(String(response.hour));
    if (response.message) setMessage(response.message);
  }, []);

  const load = useCallback(async () => {
    const response = await api<TelegramSettings>('/api/settings/telegram');
    apply(response);
  }, [apply]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api<TelegramSettings>('/api/settings/telegram')
      .then((response) => {
        if (!cancelled) apply(response);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : 'Erro ao carregar.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [apply]);

  const run = async (action: () => Promise<TelegramSettings>, fallbackError: string) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const response = await action();
      apply(response);
      if (response.message) setMessage(response.message);
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : fallbackError);
      await load().catch(() => undefined);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const save = (event: FormEvent) => {
    event.preventDefault();
    void run(
      () =>
        api<TelegramSettings>('/api/settings/telegram', {
          method: 'PUT',
          json: { enabled, chat_id: chatId, token, hour: Number(hour) },
        }),
      'Não foi possível salvar a configuração.',
    ).then((ok) => {
      if (ok) setToken('');
    });
  };

  const runSimple = (action: () => Promise<TelegramSettings>, fallbackError: string) => {
    void run(action, fallbackError);
  };

  return {
    data,
    loading,
    enabled,
    setEnabled,
    chatId,
    setChatId,
    token,
    setToken,
    hour,
    setHour,
    busy,
    error,
    message,
    save,
    test: () => {
      runSimple(
        () => api<TelegramSettings>('/api/settings/telegram/test', { method: 'POST', json: {} }),
        'Não foi possível enviar o teste.',
      );
    },
    disable: () => {
      runSimple(
        () =>
          api<TelegramSettings>('/api/settings/telegram/disable', {
            method: 'POST',
            json: {},
          }),
        'Não foi possível desativar.',
      );
    },
    removeToken: () => {
      runSimple(
        () =>
          api<TelegramSettings>('/api/settings/telegram/token', {
            method: 'DELETE',
          }),
        'Não foi possível remover o token.',
      );
    },
  };
}

export function TelegramPage() {
  const { session } = useSession();
  const tz = session?.tz ?? 'America/Sao_Paulo';
  const settings = useTelegramSettings();
  const { data } = settings;

  if (settings.loading && !data) return <p className="empty">Carregando…</p>;

  return (
    <>
      <div className="page-head">
        <div className="head-row">
          <h1>Bot do Telegram</h1>
          <Link className="link" to="/status">
            status
          </Link>
        </div>
      </div>
      {settings.message && <output className="notice">{settings.message}</output>}
      {settings.error && (
        <p className="warn" role="alert">
          {settings.error}
        </p>
      )}
      {data?.env_disabled && (
        <p className="warn">
          Envio desabilitado pelo ambiente (<code>DIGEST_ENABLED=false</code>).
        </p>
      )}
      {data && <TelegramStatus data={data} tz={tz} />}

      <form className="block form-grid" onSubmit={settings.save}>
        <label className="field-wide">
          <input
            disabled={settings.busy}
            type="checkbox"
            checked={settings.enabled}
            onChange={(event) => {
              settings.setEnabled(event.target.checked);
            }}
          />{' '}
          Ativar envio pelo Telegram
        </label>

        <label className="field-wide">
          Token do bot{' '}
          <input
            className="form-control"
            disabled={settings.busy}
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={settings.token}
            onChange={(event) => {
              settings.setToken(event.target.value);
            }}
            placeholder={data?.hint ? `•••••••• ${data.hint}` : '123456789:AA...'}
          />
          <small>Crie um bot com @BotFather. O token é cifrado no banco e nunca é exibido.</small>
        </label>

        <label className="field-wide">
          Chat ID{' '}
          <input
            className="form-control"
            disabled={settings.busy}
            value={settings.chatId}
            onChange={(event) => {
              settings.setChatId(event.target.value);
            }}
            placeholder="-1001234567890"
          />
          <small>
            Envie <code>/start</code> para o bot e informe o chat id numérico ou @canal.
          </small>
        </label>

        <label>
          Horário do digest{' '}
          <select
            disabled={settings.busy}
            value={settings.hour}
            onChange={(event) => {
              settings.setHour(event.target.value);
            }}
          >
            {Array.from({ length: 24 }, (_, index) => index).map((value) => (
              <option key={value} value={value}>
                {String(value).padStart(2, '0')}:00
              </option>
            ))}
          </select>
        </label>

        <div className="filter-actions field-wide">
          <button className="btn yes" type="submit" disabled={settings.busy}>
            Salvar
          </button>
          <button
            className="btn ghost"
            type="button"
            disabled={settings.busy}
            onClick={settings.test}
          >
            Enviar teste
          </button>
        </div>
      </form>

      <section className="block">
        <button
          className="btn no"
          type="button"
          disabled={settings.busy}
          onClick={settings.disable}
        >
          Desativar envio
        </button>{' '}
        <button
          className="btn ghost"
          type="button"
          disabled={settings.busy}
          onClick={settings.removeToken}
        >
          Remover token
        </button>
        <p className="bulk-hint">
          Desativar mantém o token salvo; remover token apaga o segredo do banco.
        </p>
      </section>
    </>
  );
}
