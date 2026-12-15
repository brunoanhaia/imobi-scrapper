import { useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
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
  if (!session.authenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return <Layout healthBanner={healthBanner} setHealthBanner={setHealthBanner} />;
}

export function App() {
  return (
    <BrowserRouter>
      <SessionProvider>
        <ToastProvider>
          <OfflineProvider>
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
                <Route path="/status" element={<StatusPage />} />
                <Route path="/configuracoes/telegram" element={<TelegramPage />} />
                <Route path="/backup" element={<BackupPage />} />
                <Route path="*" element={<Navigate to="/novos" replace />} />
              </Route>
            </Routes>
          </OfflineProvider>
        </ToastProvider>
      </SessionProvider>
    </BrowserRouter>
  );
}
