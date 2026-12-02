import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { http } from "../../app/api";

type Company = {
  external_key: string;
  name: string;
  category: string;
  location: string;
  website: string;
  email: string;
  phone: string;
};

export default function CompanyProspecting({ clientId, canEdit }: { clientId: string; canEdit: boolean }) {
  const [category, setCategory] = useState("");
  const [location, setLocation] = useState("");
  const [results, setResults] = useState<Company[] | null>(null);
  const [saved, setSaved] = useState<Company[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState<string | null>(null);
  const [selected, setSelected] = useState<Company | null>(null);
  const [message, setMessage] = useState("");
  const path = `/api/clients/${encodeURIComponent(clientId)}/prospecting`;

  useEffect(() => {
    if (!clientId) return;
    let active = true;
    http<{ companies: Company[] }>(path).then(({ companies }) => {
      if (active) setSaved(companies);
    }).catch(() => {
      if (active) setError("Não foi possível carregar as oportunidades salvas.");
    });
    return () => { active = false; };
  }, [clientId, path]);

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;
    setLoading(true);
    setError("");
    setResults(null);
    try {
      const data = await http<{ companies: Company[] }>(`${path}/search`, {
        method: "POST",
        body: JSON.stringify({ category: category.trim(), location: location.trim() }),
      });
      setResults(data.companies);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Não foi possível buscar empresas.");
    } finally {
      setLoading(false);
    }
  }

  async function save(company: Company) {
    if (saving) return;
    setSaving(company.external_key);
    setError("");
    try {
      const data = await http<{ company: Company }>(path, { method: "POST", body: JSON.stringify(company) });
      setSaved(current => [data.company, ...current.filter(item => item.external_key !== data.company.external_key)]);
    } catch {
      setError("Não foi possível salvar a oportunidade.");
    } finally {
      setSaving(null);
    }
  }

  if (!clientId) return null;
  const phoneDigits = selected?.phone.replace(/\D/g, "") ?? "";
  const internationalPhone = selected?.phone.startsWith("+")
    ? phoneDigits
    : /^\d{10,11}$/.test(phoneDigits)
      ? `55${phoneDigits}`
      : /^55\d{10,11}$/.test(phoneDigits) ? phoneDigits : "";

  return <section className="emCapturePanel" aria-labelledby="company-prospecting">
    <div className="emCapturePanelHead">
      <h3 id="company-prospecting">Prospecção de empresas</h3>
      <p>Encontre empresas para vender ou fechar parcerias. Busque por segmento e região e salve as oportunidades para entrar em contato.</p>
    </div>
    {canEdit && <form className="emActions" onSubmit={search}>
      <label className="emField">Segmento
        <input required minLength={2} maxLength={100} value={category} onChange={event => setCategory(event.target.value)} placeholder="Agências de marketing" />
      </label>
      <label className="emField">Cidade ou região
        <input required minLength={2} maxLength={100} value={location} onChange={event => setLocation(event.target.value)} placeholder="Campinas, SP, Brasil" />
      </label>
      <button className="ds-button is-primary" disabled={loading} type="submit">{loading ? "Buscando…" : "Buscar empresas"}</button>
    </form>}
    {error && <p className="emError" role="alert">{error}</p>}
    {results && <div className="emBlock">
      <h4>Resultados da busca</h4>
      {!results.length && <p className="emMuted">Nenhuma empresa encontrada para essa busca.</p>}
      {results.map(company => {
        const alreadySaved = saved.some(item => item.external_key === company.external_key);
        return <div className="emFlowRow" key={company.external_key}>
          <div><strong>{company.name}</strong><p className="emMuted">{company.category} · {company.location}</p>{company.email && <p>{company.email}</p>}{company.phone && <p>{company.phone}</p>}</div>
          <button className="ds-button" type="button" disabled={alreadySaved || saving !== null} onClick={() => void save(company)}>
            {alreadySaved ? "Salva" : saving === company.external_key ? "Salvando…" : "Salvar oportunidade"}
          </button>
        </div>;
      })}
    </div>}
    <div className="emBlock">
      <h4>Oportunidades salvas</h4>
      {!saved.length && <p className="emMuted">As empresas que você salvar aparecem aqui.</p>}
      {saved.map(company => <div className="emFlowRow" key={company.external_key}>
        <div>
          <strong>{company.name}</strong>
          <p className="emMuted">{company.location} · Apify</p>
          {company.website && <a className="emLink" href={company.website} target="_blank" rel="noreferrer">Site da empresa</a>}
        </div>
        {canEdit && (company.email || company.phone) && <button className="ds-button" type="button" onClick={() => {
          setSelected(company);
          setMessage(`Olá, equipe da ${company.name}! Tudo bem?\n\n`);
        }}>Preparar abordagem</button>}
      </div>)}
    </div>
    {selected && <div className="emBlock">
      <h4>Mensagem para {selected.name}</h4>
      <label className="emField">Mensagem de prospecção
        <textarea rows={5} value={message} onChange={event => setMessage(event.target.value)} />
      </label>
      <div className="emActions">
        {selected.email && <a className="ds-button" href={`mailto:${encodeURIComponent(selected.email)}?subject=${encodeURIComponent("Proposta comercial")}&body=${encodeURIComponent(message)}`}>Abrir e-mail</a>}
        {internationalPhone && <a className="ds-button" href={`https://wa.me/${internationalPhone}?text=${encodeURIComponent(message)}`} target="_blank" rel="noreferrer">Abrir WhatsApp</a>}
        <button type="button" className="ds-button" onClick={() => setSelected(null)}>Fechar</button>
      </div>
      <p className="emMuted">Revise e envie pelo aplicativo aberto. Use o WhatsApp quando a empresa tiver autorizado o contato.</p>
    </div>}
  </section>;
}
