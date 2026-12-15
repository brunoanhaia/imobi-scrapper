import { Link, NavLink, Outlet, useLocation, useNavigate, useOutletContext } from 'react-router-dom';
import { useOfflineQueue, useSession } from '../state';
import { Icon } from './Icon';

const TABS = [
  { to: '/novos', label: 'Novos', icon: 'list', modes: ['novos', 'deck'] },
  { to: '/interessados', label: 'Interessados', icon: 'yes', modes: ['yes'] },
  { to: '/talvez', label: 'Talvez', icon: 'maybe', modes: ['maybe'] },
  { to: '/descartados', label: 'Descartados', icon: 'no', modes: ['no'] },
];

const MODE_BY_PATH: Record<string, string> = {
  '/novos': 'novos',
  '/deck': 'deck',
  '/interessados': 'yes',
  '/talvez': 'maybe',
  '/descartados': 'no',
};

export interface LayoutContext {
  setHealthBanner: (value: string) => void;
}

export function useLayoutContext(): LayoutContext {
  return useOutletContext<LayoutContext>();
}

export function carryQuery(search: string): string {
  const params = new URLSearchParams(search);
  for (const key of ['page', 'cursor', 'before']) params.delete(key);
  const value = params.toString();
  return value ? `?${value}` : '';
}

export function Layout({
  healthBanner,
  setHealthBanner,
}: {
  healthBanner: string;
  setHealthBanner: (value: string) => void;
}) {
  const { session, logout } = useSession();
  const { online } = useOfflineQueue();
  const location = useLocation();
  const navigate = useNavigate();
  const carried = carryQuery(location.search);
  const mode = MODE_BY_PATH[location.pathname];

  return (
    <>
      <header className="topbar">
        <Link className="brand" to="/novos">
          Imóveis Rio Claro <small className="brand-version">v{session?.version}</small>
        </Link>
        <Link className="link" to="/status">
          status
        </Link>
        <Link className="link" to="/configuracoes/telegram">
          telegram
        </Link>
        {session?.backup_enabled && (
          <Link className="link" to="/backup">
            backup
          </Link>
        )}
        <form
          className="logout-form"
          onSubmit={(event) => {
            event.preventDefault();
            logout()
              .then(() => navigate('/login'))
              .catch(() => undefined);
          }}
        >
          <button type="submit" className="link">
            sair
          </button>
        </form>
      </header>

      <p id="offline-banner" className="offline-banner" hidden={online}>
        Sem conexão — as decisões ficam guardadas e são enviadas quando a rede voltar.
      </p>

      {healthBanner && (
        <p className="warn health-banner" role="alert">
          {healthBanner} <Link to="/status">ver status</Link>
        </p>
      )}

      <main className="page">
        <Outlet context={{ setHealthBanner } satisfies LayoutContext} />
      </main>

      <nav className="tabbar" aria-label="Navegação principal">
        {TABS.map((tab) => (
          <NavLink
            key={tab.to}
            to={`${tab.to}${carried}`}
            className={`tabbar-link${mode && tab.modes.includes(mode) ? ' active' : ''}`}
            aria-current={mode && tab.modes.includes(mode) ? 'page' : undefined}
          >
            <Icon name={tab.icon} /> {tab.label}
          </NavLink>
        ))}
      </nav>
    </>
  );
}
