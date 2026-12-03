-- LOCAL: NAO APLICADA. Adiciona avaliação pós-entrega sem habilitar envios.
begin;
alter table public.commercial_flows drop constraint if exists commercial_flows_kind_check;
alter table public.commercial_flows add constraint commercial_flows_kind_check
  check (kind in ('boas_vindas', 'pos_venda', 'segunda_compra', 'reativacao', 'compra_paga', 'rastreio', 'remarketing_entrega', 'avaliacao_entrega'));
create unique index if not exists flow_sends_review_reference_uniq
  on public.flow_sends (client_id, ref)
  where kind = 'avaliacao_entrega';
notify pgrst, 'reload schema';
commit;
