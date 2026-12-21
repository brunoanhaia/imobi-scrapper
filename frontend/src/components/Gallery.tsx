import { useState, type UIEvent } from 'react';
import { Box, Chip, Stack } from '@mui/material';
import { handleImageFallback } from '../dom';
import { imageProxyUrl } from '../format';

function galleryCounterLabel(count: number, index: number): string {
  if (count === 0) return 'Sem fotos';
  if (count === 1) return '1 foto';
  return `${index + 1} / ${count}`;
}

export function Gallery({ photos }: Readonly<{ photos: string[] }>) {
  const visible = photos.slice(0, 12);
  const [current, setCurrent] = useState(0);
  const count = visible.length;
  const activeIndex = count > 0 ? Math.min(current, count - 1) : 0;
  const counterLabel = galleryCounterLabel(count, activeIndex);
  const handleScroll = (event: UIEvent<HTMLDivElement>) => {
    const track = event.currentTarget;
    const first = track.firstElementChild;
    if (!first) return;
    const step = first.getBoundingClientRect().width + 8;
    if (step <= 0) return;
    const next = Math.round(track.scrollLeft / step);
    setCurrent(Math.max(0, Math.min(count - 1, next)));
  };
  const sx = {
    flex: '0 0 88%',
    width: '88%',
    aspectRatio: '4 / 3',
    objectFit: 'cover' as const,
    scrollSnapAlign: 'center' as const,
    display: 'block',
  };
  return (
    <Box sx={{ mb: 2 }}>
      <Stack direction="row" sx={{ justifyContent: 'flex-end', mb: 1 }}>
        <Chip size="small" label={counterLabel} />
      </Stack>
      {count === 0 ? (
        <Box
          sx={{
            display: 'flex',
            gap: 1,
            overflowX: 'auto',
            scrollSnapType: 'x mandatory',
          }}
        >
          <Box
            component="img"
            src="/static/placeholder.svg"
            alt=""
            width={900}
            height={675}
            sx={sx}
          />
        </Box>
      ) : (
        <Box
          onScroll={handleScroll}
          sx={{
            display: 'flex',
            gap: 1,
            overflowX: 'auto',
            scrollSnapType: 'x mandatory',
          }}
        >
          {visible.map((photo) => (
            <Box
              component="img"
              key={photo}
              src={imageProxyUrl(photo, 900)}
              alt=""
              loading="lazy"
              width={900}
              height={675}
              onError={handleImageFallback}
              sx={sx}
            />
          ))}
        </Box>
      )}
    </Box>
  );
}
