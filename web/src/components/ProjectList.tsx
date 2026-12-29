import { useRef } from 'react';
import { useProject } from '../state/project';
import { PlusIcon } from './Icons';

export function ProjectList() {
  const projects = useProject((state) => state.projects);
  const project = useProject((state) => state.project);
  const loading = useProject((state) => state.loading);
  const serverOnline = useProject((state) => state.serverOnline);
  const openProject = useProject((state) => state.openProject);
  const newProject = useProject((state) => state.newProject);
  const importProject = useProject((state) => state.importProject);
  const importRef = useRef<HTMLInputElement>(null);
  const undo = useProject((state) => state.undo);
  const redo = useProject((state) => state.redo);
  const canUndo = useProject((state) => state.past.length > 0);
  const canRedo = useProject((state) => state.future.length > 0);
  const projectDisabledTitle = !serverOnline ? 'Server offline' : loading ? 'Loading projects' : undefined;

  return (
    <section className="dock-section project-section">
      <h3>Projects</h3>
      <div className="new-project-row">
        <button
          type="button"
          className="btn"
          disabled={loading || !serverOnline}
          title={projectDisabledTitle ?? 'New Blink lesson project'}
          aria-label="New Blink lesson project"
          onClick={() => void newProject('blink-uno')}
        >
          <PlusIcon />
          <span>Blink lesson</span>
        </button>
        <button
          type="button"
          className="btn"
          disabled={loading || !serverOnline}
          title={projectDisabledTitle ?? 'New lab bench project'}
          aria-label="New lab bench project"
          onClick={() => void newProject('blank')}
        >
          <PlusIcon />
          <span>Lab bench</span>
        </button>
      </div>

      <div className="archive-import-row">
        <button
          type="button"
          className="btn archive-import"
          disabled={loading || !serverOnline}
          title={projectDisabledTitle ?? 'Import a Padstack project archive'}
          onClick={() => importRef.current?.click()}
        >
          Import archive
        </button>
        <input
          ref={importRef}
          className="archive-file-input"
          type="file"
          accept=".zip,application/zip"
          tabIndex={-1}
          aria-hidden="true"
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = '';
            if (file) void importProject(file);
          }}
        />
      </div>

      <ul className="project-list">
        {projects.length === 0 && (
          <li className="project-empty">{loading ? 'Loading projects' : 'No projects yet'}</li>
        )}
        {projects.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={project?.id === item.id ? 'project-item active' : 'project-item'}
              disabled={loading || !serverOnline}
              title={projectDisabledTitle}
              onClick={() => void openProject(item.id)}
            >
              <span className="project-item-name">{item.name}</span>
              <span className="project-item-meta">
                {item.lesson === 'blink-uno' ? 'Lesson' : 'Lab'}, rev {item.revision}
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
