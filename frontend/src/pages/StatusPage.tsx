import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError } from '../api';
import { formatDateTime } from '../format';
import { useSession, useToast } from '../state';
import type { StatusResponse } from '../types';

export function StatusPage() {
  const { session } = useSession();
  const { showToast } = useToast();
  const [data, setData] = useState<StatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [clearing, setClearing] = useState(false);
  const tz = session?.tz ?? 'America/Sao_Paulo';

  const load = useCallback(async () => {
    const response = await api<StatusResponse>('/api/status');
    setData(response);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api<StatusResponse>('/api/status')
      .then((response) => {
        if (!cancelled) setData(response);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          showToast(err instanceof ApiError ? err.message : 'Não foi possível carregar o status.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [showToast]);

  const clearMisses = async () => {
    setClearing(true);
    try {
      const { ok } = await api<{ ok: boolean }>('/api/images/clear-misses', { method: 'POST', json: {} });
      showToast(ok ? 'Falhas de imagem limpas' : 'Não foi possível limpar todas as falhas de imagem.');
      await load().catch(() => undefined);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível limpar.');
    } finally {
      setClearing(false);
    }
  };

  const stats = data?.image_stats ?? {};
  const hasStats = Object.keys(stats).length > 0;

  return (
    <>
      <div className="page-head">
        <div className="head-row">
          <h1>Status</h1>
          <Link className="link" to="/configuracoes/telegram">
            Telegram
          </Link>
        </div>
      </div>

      {data?.banner && (
        <p className="warn" role="alert">
          {data.banner}
        </p>
      )}

      <section className="block">
        <h2>Fontes</h2>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Fonte</th>
                <th>Status</th>
                <th>Última coleta</th>
                <th>Kept</th>
                <th>Falhas</th>
              </tr>
            </thead>
            <tbody>
              {(data?.sources ?? []).map((row) => (
                <tr key={row.id}>
                  <td>
                    {row.name} <small>{row.id}</small>
                  </td>
                  <td>
                    {!row.enabled ? (
                      <span className="badge">desligada</span>
                    ) : row.verdict === 'ok' ? (
                      <span className="badge ok">ok</span>
                    ) : row.verdict === 'missing' ? (
                      <span className="badge bad">sem run</span>
                    ) : (
                      <span className="badge bad">{row.verdict}</span>
                    )}
                  </td>
                  <td>
                    {formatDateTime(row.last_run_at, tz)}
                    {row.age_hours !== null && ` (${row.age_hours} h)`}
                  </td>
                  <td>{row.kept}</td>
                  <td>{row.failed_requests}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {(data?.sources ?? [])
            .filter((row) => row.error)
            .map((row) => (
              <p key={`${row.id}-error`} className="warn">
                <small>
                  {row.id}: {row.error}
                </small>
              </p>
            ))}
        </div>
        {loading && !data && <p className="empty">Carregando…</p>}
      </section>

      <section className="block">
        <h2>Imagens</h2>
        {hasStats ? (
          <>
            <p>
              cache {String(stats.cache_mb ?? 0)} MB · {String(stats.misses ?? 0)} falhas em cache ·
              sucessos {String(stats.success ?? 0)} · falhas {String(stats.failure ?? 0)} ·
              rejeitadas {String(stats.rejected ?? 0)}
            </p>
            <button type="button" className="btn ghost" disabled={clearing} onClick={clearMisses}>
              Limpar falhas de imagem
            </button>
          </>
        ) : (
          <p>Proxy de imagens indisponível.</p>
        )}
      </section>

      <section className="block">
        <h2>Digest</h2>
        {data?.digest ? (
          <p>
            Último: {formatDateTime(data.digest.created_at, tz)} · {data.digest.channel} ·{' '}
            {data.digest.status}
            {data.digest.error && (
              <>
                <br />
                <small>{data.digest.error}</small>
              </>
            )}
          </p>
        ) : (
          <p>Nenhum digest executado ainda.</p>
        )}
        <Link className="btn ghost" to="/configuracoes/telegram">
          Configurar Telegram
        </Link>
      </section>
    </>
  );
}
