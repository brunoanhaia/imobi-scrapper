import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError, downloadFile } from '../api';
import { formatBytes, formatDateTime } from '../format';
import { useSession } from '../state';
import type { BackupInfo, SafetyDump } from '../types';

function SafetyItem({
  item,
  tz,
  onRestored,
}: {
  item: SafetyDump;
  tz: string;
  onRestored: () => void;
}) {
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const restore = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(`/api/backup/safety/${encodeURIComponent(item.name)}/restore`, {
        method: 'POST',
        json: { password, confirmation },
      });
      setPassword('');
      setConfirmation('');
      onRestored();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível restaurar.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <li>
      <a href={`/api/backup/safety/${encodeURIComponent(item.name)}`}>{item.name}</a>
      {' — '}
      {formatDateTime(item.when, tz)} — {formatBytes(item.size)}
      <details className="restore-safety">
        <summary>Restaurar este dump</summary>
        <form onSubmit={restore}>
          <label>
            Senha do admin
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          <label>
            Digite RESTAURAR
            <input
              type="text"
              autoComplete="off"
              required
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
            />
          </label>
          {error && (
            <p className="warn" role="alert">
              {error}
            </p>
          )}
          <button className="btn no" type="submit" disabled={busy}>
            {busy ? 'Processando…' : 'Restaurar safety dump'}
          </button>
        </form>
      </details>
    </li>
  );
}

export function BackupPage() {
  const { session } = useSession();
  const tz = session?.tz ?? 'America/Sao_Paulo';
  const [info, setInfo] = useState<BackupInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    const response = await api<BackupInfo>('/api/backup');
    setInfo(response);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api<BackupInfo>('/api/backup')
      .then((response) => {
        if (!cancelled) setInfo(response);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : 'Backup indisponível.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const download = async () => {
    setBusy(true);
    setError(null);
    try {
      await downloadFile('/api/backup/download', 'imovel.dump');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível baixar o backup.');
    } finally {
      setBusy(false);
    }
  };

  const restore = async (event: FormEvent) => {
    event.preventDefault();
    if (!file) {
      setError('Selecione um arquivo .dump.');
      return;
    }
    setBusy(true);
    setError(null);
    setOk(null);
    const form = new FormData();
    form.append('file', file);
    form.append('password', password);
    form.append('confirmation', confirmation);
    try {
      const response = await api<{ message: string }>('/api/backup/restore', {
        method: 'POST',
        form,
      });
      setOk(response.message);
      setPassword('');
      setConfirmation('');
      setFile(null);
      if (fileRef.current) fileRef.current.value = '';
      load().catch(() => undefined);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível restaurar.');
    } finally {
      setBusy(false);
    }
  };

  const onRestored = () => {
    setOk('Backup restaurado com sucesso.');
    setError(null);
    load().catch(() => undefined);
  };

  return (
    <section className="backup">
      <h1>Backup</h1>
      <p>
        O backup baixa um arquivo <code>.dump</code> para o seu computador. Guarde-o em um lugar
        seguro: ele contém todos os anúncios e a sua triagem.
      </p>
      <div className="backup-actions">
        <button type="button" className="btn yes" disabled={busy} onClick={download}>
          Baixar backup agora
        </button>
      </div>

      <h2>Restaurar backup</h2>
      <p className="warn">
        A restauração substitui todos os dados atuais pelos dados do arquivo enviado. Um safety
        dump do estado atual é criado automaticamente antes da restauração.
      </p>
      <form onSubmit={restore}>
        <label>
          Arquivo .dump (máximo {info?.max_mb ?? 512} MB)
          <input
            ref={fileRef}
            type="file"
            accept=".dump,application/octet-stream"
            required
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </label>
        <label>
          Senha do admin
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <label>
          Digite RESTAURAR para confirmar
          <input
            type="text"
            autoComplete="off"
            required
            value={confirmation}
            onChange={(event) => setConfirmation(event.target.value)}
          />
        </label>
        <div className="backup-actions">
          <button className="btn no" type="submit" disabled={busy}>
            {busy ? 'Processando…' : 'Restaurar'}
          </button>
        </div>
      </form>

      {error && (
        <p className="warn" role="alert">
          {error}
        </p>
      )}
      {ok && <output className="ok">{ok}</output>}

      {loading && !info && <p className="empty">Carregando…</p>}

      {info && info.safety.length > 0 && (
        <>
          <h2>Safety dumps</h2>
          <p>
            Os {info.safety.length} estados anteriores à última restauração, disponíveis para
            download.
          </p>
          <ul className="backup-list">
            {info.safety.map((item) => (
              <SafetyItem key={item.name} item={item} tz={tz} onRestored={onRestored} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
