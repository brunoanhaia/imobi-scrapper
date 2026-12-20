import { useState, type ReactNode } from 'react';
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { Layout } from './components/Layout';
import { BackupPage } from './pages/BackupPage';
import { DeckPage } from './pages/DeckPage';
import { DetailPage } from './pages/DetailPage';
import { ListPage } from './pages/ListPage';
import { LoginPage } from './pages/LoginPage';
import { SetupPage } from './pages/SetupPage';
import { StatusPage } from './pages/StatusPage';
import { TelegramPage } from './pages/TelegramPage';
import { OfflineProvider, SessionProvider, ToastProvider, useSession } from './state';

function ProtectedRoutes() {
  const { session, loading } = useSession();
  const location = useLocation();
  const [healthBanner, setHealthBanner] = useState('');

  if (loading) {
    return <p className="empty">Carregando…</p>;
  }
  if (!session) {
    return <Navigate to="/login" replace />;
  }
  if (!session.configured) {
    return <Navigate to="/setup" replace />;
  }
  if (session.require_login && !session.authenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return (
    <OfflineProvider>
      <Layout healthBanner={healthBanner} setHealthBanner={setHealthBanner} />
    </OfflineProvider>
  );
}

function AdminOnly({ children }: Readonly<{ children: ReactNode }>) {
  const { session, loading } = useSession();
  if (loading) {
    return <p className="empty">Carregando…</p>;
  }
  if (!session?.authenticated) {
    return (
      <div className="login">
        <h1>Acesso administrativo</h1>
        <p>Entre na página administrativa para acessar esta área.</p>
        <p>
          <a className="btn yes" href="/admin/login">
            Entrar no admin
          </a>
        </p>
        <Link className="link-button" to="/novos">
          Voltar para os imóveis
        </Link>
      </div>
    );
  }
  return <>{children}</>;
}

export function App() {
  return (
    <BrowserRouter>
      <SessionProvider>
        <ToastProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/setup" element={<SetupPage />} />
            <Route element={<ProtectedRoutes />}>
              <Route index element={<Navigate to="/novos" replace />} />
              <Route path="/novos" element={<ListPage key="novos" mode="novos" />} />
              <Route
                path="/interessados"
                element={<ListPage key="yes" mode="yes" />}
              />
              <Route path="/talvez" element={<ListPage key="maybe" mode="maybe" />} />
              <Route
                path="/descartados"
                element={<ListPage key="no" mode="no" />}
              />
              <Route path="/deck" element={<DeckPage />} />
              <Route path="/imovel/:id" element={<DetailPage />} />
              <Route
                path="/status"
                element={
                  <AdminOnly>
                    <StatusPage />
                  </AdminOnly>
                }
              />
              <Route
                path="/configuracoes/telegram"
                element={
                  <AdminOnly>
                    <TelegramPage />
                  </AdminOnly>
                }
              />
              <Route
                path="/backup"
                element={
                  <AdminOnly>
                    <BackupPage />
                  </AdminOnly>
                }
              />
              <Route path="*" element={<Navigate to="/novos" replace />} />
            </Route>
          </Routes>
        </ToastProvider>
      </SessionProvider>
    </BrowserRouter>
  );
}
