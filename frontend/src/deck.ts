import type { DomForm } from './dom';
import type { Card, Decision } from './types';

export type TriageDecision = Exclude<Decision, 'seen'>;

export interface DragState {
  el: DomForm;
  card: Card;
  x: number;
  y: number;
  pointerId: number;
  moved: boolean;
}

export function eventElement(target: EventTarget | null): Element | null {
  return target instanceof Element ? target : null;
}

const EDITABLE_SELECTOR =
  'input, textarea, select, [contenteditable], ' +
  '[role="combobox"], [role="listbox"], [role="option"], [role="menu"], [role="menuitem"], ' +
  '[role="dialog"], [role="presentation"]';

const INTERACTIVE_SELECTOR = `${EDITABLE_SELECTOR}, button, a`;

export function isEditableTarget(target: EventTarget | null): boolean {
  return Boolean(eventElement(target)?.closest(EDITABLE_SELECTOR));
}

export function isInteractiveTarget(target: EventTarget | null): boolean {
  return Boolean(eventElement(target)?.closest(INTERACTIVE_SELECTOR));
}

export function dragFeedback(dx: number, dy: number, width: number, height: number): string | null {
  if (Math.abs(dx) > width * 0.35) return dx > 0 ? 'yes' : 'no';
  if (dy < -height * 0.25) return 'maybe';
  if (dx > width * 0.12) return 'yes';
  if (dx < -width * 0.12) return 'no';
  if (dy < -height * 0.25 * 0.6) return 'maybe';
  return null;
}

export function finalSwipeDecision(
  dx: number,
  dy: number,
  width: number,
  height: number,
): TriageDecision | null {
  if (Math.abs(dx) > width * 0.35) return dx > 0 ? 'yes' : 'no';
  if (dy < -height * 0.25) return 'maybe';
  return null;
}

export function flyClass(decision: TriageDecision): string {
  if (decision === 'yes') return 'fly-right';
  if (decision === 'no') return 'fly-left';
  return 'fly-up';
}

export function clearDragState(el: DomForm): void {
  el.classList.remove(
    'flying',
    'fly-right',
    'fly-left',
    'fly-up',
    'dragging',
    'drag-left',
    'drag-right',
    'drag-up',
  );
  delete el.dataset.decision;
  el.style.transform = '';
}

export function applyDragFeedback(el: DomForm, feedback: string | null): void {
  if (feedback) el.dataset.decision = feedback;
  else delete el.dataset.decision;
  el.classList.toggle('drag-right', feedback === 'yes');
  el.classList.toggle('drag-left', feedback === 'no');
  el.classList.toggle('drag-up', feedback === 'maybe');
}

export function keyboardDecision(event: KeyboardEvent): TriageDecision | null {
  if (event.key === 'ArrowUp' && event.shiftKey) return 'maybe';
  if (event.key === 'ArrowLeft') return 'no';
  if (event.key === 'ArrowRight') return 'yes';
  return null;
}
