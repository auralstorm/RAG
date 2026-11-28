import type { Settings as LayoutSettings } from '@ant-design/pro-components';
import { create } from 'zustand';

import defaultSettings from '../../config/defaultSettings';

export interface InitialState {
  settings: Partial<LayoutSettings>;
  settingDrawerOpen: boolean;
  setInitialState: (
    patch:
      | Partial<Omit<InitialState, 'setInitialState'>>
      | ((s: InitialState) => Partial<Omit<InitialState, 'setInitialState'>>),
  ) => void;
}

export const useInitialStateStore = create<InitialState>((set) => ({
  settings: defaultSettings as Partial<LayoutSettings>,
  settingDrawerOpen: false,
  setInitialState: (patch) =>
    set((s) => ({
      ...s,
      ...(typeof patch === 'function' ? patch(s) : patch),
    })),
}));
