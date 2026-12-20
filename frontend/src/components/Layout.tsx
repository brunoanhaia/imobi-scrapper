import { Link, NavLink, Outlet, useLocation, useOutletContext } from 'react-router-dom';
import { useOfflineQueue, useSession, useToast } from '../state';
import { Icon } from './Icon';
import type { Callback } from '../callbacks';

const TABS = [
  { to: '/novos', label: 'Novos', icon: 'list', modes: ['novos', 'deck'] },
  { to: '/interessados', label: 'Interessados', icon: 'yes', modes: ['yes'] },
  { to: '/talvez', label: 'Talvez', icon: 'maybe', modes: ['maybe'] },
  { to: '/descartados', label: 'Descartados', icon: 'no', modes: ['no'] },
];

function modeForPath(path: string): string | undefined {
  if (path === '/novos') return 'novos';
  if (path === '/deck') return 'deck';
  if (path === '/interessados') return 'yes';
  if (path === '/talvez') return 'maybe';
  if (path === '/descartados') return 'no';
  return undefined;
}

export interface LayoutContext {
  setHealthBanner: Callback<[string]>;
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

interface LayoutProps {
  healthBanner: string;
  setHealthBanner: Callback<[string]>;
}

export function Layout({ healthBanner, setHealthBanner }: Readonly<LayoutProps>) {
  const { showToast } = useToast();
  const { session, logout } = useSession();
  const { online } = useOfflineQueue();
  const location = useLocation();
  const carried = carryQuery(location.search);
  const mode = modeForPath(location.pathname);

  const handleLogout = () => {
    void logout().catch(() => {
      showToast('Não foi possível sair. Tente novamente.');
    });
  };

  return (
    <>
      <header className="topbar">
        <Link className="brand" to="/novos">
          Imóveis Rio Claro <small className="brand-version">v{session?.version}</small>
        </Link>
        {session?.authenticated ? (
          <>
            <Link className="link" to="/status">
              status
            </Link>
            <Link className="link" to="/configuracoes/telegram">
              telegram
            </Link>
            {session.backup_enabled && (
              <Link className="link" to="/backup">
                backup
              </Link>
            )}
            <form
              className="logout-form"
              onSubmit={(event) => {
                event.preventDefault();
                handleLogout();
              }}
            >
              <button type="submit" className="link">
                sair
              </button>
            </form>
          </>
        ) : (
          <a className="link" href="/admin/login">
            admin
          </a>
        )}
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
        {TABS.map((tab) => {
          const active = mode !== undefined && tab.modes.includes(mode);
          return (
            <NavLink
              key={tab.to}
              to={`${tab.to}${carried}`}
              className={`tabbar-link${active ? ' active' : ''}`}
              aria-current={active ? 'page' : undefined}
            >
              <Icon name={tab.icon} /> {tab.label}
            </NavLink>
          );
        })}
      </nav>
    </>
  );
}
