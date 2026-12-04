-- Histórico de aprovação em rascunhos existentes. Só o backend acessa a tabela.
alter table public.studio_ad_drafts add column if not exists proposal_reviews jsonb;
notify pgrst, 'reload schema';
