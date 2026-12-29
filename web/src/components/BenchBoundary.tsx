import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Mark } from './Mark';

type Props = { children: ReactNode };
type State = { failed: boolean };

export class BenchBoundary extends Component<Props, State> {
  state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // The fallback below replaces the blank canvas. The rest of the bench keeps working.
  }

  render() {
    if (this.state.failed) {
      return (
        <div className="stage-empty stage-fallback" role="status">
          <Mark size={28} />
          <span>
            The 3D bench needs WebGL in this browser. Projects, firmware, exports and the local
            agent still work.
          </span>
        </div>
      );
    }
    return this.props.children;
  }
}
