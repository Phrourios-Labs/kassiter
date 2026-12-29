import { create } from 'zustand';

export type Mode = 'learn' | 'lab';

export const BOARD_TEMPLATES = [
  { id: 'arduino-uno-r3', name: 'Arduino Uno R3', note: 'in view' },
  { id: 'raspberry-pi-pico', name: 'Raspberry Pi Pico', note: 'queued' },
  { id: 'esp32-devkit', name: 'ESP32 DevKit', note: 'queued' },
  { id: 'raspberry-pi-4', name: 'Raspberry Pi 4', note: 'queued' },
] as const;

export type BoardTemplateId = (typeof BOARD_TEMPLATES)[number]['id'];

type ProjectState = {
  mode: Mode;
  boardTemplate: BoardTemplateId;
  setMode: (mode: Mode) => void;
};

export const useProject = create<ProjectState>((set) => ({
  mode: 'learn',
  boardTemplate: 'arduino-uno-r3',
  setMode: (mode) => set({ mode }),
}));
