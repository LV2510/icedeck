import { createContext, useContext } from 'react';
import type { Controller } from '../state/controller';
import type { DeckState } from '../state/deck';
import { useStore } from '../state/store';

export const ControllerContext = createContext<Controller | null>(null);

export function useController(): Controller {
  const controller = useContext(ControllerContext);
  if (!controller) throw new Error('No controller');
  return controller;
}

export const useDeck = <S,>(select: (state: DeckState) => S): S => useStore(useController().deck, select);
