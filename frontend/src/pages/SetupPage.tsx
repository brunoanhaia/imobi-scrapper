import { useState, type FormEvent } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { api, ApiError } from '../api';
import { useSession } from '../state';

function setupErrorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return 'Não foi possível concluir a configuração.';
}

export function SetupPage() {
  const { session, refresh, loading, markConfigured } = useSession();
  const navigate = useNavigate();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [token, setToken] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!loading && session?.configured) {
    return <Navigate to="/login" replace />;
  }

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api('/api/setup', {
        method: 'POST',
        json: { username, password, confirmation, token },
      });
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 409)) {
        setError(setupErrorMessage(err));
        setBusy(false);
        return;
      }
    }
    markConfigured();
    void refresh().catch(() => undefined);
    // eslint-disable-next-line @typescript-eslint/no-floating-promises -- SPA navigation result can be ignored
    navigate('/login', { replace: true });
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submit();
  };

  return (
    <>
      <header className="topbar">
        <span className="brand">Imóveis Rio Claro</span>
      </header>
      <main className="page">
        <div className="login">
          <h1>Configuração inicial</h1>
          <p>
            Crie a conta de administrador. Este formulário fica disponível apenas até a primeira
            conta ser criada.
          </p>
          <form onSubmit={handleSubmit} autoComplete="off">
            <label>
              Usuário{' '}
              <input
                name="username"
                required
                minLength={3}
                maxLength={64}
                pattern="[A-Za-z0-9_.\-]+"
                value={username}
                onChange={(event) => {
                  setUsername(event.target.value);
                }}
              />
            </label>
            <label>
              Senha{' '}
              <input
                name="password"
                type="password"
                required
                minLength={session?.min_password ?? 12}
                autoComplete="new-password"
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value);
                }}
              />
            </label>
            <label>
              Confirme a senha{' '}
              <input
                name="confirmation"
                type="password"
                required
                minLength={session?.min_password ?? 12}
                autoComplete="new-password"
                value={confirmation}
                onChange={(event) => {
                  setConfirmation(event.target.value);
                }}
              />
            </label>
            <label>
              Token de configuração{' '}
              <input
                name="token"
                type="password"
                required
                autoComplete="off"
                spellCheck={false}
                value={token}
                onChange={(event) => {
                  setToken(event.target.value);
                }}
              />
            </label>
            <p className="bulk-hint">
              O token fica em <code>/app/data/setup_token</code> no volume de estado. No container:{' '}
              <code>docker compose exec app cat /app/data/setup_token</code>.
            </p>
            {error && (
              <p className="warn" role="alert">
                {error}
              </p>
            )}
            <button className="btn yes" type="submit" disabled={busy}>
              Criar administrador
            </button>
          </form>
        </div>
      </main>
    </>
  );
}
