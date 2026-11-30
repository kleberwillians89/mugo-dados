import { useState } from "react";
import { getActiveClientId } from "../../app/activeClient";
import { listLibrary, previewKind, uploadLibraryFile, type LibraryItem } from "../../app/library";

const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif"];

export default function LandingImagePicker({ onSelect }: { onSelect: (item: LibraryItem) => void }) {
  const [items, setItems] = useState<LibraryItem[] | null>(null);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const company = getActiveClientId();

  async function load(file?: File) {
    setBusy(true);
    setError("");
    try {
      const uploaded = file ? (await uploadLibraryFile(file, "foto")).item : null;
      const { items, approved } = await listLibrary();
      if (getActiveClientId() !== company) return;
      const images = [...(uploaded ? [uploaded] : []), ...items, ...approved].filter(item =>
        /^https:\/\//i.test(item.url) && previewKind(item) === "image");
      setItems([...new Map(images.map(item => [item.url, item])).values()]);
      if (uploaded) setQuery("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível carregar as imagens.");
    } finally {
      setBusy(false);
    }
  }

  const matching = items?.filter(item => item.title.toLowerCase().includes(query.trim().toLowerCase()));

  return <div className="mugoLandingImagePicker">
    <div className="mugoLandingActions">
      <button type="button" className="ds-button" disabled={busy} aria-expanded={items !== null}
        onClick={() => items ? setItems(null) : void load()}>Escolher da Biblioteca</button>
      <label>Enviar imagem<input type="file" accept={IMAGE_TYPES.join(",")} disabled={busy} onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file && IMAGE_TYPES.includes(file.type)) void load(file);
        else if (file) setError("Escolha uma imagem JPG, PNG, WebP ou GIF.");
      }} /></label>
    </div>
    {busy && <p role="status">Carregando imagens…</p>}
    {error && <p role="alert">{error}</p>}
    {matching && <>
      <label>Buscar imagens e artes aprovadas<input type="search" value={query} onChange={event => setQuery(event.target.value)} /></label>
      {matching.length ? <ul className="mugoLandingImageGrid">
        {matching.map(item => <li key={item.url}>
          <button type="button" onClick={() => {
            if (getActiveClientId() !== company) return;
            onSelect(item);
            setItems(null);
          }}>
            <img src={item.url} alt="" loading="lazy" referrerPolicy="no-referrer" />
            <span>{item.title}</span>
          </button>
        </li>)}
      </ul> : <p>Nenhuma imagem encontrada.</p>}
    </>}
  </div>;
}
