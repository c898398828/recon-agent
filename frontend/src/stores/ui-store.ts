import { create } from 'zustand'

interface UiState {
  chatDrawerOpen: boolean
  setChatDrawerOpen: (open: boolean) => void
}

export const useUiStore = create<UiState>((set) => ({
  chatDrawerOpen: false,
  setChatDrawerOpen: (open) => set({ chatDrawerOpen: open }),
}))
