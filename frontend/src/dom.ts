import type { SyntheticEvent } from 'react';

export type DomElement = HTMLElement;
export type DomImage = HTMLImageElement;
export type DomForm = HTMLFormElement;
export type DomDiv = HTMLDivElement;

export function handleImageFallback(event: SyntheticEvent<DomImage>): void {
  const image = event.currentTarget;
  if (!image.src.endsWith('/static/placeholder.svg')) {
    image.src = '/static/placeholder.svg';
  }
}
