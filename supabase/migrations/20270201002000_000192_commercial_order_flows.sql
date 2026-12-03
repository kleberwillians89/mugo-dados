-- LOCAL: NAO APLICADA. Amplia os fluxos comerciais sem ativar envios.
begin;
alter table public.commercial_flows drop constraint if exists commercial_flows_kind_check;
alter table public.commercial_flows add constraint commercial_flows_kind_check
  check (kind in ('boas_vindas', 'pos_venda', 'segunda_compra', 'reativacao', 'compra_paga', 'rastreio', 'remarketing_entrega'));
create unique index if not exists flow_sends_order_reference_uniq
  on public.flow_sends (client_id, kind, ref)
  where kind in ('compra_paga', 'rastreio', 'remarketing_entrega');
notify pgrst, 'reload schema';
commit;
