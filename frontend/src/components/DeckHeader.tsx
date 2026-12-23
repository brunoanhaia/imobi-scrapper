import type { RefObject } from 'react';
import {
  Badge,
  Box,
  Chip,
  Stack,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import { AppButton as Button } from './AppButton';
import { AppIconButton as IconButton } from './AppIconButton';
import { AppToggleButton as ToggleButton } from './AppToggleButton';
import FormatListBulletedRoundedIcon from '@mui/icons-material/FormatListBulletedRounded';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import StyleRoundedIcon from '@mui/icons-material/StyleRounded';
import { Link as RouterLink } from 'react-router-dom';
import type { TriageDecision } from '../deck';
import type { DomDiv } from '../dom';

function savedLabel(tone: TriageDecision): string {
  if (tone === 'yes') return 'Interessa';
  if (tone === 'maybe') return 'Talvez';
  return 'Não';
}

function filterCountLabel(filterCount: number): string {
  const noun = filterCount === 1 ? 'filtro ativo' : 'filtros ativos';
  return `${filterCount} ${noun}`;
}

export interface FlashState {
  tone: TriageDecision | 'error';
  decidedId?: number;
}

export function DeckHeader({
  query,
  total,
  filterCount,
  flash,
  headerRef,
  onOpenFilters,
  onClearFilters,
  onUndo,
}: Readonly<{
  query: string;
  total: number;
  filterCount: number;
  flash: FlashState | null;
  headerRef: RefObject<DomDiv | null>;
  onOpenFilters: (() => void) | undefined;
  onClearFilters: () => void;
  onUndo: () => void;
}>) {
  const suffix = query ? `?${query}` : '';
  return (
    <Stack
      ref={headerRef}
      direction="row"
      spacing={1}
      sx={{
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        width: '100%',
        maxWidth: { sm: 420 },
        mx: { sm: 'auto' },
      }}
    >
      <Box sx={{ minWidth: 0, flex: { xs: '1 1 0', sm: '0 0 auto' } }}>
        <Typography variant="h4" component="h1">
          Descobrir
        </Typography>
        <Typography variant="body2" component="div" aria-live="polite" sx={{ overflowWrap: 'anywhere' }}>
          {flash ? (
            <Box component="span" role={flash.tone === 'error' ? 'alert' : undefined}>
              {flash.tone === 'error' ? 'Não deu para salvar.' : `✓ ${savedLabel(flash.tone)} salvo`}
              {flash.tone !== 'error' && flash.decidedId && (
                <>
                  {' · '}
                  <Button
                    variant="text"
                    size="small"
                    onClick={onUndo}
                    sx={{
                      minWidth: 0,
                      minHeight: 0,
                      height: 'auto',
                      p: 0,
                      verticalAlign: 'baseline',
                      typography: 'body2',
                      fontWeight: 600,
                    }}
                  >
                    Desfazer
                  </Button>
                </>
              )}
            </Box>
          ) : (
            <>
              <Box component="span" id="deck-progress">
                {total}
              </Box>{' '}
              {total === 1 ? 'restante' : 'restantes'}
            </>
          )}
        </Typography>
      </Box>
      <Stack
        direction="row"
        spacing={1}
        sx={{
          alignItems: 'center',
          justifyContent: 'flex-end',
          flexWrap: 'wrap',
          flexShrink: 0,
        }}
      >
        <Tooltip title="Buscar e filtrar">
          <Badge
            badgeContent={filterCount}
            color="primary"
            invisible={filterCount === 0}
            sx={{ display: { xs: 'inline-flex', sm: 'none' } }}
          >
            <IconButton
              aria-label={
                filterCount > 0
                  ? `Buscar e filtrar (${filterCountLabel(filterCount)})`
                  : 'Buscar e filtrar'
              }
              onClick={onOpenFilters}
              sx={{ border: 1, borderColor: 'divider' }}
            >
              <SearchRoundedIcon />
            </IconButton>
          </Badge>
        </Tooltip>
        <Button
          variant="outlined"
          size="small"
          startIcon={<SearchRoundedIcon />}
          onClick={onOpenFilters}
          sx={{ display: { xs: 'none', sm: 'inline-flex' } }}
        >
          Buscar e filtrar
        </Button>
        {filterCount > 0 && (
          <Chip
            size="small"
            label={filterCountLabel(filterCount)}
            onClick={onOpenFilters}
            onDelete={onClearFilters}
            sx={{ display: { xs: 'none', sm: 'inline-flex' } }}
          />
        )}
        <ToggleButtonGroup exclusive value="deck">
          <Tooltip title="Lista">
            <ToggleButton
              component={RouterLink}
              to={`/novos${suffix}`}
              value="list"
              aria-label="Lista"
            >
              <FormatListBulletedRoundedIcon fontSize="small" />
            </ToggleButton>
          </Tooltip>
          <Tooltip title="Deck">
            <ToggleButton
              component={RouterLink}
              to={`/deck${suffix}`}
              value="deck"
              aria-label="Deck"
            >
              <StyleRoundedIcon fontSize="small" />
            </ToggleButton>
          </Tooltip>
        </ToggleButtonGroup>
      </Stack>
    </Stack>
  );
}
