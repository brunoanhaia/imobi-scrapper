import { useState } from 'react';
import {
  Box,
  Chip,
  Menu,
  MenuItem,
  Stack,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import { AppIconButton as IconButton } from '../components/AppIconButton';
import { AppToggleButton as ToggleButton } from '../components/AppToggleButton';
import FileDownloadRoundedIcon from '@mui/icons-material/FileDownloadRounded';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import StyleRoundedIcon from '@mui/icons-material/StyleRounded';
import { Link as RouterLink } from 'react-router-dom';
import type { ListResponse, SortKey } from '../types';
import { buildSortLinks } from './listHelpers';

export function ListHeader({
  title,
  data,
  path,
  searchParams,
  sort,
  filterCount,
  onOpenFilters,
  onClearFilters,
}: Readonly<{
  title: string;
  data: ListResponse | null;
  path: string;
  searchParams: URLSearchParams;
  sort: SortKey;
  filterCount: number;
  onOpenFilters: (() => void) | undefined;
  onClearFilters: () => void;
}>) {
  const [exportAnchor, setExportAnchor] = useState<HTMLElement | null>(null);
  const sortLinks = buildSortLinks(path, searchParams, data);
  const deckHref = data?.query ? `/deck?${data.query}` : '/deck';
  const exportBase = data?.query ? `${data.query}&` : '';
  const total = data?.total ?? 0;
  const noun = total === 1 ? 'imóvel' : 'imóveis';
  return (
    <Box>
      <Stack
        direction="row"
        spacing={1}
        useFlexGap
        sx={{ flexWrap: 'wrap', alignItems: 'center', rowGap: 0.75 }}
      >
        <Typography variant="h4" component="h1" sx={{ mr: 'auto' }}>
          {title}{' '}
          <Typography
            component="span"
            variant="body2"
            id="listing-count"
            sx={{ color: 'text.secondary', fontWeight: 500 }}
          >
            {total}
          </Typography>{' '}
          <Typography component="span" variant="body2" sx={{ color: 'text.secondary', fontWeight: 500 }}>
            {noun}
          </Typography>
        </Typography>
        <Button
          variant="outlined"
          size="small"
          startIcon={<SearchRoundedIcon />}
          onClick={onOpenFilters}
        >
          Buscar e filtrar
        </Button>
        {filterCount > 0 && (
          <Chip
            size="small"
            label={`${filterCount} ${filterCount === 1 ? 'filtro ativo' : 'filtros ativos'}`}
            onClick={onOpenFilters}
            onDelete={onClearFilters}
          />
        )}
        <Tooltip title="Modo deck">
          <IconButton
            component={RouterLink}
            to={deckHref}
            aria-label="Modo deck"
            sx={{ border: 1, borderColor: 'divider' }}
          >
            <StyleRoundedIcon />
          </IconButton>
        </Tooltip>
        <Tooltip title="Exportar">
          <IconButton
            aria-label="Exportar"
            onClick={(event) => {
              setExportAnchor(event.currentTarget);
            }}
            sx={{ border: 1, borderColor: 'divider' }}
          >
            <FileDownloadRoundedIcon />
          </IconButton>
        </Tooltip>
        <Menu
          anchorEl={exportAnchor}
          open={Boolean(exportAnchor)}
          onClose={() => {
            setExportAnchor(null);
          }}
        >
          <MenuItem
            component="a"
            href={`/export.csv?${exportBase}scope=${data?.mode ?? 'todos'}`}
            onClick={() => {
              setExportAnchor(null);
            }}
          >
            CSV (todos os campos)
          </MenuItem>
          <MenuItem
            component="a"
            href={`/export.json?${exportBase}scope=${data?.mode ?? 'todos'}`}
            onClick={() => {
              setExportAnchor(null);
            }}
          >
            JSON (todos os campos)
          </MenuItem>
        </Menu>
        <Stack
          direction="row"
          spacing={1}
          sx={{ alignItems: 'center', flexBasis: { xs: '100%', sm: 'auto' } }}
        >
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            Ordenar
          </Typography>
          <ToggleButtonGroup exclusive value={sort}>
            {sortLinks.map((item) => (
              <ToggleButton
                key={item.key}
                component={RouterLink}
                to={item.href}
                value={item.key}
              >
                {item.label}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Stack>
      </Stack>
    </Box>
  );
}
