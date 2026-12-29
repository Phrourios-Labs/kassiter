export type MobileDockTab = 'parts' | 'guide' | 'agent' | 'firmware' | 'project';

const TABS: ReadonlyArray<{ id: MobileDockTab; label: string }> = [
  { id: 'parts', label: 'Parts' },
  { id: 'guide', label: 'Guide' },
  { id: 'agent', label: 'Agent' },
  { id: 'firmware', label: 'Firmware' },
  { id: 'project', label: 'Project' },
];

interface MobileDockTabsProps {
  active: MobileDockTab;
  mode: 'learn' | 'lab';
  onChange: (tab: MobileDockTab) => void;
}

export function MobileDockTabs({ active, mode, onChange }: MobileDockTabsProps) {
  return (
    <nav className="mobile-tabs" aria-label="Bench panels">
      {TABS.map((tab) => {
        const label = tab.id === 'guide' ? (mode === 'learn' ? 'Learn' : 'Lab') : tab.label;
        const pressed = active === tab.id;
        return (
          <button
            key={tab.id}
            type="button"
            className={pressed ? 'mobile-tab is-active' : 'mobile-tab'}
            aria-pressed={pressed}
            onClick={() => onChange(tab.id)}
          >
            {label}
          </button>
        );
      })}
    </nav>
  );
}
