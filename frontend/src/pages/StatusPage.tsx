import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError } from '../api';
import { formatDateTime } from '../format';
import { useSession, useToast } from '../state';
import type { DigestInfo, ImageStats, SourceHealth, StatusResponse } from '../types';

function SourceBadge({ row }: Readonly<{ row: SourceHealth }>) {
  if (!row.enabled) return <span className="badge">desligada</span>;
  if (row.verdict === 'ok') return <span className="badge ok">ok</span>;
  if (row.verdict === 'missing') return <span className="badge bad">sem run</span>;
  return <span className="badge bad">{row.verdict}</span>;
}

function SourcesSection({ sources, tz }: Readonly<{ sources: SourceHealth[]; tz: string }>) {
  const withErrors = sources.filter((row) => row.error);
  return (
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
            {sources.map((row) => (
              <tr key={row.id}>
                <td>
                  {row.name} <small>{row.id}</small>
                </td>
                <td>
                  <SourceBadge row={row} />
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
        {withErrors.map((row) => (
          <p key={`${row.id}-error`} className="warn">
            <small>
              {row.id}: {row.error}
            </small>
          </p>
        ))}
      </div>
    </section>
  );
}

interface ImagesSectionProps {
  stats: ImageStats;
  clearing: boolean;
  onClear: () => void;
}

function ImagesSection({ stats, clearing, onClear }: Readonly<ImagesSectionProps>) {
  const hasStats = Object.keys(stats).length > 0;
  return (
    <section className="block">
      <h2>Imagens</h2>
      {hasStats ? (
        <>
          <p>
            cache {String(stats.cache_mb ?? 0)} MB · {String(stats.misses ?? 0)} falhas em cache ·
            sucessos {String(stats.success ?? 0)} · falhas {String(stats.failure ?? 0)} · rejeitadas{' '}
            {String(stats.rejected ?? 0)}
          </p>
          {stats.last_error && <p className="status-note">Último erro: {stats.last_error}</p>}
          <button type="button" className="btn ghost" disabled={clearing} onClick={onClear}>
            Limpar falhas de imagem
          </button>
        </>
      ) : (
        <p>Proxy de imagens indisponível.</p>
      )}
    </section>
  );
}

function DigestSection({ digest, tz }: Readonly<{ digest: DigestInfo | null; tz: string }>) {
  return (
    <section className="block">
      <h2>Digest</h2>
      {digest ? (
        <p>
          Último: {formatDateTime(digest.created_at, tz)} · {digest.channel} · {digest.status}
          {digest.error && (
            <>
              <br />
              <small>{digest.error}</small>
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
  );
}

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
    api<StatusResponse>('/api/status')
      .then((response) => {
        if (!cancelled) setData(response);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        showToast(err instanceof ApiError ? err.message : 'Não foi possível carregar o status.');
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
      const { ok } = await api<{ ok: boolean }>('/api/images/clear-misses', {
        method: 'POST',
        json: {},
      });
      showToast(
        ok ? 'Falhas de imagem limpas' : 'Não foi possível limpar todas as falhas de imagem.',
      );
      await load().catch(() => undefined);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível limpar.');
    } finally {
      setClearing(false);
    }
  };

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
      <SourcesSection sources={data?.sources ?? []} tz={tz} />
      {loading && !data && <p className="empty">Carregando…</p>}
      <ImagesSection
        stats={data?.image_stats ?? {}}
        clearing={clearing}
        onClear={() => {
          void clearMisses();
        }}
      />
      <DigestSection digest={data?.digest ?? null} tz={tz} />
    </>
  );
}
