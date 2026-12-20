import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Link as MuiLink,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';
import { api, ApiError } from '../api';
import { formatDateTime } from '../format';
import { useSession, useToast } from '../state';
import type { DigestInfo, ImageStats, SourceHealth, StatusResponse } from '../types';
import { sectionPaperSx } from '../ui';

function SourceChip({ row }: Readonly<{ row: SourceHealth }>) {
  if (!row.enabled) return <Chip size="small" label="desligada" />;
  if (row.verdict === 'ok') return <Chip size="small" label="ok" color="success" />;
  if (row.verdict === 'missing') return <Chip size="small" label="sem run" color="error" />;
  return <Chip size="small" label={row.verdict} color="error" />;
}

function SourcesSection({ sources, tz }: Readonly<{ sources: SourceHealth[]; tz: string }>) {
  const withErrors = sources.filter((row) => row.error);
  return (
    <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
      <Typography variant="h2" component="h2" sx={{ mb: 1 }}>
        Fontes
      </Typography>
      <Stack spacing={1} sx={{ display: { xs: 'flex', sm: 'none' } }}>
        {sources.map((row) => (
          <Box
            key={row.id}
            sx={{ p: 1.25, border: 1, borderColor: 'divider', borderRadius: '10px' }}
          >
            <Stack direction="row" spacing={1} sx={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <Box sx={{ minWidth: 0 }}>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                  {row.name}
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  {row.id}
                </Typography>
              </Box>
              <SourceChip row={row} />
            </Stack>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>
              Última coleta: {formatDateTime(row.last_run_at, tz)}
              {row.age_hours !== null && ` (${row.age_hours} h)`}
            </Typography>
            <Typography variant="body2" color="text.secondary">
              Kept: {row.kept} · Falhas: {row.failed_requests}
            </Typography>
          </Box>
        ))}
      </Stack>
      <TableContainer sx={{ display: { xs: 'none', sm: 'block' } }}>
        <Table size="small" sx={{ minWidth: 520 }}>
          <TableHead>
            <TableRow>
              <TableCell>Fonte</TableCell>
              <TableCell>Status</TableCell>
              <TableCell>Última coleta</TableCell>
              <TableCell>Kept</TableCell>
              <TableCell>Falhas</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {sources.map((row) => (
              <TableRow key={row.id}>
                <TableCell>
                  <Typography variant="body2">{row.name}</Typography>
                  <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                    {row.id}
                  </Typography>
                </TableCell>
                <TableCell>
                  <SourceChip row={row} />
                </TableCell>
                <TableCell>
                  {formatDateTime(row.last_run_at, tz)}
                  {row.age_hours !== null && ` (${row.age_hours} h)`}
                </TableCell>
                <TableCell>{row.kept}</TableCell>
                <TableCell>{row.failed_requests}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {withErrors.map((row) => (
        <Alert severity="warning" key={`${row.id}-error`} sx={{ mt: 1 }}>
          <Typography variant="caption">
            {row.id}: {row.error}
          </Typography>
        </Alert>
      ))}
    </Paper>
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
    <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
      <Typography variant="h2" component="h2" sx={{ mb: 1 }}>
        Imagens
      </Typography>
      {hasStats ? (
        <>
          <Typography variant="body2" sx={{ mb: 1 }}>
            cache {String(stats.cache_mb ?? 0)} MB · {String(stats.misses ?? 0)} falhas em cache ·
            sucessos {String(stats.success ?? 0)} · falhas {String(stats.failure ?? 0)} · rejeitadas{' '}
            {String(stats.rejected ?? 0)}
          </Typography>
          {stats.last_error && (
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
              Último erro: {stats.last_error}
            </Typography>
          )}
          <Button variant="outlined" color="inherit" disabled={clearing} onClick={onClear}>
            Limpar falhas de imagem
          </Button>
        </>
      ) : (
        <Typography variant="body2">Proxy de imagens indisponível.</Typography>
      )}
    </Paper>
  );
}

function DigestSection({ digest, tz }: Readonly<{ digest: DigestInfo | null; tz: string }>) {
  return (
    <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
      <Typography variant="h2" component="h2" sx={{ mb: 1 }}>
        Digest
      </Typography>
      {digest ? (
        <Typography variant="body2" sx={{ mb: 1 }}>
          Último: {formatDateTime(digest.created_at, tz)} · {digest.channel} · {digest.status}
          {digest.error && (
            <>
              <br />
              <Typography component="span" variant="caption" color="text.secondary">
                {digest.error}
              </Typography>
            </>
          )}
        </Typography>
      ) : (
        <Typography variant="body2" sx={{ mb: 1 }}>
          Nenhum digest executado ainda.
        </Typography>
      )}
      <Button component={RouterLink} to="/configuracoes/telegram" variant="outlined" color="inherit">
        Configurar Telegram
      </Button>
    </Paper>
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
    <Box>
      <Stack
        direction="row"
        spacing={1}
        sx={{ alignItems: 'center', justifyContent: 'space-between', mb: 1 }}
      >
        <Typography variant="h1" component="h1">
          Status
        </Typography>
        <MuiLink component={RouterLink} to="/configuracoes/telegram">
          Telegram
        </MuiLink>
      </Stack>
      {data?.banner && (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          {data.banner}
        </Alert>
      )}
      <SourcesSection sources={data?.sources ?? []} tz={tz} />
      {loading && !data && (
        <Stack sx={{ alignItems: 'center', py: 3 }}>
          <CircularProgress />
        </Stack>
      )}
      <ImagesSection
        stats={data?.image_stats ?? {}}
        clearing={clearing}
        onClear={() => {
          void clearMisses();
        }}
      />
      <DigestSection digest={data?.digest ?? null} tz={tz} />
    </Box>
  );
}
