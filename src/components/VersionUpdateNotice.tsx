import { useEffect, useState } from "react";
import { requestVersionUpdate, VERSION_UPDATE_EVENT } from "../app/chunkRecovery";

export default function VersionUpdateNotice() {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const show = () => setVisible(true);
    window.addEventListener(VERSION_UPDATE_EVENT, show);
    return () => window.removeEventListener(VERSION_UPDATE_EVENT, show);
  }, []);
  if (!visible) return null;
  return <div role="status" aria-labelledby="version-update-title" className="versionUpdateNotice">
    <div className="versionUpdateNoticeCard">
      <h2 id="version-update-title">Uma nova versão do Mugoverso está disponível</h2>
      <p>Atualize quando estiver seguro. Se houver conteúdo ainda não salvo, copie ou salve antes de continuar.</p>
      <button type="button" className="ds-button is-primary" onClick={requestVersionUpdate}>Atualizar agora</button>
    </div>
  </div>;
}
