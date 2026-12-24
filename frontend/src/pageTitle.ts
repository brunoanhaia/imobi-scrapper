const PAGE_TITLES: Record<string, string> = {
  '/novos': 'Novos',
  '/interessados': 'Interessados',
  '/talvez': 'Talvez',
  '/descartados': 'Descartados',
  '/deck': 'Deck',
  '/backup': 'Backup',
  '/status': 'Status',
  '/configuracoes/telegram': 'Telegram',
  '/login': 'Entrar',
  '/setup': 'Configuração',
};

export function appName(city?: string | null): string {
  const trimmed = city?.trim();
  return trimmed ? `Imóveis ${trimmed}` : 'Imóveis';
}

export function pageTitle(pathname: string, city?: string | null): string {
  const page = PAGE_TITLES[pathname] ?? (pathname.startsWith('/imovel/') ? 'Imóvel' : null);
  const app = appName(city);
  return page ? `${page} · ${app}` : app;
}
