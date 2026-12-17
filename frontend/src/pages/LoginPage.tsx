import { useState, type FormEvent } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { ApiError } from '../api';
import { useSession } from '../state';

export function LoginPage() {
  const { session, login, loading } = useSession();
  const location = useLocation();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!loading && session && !session.configured) {
    return <Navigate to="/setup" replace />;
  }
  if (!loading && session?.authenticated) {
    const from = location.state?.from;
    const target =
      from?.pathname && from.pathname !== '/login'
        ? { pathname: from.pathname, search: from.search, hash: from.hash }
        : '/novos';
    return <Navigate to={target} replace />;
  }

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível entrar.');
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submit();
  };

  return (
    <>
      <header className="topbar">
        <Link className="brand" to="/novos">
          Imóveis Rio Claro{' '}
          <small className="brand-version">v{session?.version ?? ''}</small>
        </Link>
      </header>
      <main className="page">
        <div className="login">
          <h1>Entrar</h1>
          <form onSubmit={handleSubmit}>
            <label>
              Usuário
              <input
                name="username"
                autoComplete="username"
                required
                value={username}
                onChange={(event) => {
                  setUsername(event.target.value);
                }}
              />
            </label>
            <label>
              Senha
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value);
                }}
              />
            </label>
            {error && (
              <p className="warn" role="alert">
                {error}
              </p>
            )}
            <button className="btn yes" type="submit" disabled={busy}>
              Entrar
            </button>
          </form>
        </div>
      </main>
    </>
  );
}
