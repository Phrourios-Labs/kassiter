import { useProject } from '../state/project';

export function ProjectList() {
  const projects = useProject((state) => state.projects);
  const project = useProject((state) => state.project);
  const loading = useProject((state) => state.loading);
  const serverOnline = useProject((state) => state.serverOnline);
  const openProject = useProject((state) => state.openProject);
  const newProject = useProject((state) => state.newProject);
  const undo = useProject((state) => state.undo);
  const redo = useProject((state) => state.redo);
  const canUndo = useProject((state) => state.past.length > 0);
  const canRedo = useProject((state) => state.future.length > 0);

  return (
    <section className="dock-section project-section">
      <h3>Projects</h3>
      <div className="new-project-row">
        <button
          type="button"
          className="btn"
          disabled={loading || !serverOnline}
          onClick={() => void newProject('blink-uno')}
        >
          + Blink lesson
        </button>
        <button
          type="button"
          className="btn"
          disabled={loading || !serverOnline}
          onClick={() => void newProject('blank')}
        >
          + Lab bench
        </button>
      </div>

      <ul className="project-list">
        {projects.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={project?.id === item.id ? 'project-item active' : 'project-item'}
              disabled={loading || !serverOnline}
              onClick={() => void openProject(item.id)}
            >
              <span className="project-item-name">{item.name}</span>
              <span className="project-item-meta">
                {item.lesson === 'blink-uno' ? 'lesson' : 'lab'} · r{item.revision}
              </span>
            </button>
          </li>
        ))}
      </ul>

      <div className="history-row">
        <button type="button" className="btn" disabled={!canUndo} onClick={undo}>
          Undo
        </button>
        <button type="button" className="btn" disabled={!canRedo} onClick={redo}>
          Redo
        </button>
      </div>
      {!serverOnline && (
        <p className="inline-error">Server offline. New projects and saving need the local server.</p>
      )}
    </section>
  );
}
