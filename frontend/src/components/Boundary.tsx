import { Component, type ReactNode } from "react";
export default class Boundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <section className="panel inset" role="alert">
        <h1>Экран не загрузился</h1>
        <p>Проверьте подключение и откройте страницу ещё раз.</p>
        <button className="outline" onClick={() => window.location.reload()}>
          Перезагрузить
        </button>
      </section>
    );
  }
}
