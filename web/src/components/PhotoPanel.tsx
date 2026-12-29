import { useId, useState, type ChangeEvent } from 'react';
import { assetUrl } from '../api';
import { imageUrlToDataUrl } from '../media';
import { useProject } from '../state/project';
import type { Annotation } from '../types';
import '../agent.css';

const MARK_COLOR_MAP: Record<string, string> = {
  amber: '#e0a33a',
  red: '#d65b4d',
  green: '#57a77a',
  blue: '#5c8fd0',
  teal: '#3fb6a8',
  copper: '#d98a54',
  good: '#6fc49a',
  bad: '#df6b5f',
  flux: '#e0a33a',
};

function markColor(color?: string): string {
  if (!color) return MARK_COLOR_MAP.amber;
  const named = MARK_COLOR_MAP[color];
  if (named) return named;
  if (/^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/.test(color)) {
    return color;
  }
  return MARK_COLOR_MAP.amber;
}

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

function pct(value: number): number {
  return clamp01(value) * 100;
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function AnnotationOverlay({ mark }: { mark: Annotation }) {
  const color = markColor(mark.color);

  if (mark.kind === 'box') {
    return (
      <div
        className="photo-annot-box"
        aria-hidden="true"
        style={{
          left: `${pct(mark.x)}%`,
          top: `${pct(mark.y)}%`,
          width: `${pct(mark.w ?? 0.1)}%`,
          height: `${pct(mark.h ?? 0.1)}%`,
          border: `2px solid ${color}`,
        }}
      />
    );
  }

  if (mark.kind === 'pin') {
    const radius =
      typeof mark.r === 'number' && Number.isFinite(mark.r)
        ? Math.min(0.2, Math.max(0.005, mark.r))
        : 0.05;
    const diameter = Math.max(0.01, radius * 2) * 100;
    return (
      <div
        className="photo-annot-pin"
        aria-hidden="true"
        style={{
          left: `${pct(mark.x)}%`,
          top: `${pct(mark.y)}%`,
          width: `${diameter}%`,
          minWidth: '18px',
          minHeight: '18px',
          transform: 'translate(-50%, -50%)',
          border: `2px solid ${color}`,
        }}
      />
    );
  }

  if (mark.kind === 'arrow') {
    return (
      <svg
        className="photo-annot-arrow"
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <line
          x1={pct(mark.x)}
          y1={pct(mark.y)}
          x2={pct(mark.x2 ?? mark.x)}
          y2={pct(mark.y2 ?? mark.y)}
          stroke={color}
          strokeWidth={2}
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    );
  }

  const label = mark.label && mark.label.trim().length > 0 ? mark.label : mark.kind;
  return (
    <div
      className="photo-annot-text"
      aria-hidden="true"
      style={{
        left: `${pct(mark.x)}%`,
        top: `${pct(mark.y)}%`,
        borderColor: color,
      }}
    >
      {label}
    </div>
  );
}

export function PhotoPanel() {
  const project = useProject((state) => state.project);
  const selectedAttachmentId = useProject((state) => state.selectedAttachmentId);
  const selectAttachment = useProject((state) => state.selectAttachment);
  const uploadPhoto = useProject((state) => state.uploadPhoto);
  const removeAnnotation = useProject((state) => state.removeAnnotation);
  const sendAgentMessage = useProject((state) => state.sendAgentMessage);
  const agentPending = useProject((state) => state.agentPending);
  const serverOnline = useProject((state) => state.serverOnline);

  const inputId = useId();
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [askError, setAskError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);

  const attachments = project?.attachments ?? [];
  const selected = selectedAttachmentId
    ? (attachments.find((item) => item.id === selectedAttachmentId) ?? null)
    : null;

  const handleFileChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const target = event.currentTarget;
    const file = target.files && target.files.length > 0 ? target.files[0] : null;
    target.value = '';
    if (!file) return;
    setUploadError(null);
    setUploading(true);
    try {
      const attachment = await uploadPhoto(file);
      if (!attachment) setUploadError('Photo upload failed.');
    } catch (error) {
      setUploadError(errorText(error, 'Photo upload failed.'));
    } finally {
      setUploading(false);
    }
  };

  const handleAsk = async () => {
    if (!project || !selected || agentPending || asking || !serverOnline) return;
    const attachment = selected;
    const projectId = project.id;
    setAskError(null);
    setAsking(true);
    try {
      const image = await imageUrlToDataUrl(assetUrl(projectId, attachment.file), 1024);
      const res = await sendAgentMessage(
        'Inspect this photo of my board. Mark likely parts or test points and flag anything that looks unsafe or unclear. Label each mark as observed, inferred or unknown.',
        { image, attachmentId: attachment.id },
      );
      if (!res) {
        setAskError('The agent did not answer. See the agent panel.');
      }
    } catch (error) {
      setAskError(errorText(error, 'Could not send the photo to the agent.'));
    } finally {
      setAsking(false);
    }
  };

  if (!project) {
    return (
      <section className="photo-panel">
        <div className="photo-title">Photos</div>
        <p className="photo-helper">Open a project to add board photos.</p>
      </section>
    );
  }

  const askDisabled = !selected || agentPending || !serverOnline || asking;
  const askTitle = !selected
    ? 'Select a photo first'
    : agentPending
      ? 'The agent is busy'
      : !serverOnline
        ? 'Server offline'
        : asking
          ? 'Asking the agent'
          : undefined;

  return (
    <section className="photo-panel">
      <div className="photo-title">Photos</div>

      <div className="photo-upload-row">
        <label
          className={`photo-upload${uploading ? ' photo-upload-busy' : ''}`}
          htmlFor={inputId}
        >
          <span className="photo-upload-label">Upload photo</span>
          <input
            id={inputId}
            className="photo-file"
            type="file"
            accept="image/*"
            capture="environment"
            onChange={(event) => {
              void handleFileChange(event);
            }}
            disabled={uploading}
          />
        </label>
        {uploading ? (
          <span className="photo-status" role="status">
            Uploading
          </span>
        ) : null}
      </div>
      {uploadError ? (
        <div className="photo-error" role="alert">
          {uploadError}
        </div>
      ) : null}

      {attachments.length === 0 ? (
        <p className="photo-helper">
          Upload a board photo, or use a phone camera. Originals stay in the project.
        </p>
      ) : (
        <div className="photo-thumbs">
          {attachments.map((attachment) => (
            <button
              key={attachment.id}
              type="button"
              className={`photo-thumb${
                attachment.id === selectedAttachmentId ? ' photo-thumb-selected' : ''
              }`}
              onClick={() => selectAttachment(attachment.id)}
              aria-pressed={attachment.id === selectedAttachmentId}
            >
              <img
                className="photo-thumb-img"
                src={assetUrl(project.id, attachment.file)}
                alt={`${attachment.kind} ${attachment.id}`}
                loading="lazy"
              />
              <span className="photo-thumb-meta">
                <span className="photo-thumb-kind">{attachment.kind}</span>
                <span className="photo-thumb-id">{attachment.id}</span>
              </span>
            </button>
          ))}
        </div>
      )}

      {selected ? (
        <div className="photo-preview">
          <div className="photo-preview-head">
            <span className="photo-preview-kind">{selected.kind}</span>
            <span className="photo-preview-id">{selected.id}</span>
          </div>
          <div className="photo-stage">
            <img
              className="photo-image"
              src={assetUrl(project.id, selected.file)}
              alt={`${selected.kind} ${selected.id}`}
            />
            {selected.annotations.map((mark, index) => (
              <AnnotationOverlay key={`${mark.id}-${index}`} mark={mark} />
            ))}
          </div>
        </div>
      ) : null}

      {selected ? (
        <div className="photo-annots">
          <p className="photo-note">Agent marks are proposals. Check them on the board.</p>
          {selected.annotations.length > 0 ? (
            <ul className="photo-annot-list">
              {selected.annotations.map((mark, index) => (
                <li key={`${mark.id}-${index}`} className="photo-annot-item">
                  <div className="photo-annot-info">
                    <span className="photo-annot-kind">{mark.kind}</span>
                    <span className="photo-annot-label">{mark.label || mark.id}</span>
                    <span className="photo-annot-meta">
                      {mark.certainty}, {mark.source}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="photo-button photo-remove"
                    onClick={() => removeAnnotation(selected.id, mark.id)}
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      <button
        type="button"
        className="photo-button photo-ask"
        onClick={() => {
          void handleAsk();
        }}
        disabled={askDisabled}
        title={askTitle}
      >
        {asking ? 'Asking the agent' : 'Ask agent about this photo'}
      </button>
      {askError ? (
        <div className="photo-error" role="alert">
          {askError}
        </div>
      ) : null}
    </section>
  );
}
