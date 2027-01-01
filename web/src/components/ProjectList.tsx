import { useRef, useState } from 'react';
import { BOARDS } from '../scene/layout';
import { useProject } from '../state/project';
import type { BoardTemplateId, BreadboardSize } from '../types';
import { PlusIcon } from './Icons';

export function ProjectList() {
  const projects = useProject((state) => state.projects);
  const project = useProject((state) => state.project);
  const loading = useProject((state) => state.loading);
  const serverOnline = useProject((state) => state.serverOnline);
  const openProject = useProject((state) => state.openProject);
  const newProject = useProject((state) => state.newProject);
  const importProject = useProject((state) => state.importProject);
  const [board, setBoard] = useState<BoardTemplateId>('arduino-uno-r3');
  const [breadboard, setBreadboard] = useState<BreadboardSize>('600');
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
          title={projectDisabledTitle ?? 'New lab bench with the chosen board'}
          aria-label="New lab bench with the chosen board"
          onClick={() => void newProject('blank', board, breadboard)}
        >
          <PlusIcon />
          <span>Lab bench</span>
        </button>
      </div>
      <div className="control-row new-board-row">
        <label htmlFor="new-board">Board</label>
        <select
          id="new-board"
          className="select-input"
          value={board}
          onChange={(event) => setBoard(event.target.value as BoardTemplateId)}
        >
          {BOARDS.map((item) => (
            <option key={item.template} value={item.template}>
              {item.name}
            </option>
          ))}
        </select>
      </div>
      <div className="control-row new-board-row">
        <label htmlFor="new-breadboard">Breadboard</label>
        <select
          id="new-breadboard"
          className="select-input"
          value={breadboard}
          onChange={(event) => setBreadboard(event.target.value as BreadboardSize)}
        >
          <option value="600">600-point</option>
          <option value="400">400-point</option>
        </select>
      </div>

      <div className="archive-import-row">
        <button
          type="button"
          className="btn archive-import"
          disabled={loading || !serverOnline}
          title={projectDisabledTitle ?? 'Import a Kassiter project archive'}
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
                {item.lesson ? 'Lesson' : 'Lab'}, rev {item.revision}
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
