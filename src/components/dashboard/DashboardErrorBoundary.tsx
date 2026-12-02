import { Component, type ErrorInfo, type ReactNode } from "react";
import { isDynamicImportError, requestVersionUpdate } from "../../app/chunkRecovery";

type Props = {
  children: ReactNode;
};

type State = {
  hasError: boolean;
  versionMismatch: boolean;
};

export default class DashboardErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, versionMismatch: false };

  static getDerivedStateFromError(error: unknown): State {
    return { hasError: true, versionMismatch: isDynamicImportError(error) };
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error("[dashboard-error-boundary]", error, info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          style={{
            minHeight: "100vh",
            display: "grid",
            placeItems: "center",
            padding: "24px",
            background:
              "radial-gradient(900px 360px at 12% -10%, rgba(199,152,48,.20), transparent 62%), #f4f7fa",
          }}
        >
          <div style={{ maxWidth: 560, textAlign: "center" }}>
            <h2 style={{ marginBottom: 8 }}>{this.state.versionMismatch ? "Uma nova versão está disponível" : "O Mugoverso encontrou um erro"}</h2>
            <p style={{ color: "rgba(10,13,16,.70)" }}>
              {this.state.versionMismatch ? "Salve ou copie qualquer conteúdo pendente e atualize para continuar." : "Tente novamente. Se o problema continuar, entre em contato com a equipe Mugô."}
            </p>
            {this.state.versionMismatch ? <button type="button" className="ds-button is-primary" onClick={requestVersionUpdate}>Atualizar agora</button> : null}
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
