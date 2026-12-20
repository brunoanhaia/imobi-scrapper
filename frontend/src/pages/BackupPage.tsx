import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError, downloadFile } from '../api';
import { formatBytes, formatDateTime } from '../format';
import { useSession } from '../state';
import type { BackupInfo, SafetyDump } from '../types';
import type { Callback } from '../callbacks';

function SafetyItem({
  item,
  tz,
  onRestored,
}: Readonly<{
  item: SafetyDump;
  tz: string;
  onRestored: () => Promise<void>;
}>) {
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const restore = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/api/backup/safety/${encodeURIComponent(item.name)}/restore`, {
        method: 'POST',
        json: { password, confirmation },
      });
      setPassword('');
      setConfirmation('');
      await onRestored();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível restaurar.');
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void restore();
  };

  return (
    <li>
      <a href={`/api/backup/safety/${encodeURIComponent(item.name)}`}>{item.name}</a>
      {' — '}
      {formatDateTime(item.when, tz)} — {formatBytes(item.size)}
      <details className="restore-safety">
        <summary>Restaurar este dump</summary>
        <form onSubmit={handleSubmit}>
          <label>
            Senha do admin{' '}
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => {
                setPassword(event.target.value);
              }}
            />
          </label>
          <label>
            Digite RESTAURAR{' '}
            <input
              type="text"
              autoComplete="off"
              required
              value={confirmation}
              onChange={(event) => {
                setConfirmation(event.target.value);
              }}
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

function useBackupInfo() {
  const [info, setInfo] = useState<BackupInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const response = await api<BackupInfo>('/api/backup');
    setInfo(response);
  }, []);

  useEffect(() => {
    let cancelled = false;
    api<BackupInfo>('/api/backup')
      .then((response) => {
        if (!cancelled) setInfo(response);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Backup indisponível.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { info, loading, error, setError, load };
}

function BackupRestoreForm({
  maxMb,
  busy,
  onRestore,
}: Readonly<{
  maxMb: number;
  busy: boolean;
  onRestore: Callback<[File, string, string], Promise<boolean>>;
}>) {
  const [file, setFile] = useState<File | null>(null);
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const fileRef = useRef<HTMLInputElement | null>(null);

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    void onRestore(file, password, confirmation).then((ok) => {
      if (!ok) return;
      setPassword('');
      setConfirmation('');
      setFile(null);
      if (fileRef.current) fileRef.current.value = '';
    });
  };

  return (
    <form onSubmit={handleSubmit}>
      <label>
        Arquivo .dump (máximo {maxMb} MB)
        <input
          ref={fileRef}
          type="file"
          accept=".dump,application/octet-stream"
          required
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null);
          }}
        />
      </label>
      <label>
        Senha do admin{' '}
        <input
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
          }}
        />
      </label>
      <label>
        Digite RESTAURAR para confirmar{' '}
        <input
          type="text"
          autoComplete="off"
          required
          value={confirmation}
          onChange={(event) => {
            setConfirmation(event.target.value);
          }}
        />
      </label>
      <div className="backup-actions">
        <button className="btn no" type="submit" disabled={busy}>
          {busy ? 'Processando…' : 'Restaurar'}
        </button>
      </div>
    </form>
  );
}

export function BackupPage() {
  const { session, refresh } = useSession();
  const tz = session?.tz ?? 'America/Sao_Paulo';
  const backup = useBackupInfo();
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState<string | null>(null);

  const download = async () => {
    setBusy(true);
    backup.setError(null);
    try {
      await downloadFile('/api/backup/download', 'imovel.dump');
    } catch (err) {
      backup.setError(err instanceof ApiError ? err.message : 'Não foi possível baixar o backup.');
    } finally {
      setBusy(false);
    }
  };

  const restore = async (
    file: File,
    password: string,
    confirmation: string,
  ): Promise<boolean> => {
    setBusy(true);
    backup.setError(null);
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
      await refresh().catch(() => undefined);
      await backup.load().catch(() => undefined);
      return true;
    } catch (err) {
      backup.setError(err instanceof ApiError ? err.message : 'Não foi possível restaurar.');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const handleRestored = async () => {
    setOk('Backup restaurado com sucesso.');
    backup.setError(null);
    await refresh().catch(() => undefined);
    await backup.load().catch(() => undefined);
  };

  const info = backup.info;

  return (
    <section className="backup">
      <h1>Backup</h1>
      <p>
        O backup baixa um arquivo <code>.dump</code> para o seu computador. Guarde-o em um lugar
        seguro: ele contém todos os anúncios e a sua triagem.
      </p>
      <div className="backup-actions">
        <button
          type="button"
          className="btn yes"
          disabled={busy}
          onClick={() => {
            void download();
          }}
        >
          Baixar backup agora
        </button>
      </div>

      <h2>Restaurar backup</h2>
      <p className="warn">
        A restauração substitui todos os dados atuais pelos dados do arquivo enviado. Um safety
        dump do estado atual é criado automaticamente antes da restauração.
      </p>
      <BackupRestoreForm maxMb={info?.max_mb ?? 512} busy={busy} onRestore={restore} />

      {backup.error && (
        <p className="warn" role="alert">
          {backup.error}
        </p>
      )}
      {ok && <output className="ok">{ok}</output>}
      {backup.loading && !info && <p className="empty">Carregando…</p>}

      {info && info.safety.length > 0 && (
        <>
          <h2>Safety dumps</h2>
          <p>
            Os {info.safety.length} estados anteriores à última restauração, disponíveis para
            download.
          </p>
          <ul className="backup-list">
            {info.safety.map((item) => (
              <SafetyItem key={item.name} item={item} tz={tz} onRestored={handleRestored} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
