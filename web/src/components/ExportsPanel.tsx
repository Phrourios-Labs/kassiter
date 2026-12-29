import { projectArchiveUrl, projectExportUrl, type ProjectExportFile } from '../api';
import { useProject } from '../state/project';

const EXPORTS: Array<{ file: ProjectExportFile; label: string; format: string }> = [
  { file: 'netlist.json', label: 'Netlist', format: 'JSON' },
  { file: 'bom.csv', label: 'Parts list', format: 'CSV' },
  { file: 'build-sheet.md', label: 'Build sheet', format: 'MD' },
];

export function ExportsPanel() {
  const project = useProject((state) => state.project);
  const serverOnline = useProject((state) => state.serverOnline);
  const saveState = useProject((state) => state.saveState);
  const flushSave = useProject((state) => state.flushSave);
  const setNotice = useProject((state) => state.setNotice);

  if (!project) return null;

  const blocked =
    project.id === 'preview-blink' || !serverOnline || saveState === 'conflict';
  const blockedMessage =
    project.id === 'preview-blink'
      ? 'Preview projects cannot be exported'
      : !serverOnline
        ? 'Server offline'
        : saveState === 'conflict'
          ? 'Reload the server copy before exporting'
          : undefined;

  const download = async (hrefFor: (projectId: string) => string) => {
    const ok = await flushSave();
    const current = useProject.getState().project;
    if (!ok || !current) {
      if (!ok) {
        setNotice({
          kind: 'error',
          text:
            useProject.getState().saveState === 'conflict'
              ? 'Reload the server copy before exporting.'
              : 'Export needs a saved project and the local server.',
        });
      }
      return;
    }
    const link = document.createElement('a');
    link.href = hrefFor(current.id);
    link.download = '';
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  return (
    <section className="dock-section exports-panel" aria-label="Project exports">
      <p className="eyebrow">Exports</p>
      <h3>Fabrication handoff</h3>
      <div className="export-list">
        {EXPORTS.map((item) => (
          <button
            key={item.file}
            type="button"
            className="export-link"
            disabled={blocked}
            title={blockedMessage ?? `Download ${item.label} from the saved project`}
            onClick={() => void download((id) => projectExportUrl(id, item.file))}
          >
            <span>{item.label}</span>
            <span className="export-format mono">{item.format}</span>
          </button>
        ))}
        <button
          type="button"
          className="export-link"
          disabled={blocked}
          title={blockedMessage ?? 'Download a project archive with chat, firmware and assets'}
          onClick={() => void download(projectArchiveUrl)}
        >
          <span>Project archive</span>
          <span className="export-format mono">ZIP</span>
        </button>
      </div>
      <p className="small-note">
        Downloads read the saved project. The archive holds the project, chat, firmware and assets.
        Kassiter did not run electrical sign-off.
      </p>
    </section>
  );
}
