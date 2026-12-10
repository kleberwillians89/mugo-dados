from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "supabase" / "migrations"

# Preserve the original 1..117 snapshot when new migrations are appended.
# A historical second 000116 file was added after that snapshot.
HISTORICAL_ADDITIVE = "20270107_000116_relationship_audiences.sql"
HISTORICAL_LAST_NUMBER = 117
KNOWN_LOGICAL_COLLISIONS = {
    116: [
        "20270107_000116_relationship_audiences.sql",
        "20270107_000116_task_multi_assignees.sql",
    ],
}
KNOWN_UNPUBLISHED_NUMBERS = set(range(123, 130))
# PR #611 owns this block. While it is outside main, 000179 can follow 000172.
BRIEFING_MIGRATIONS = (
    "20270201000100_000173_brief_redacao_link.sql",
    "20270201000200_000174_atomic_task_transition.sql",
    "20270201000300_000175_task_deliverable_requirements.sql",
    "20270201000400_000176_task_requirement_write.sql",
    "20270201000500_000177_redacao_review_submit.sql",
    "20270201000600_000178_redacao_review_decision.sql",
)
USER_ADMIN_MIGRATIONS = (
    "20270201001000_000182_team_task_permission_codes.sql",
    "20270201001100_000183_protect_last_client_admin.sql",
)
PLANNING_MIGRATIONS = (
    "20270201001800_000190_intel_radar_cultural.sql",
    "20270201001900_000191_intel_benchmarking.sql",
)
MEDIA_REVIEW_MIGRATION = "20270202000100_000195_media_proposal_reviews.sql"  # reserved by open PR #731
CREDENTIAL_RECOVERY_MIGRATION = "20270202002100_000215_independent_support_credentials.sql"  # reserved by draft PR #846
ORGANIZATION_MIGRATION = "20270202003400_000228_organization_foundation.sql"  # reserved by draft PR #905
TIKTOK_SCHEDULE_MIGRATION = "20270201000700_000179_tiktok_direct_schedule.sql"



def historical_migration_names() -> list[str]:
    return sorted(
        path.name for path in MIGRATIONS.glob("*.sql")
        if int(path.name.split("_", 2)[1]) <= HISTORICAL_LAST_NUMBER
        and path.name != HISTORICAL_ADDITIVE
    )


def assert_migration_sequence(test: unittest.TestCase, names: list[str]) -> None:
    test.assertEqual(len(names), len(set(names)), "Migration filenames must be unique")
    logical_numbers = [int(name.split("_", 2)[1]) for name in names]
    excluded_numbers = KNOWN_UNPUBLISHED_NUMBERS.copy()
    briefing_numbers = {int(name.split("_", 2)[1]) for name in BRIEFING_MIGRATIONS}
    briefing_names = [
        name for name in names if int(name.split("_", 2)[1]) in briefing_numbers
    ]
    if briefing_names:
        test.assertEqual(sorted(briefing_names), list(BRIEFING_MIGRATIONS))
    elif TIKTOK_SCHEDULE_MIGRATION in names:
        excluded_numbers.update(briefing_numbers)

    # 000182/000183 e 000190/000191 têm identidade reservada em PRs independentes.
    for name in (*USER_ADMIN_MIGRATIONS, *PLANNING_MIGRATIONS, MEDIA_REVIEW_MIGRATION, CREDENTIAL_RECOVERY_MIGRATION, ORGANIZATION_MIGRATION):
        number = int(name.split("_", 2)[1])
        present = [n for n in names if int(n.split("_", 2)[1]) == number]
        if present:
            test.assertEqual(present, [name])
        else:
            excluded_numbers.add(number)

    unique_numbers = sorted(set(logical_numbers))
    expected = [
        number
        for number in range(1, max(unique_numbers) + 1)
        if number not in excluded_numbers
    ]
    test.assertEqual(unique_numbers, expected)

    duplicates = {
        number: sorted(
            name for name in names if int(name.split("_", 2)[1]) == number
        )
        for number in set(logical_numbers)
        if logical_numbers.count(number) > 1
    }
    test.assertEqual(duplicates, KNOWN_LOGICAL_COLLISIONS)
    test.assertEqual(
        sorted(
            set(
                int(name.split("_", 2)[1])
                for name in names
                if int(name.split("_", 2)[1]) > HISTORICAL_LAST_NUMBER
            )
        ),
        [
            number
            for number in range(HISTORICAL_LAST_NUMBER + 1, max(unique_numbers) + 1)
            if number not in excluded_numbers
        ],
    )



class MigrationBootstrapContractTests(unittest.TestCase):
    def test_reserved_user_migrations_keep_exact_identity(self):
        names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
        names = [name for name in names if name not in USER_ADMIN_MIGRATIONS]
        assert_migration_sequence(self, names)
        assert_migration_sequence(self, sorted(names + [USER_ADMIN_MIGRATIONS[0]]))
        with self.assertRaises(AssertionError):
            assert_migration_sequence(self, sorted(names + ["20270201001000_000182_wrong.sql"]))
        assert_migration_sequence(self, sorted(names + list(USER_ADMIN_MIGRATIONS)))

    def test_reserved_credential_migration_keeps_exact_identity(self):
        names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
        names = [name for name in names if name != CREDENTIAL_RECOVERY_MIGRATION]
        assert_migration_sequence(self, names)
        assert_migration_sequence(self, sorted(names + [CREDENTIAL_RECOVERY_MIGRATION]))
        with self.assertRaises(AssertionError):
            assert_migration_sequence(self, sorted(names + ["20270202002100_000215_wrong.sql"]))
        with self.assertRaises(AssertionError):
            assert_migration_sequence(self, sorted(names + [CREDENTIAL_RECOVERY_MIGRATION, "20270202002101_000215_duplicate.sql"]))

    def test_snapshot_table_precedes_its_first_index_and_rls(self):
        sql = (MIGRATIONS / "20260305_000001_multi_tenant_and_features.sql").read_text()
        create_pos = sql.index("create table if not exists public.ig_profile_snapshots")
        index_pos = sql.index("create index if not exists idx_ig_profile_snapshots_client_date")
        rls_pos = sql.index("alter table public.ig_profile_snapshots enable row level security")
        self.assertLess(create_pos, index_pos)
        self.assertLess(create_pos, rls_pos)

    def test_uuid_backfill_uses_supported_aggregation(self):
        sql = (MIGRATIONS / "20260413_000008_ig_media_connection_alignment.sql").read_text()
        self.assertNotIn("max(mc.id)", sql.lower())
        self.assertIn("min(mc.id::text)::uuid", sql.lower())

    def test_fk_detection_is_schema_rendering_agnostic(self):
        for name in (
            "20260409_000004_paid_schema_completion.sql",
            "20260413_000008_ig_media_connection_alignment.sql",
            "20260523_000017_instagram_organic_persistence_alignment.sql",
        ):
            sql = (MIGRATIONS / name).read_text().lower()
            self.assertNotIn(
                "references public.meta_connections(id)%",
                sql,
                msg=f"{name} voltou a depender da renderização textual do schema",
            )

    def test_auth_oauth_migration_is_nineteenth(self):
        all_names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
        self.assertIn("20270113_000122_client_ai_settings.sql", all_names)
        names = historical_migration_names()
        self.assertEqual(len(names), HISTORICAL_LAST_NUMBER)
        self.assertEqual(names[18], "20260731_000019_auth_oauth_connections.sql")
        self.assertEqual(names[30], "20260816_000031_cron_job_runs_polymorphic_connections.sql")
        self.assertEqual(names[31], "20260817_000032_shopify_explicit_sync_coverage.sql")
        self.assertEqual(names[32], "20260818_000033_meta_ads_backfill_queue.sql")
        self.assertEqual(names[33], "20260819_000034_multi_tenant_invitation_acceptance.sql")
        self.assertEqual(names[34], "20260820_000035_company_creation_idempotency.sql")
        self.assertEqual(names[35], "20260929_000036_platform_company_permanent_deletion.sql")
        self.assertEqual(names[36], "20261001_000037_fbits_order_financials.sql")
        self.assertEqual(names[37], "20261002_000038_browser_credential_lockdown.sql")
        self.assertEqual(names[38], "20261003_000039_client_business_context.sql")
        self.assertEqual(names[39], "20261004_000040_fbits_customer_identity.sql")
        self.assertEqual(names[40], "20261005_000041_customer_360_indexes.sql")
        self.assertEqual(names[41], "20261006_000042_ecommerce_browser_lockdown.sql")

        self.assertEqual(names[42], "20261007_000043_client_goals.sql")
        self.assertEqual(names[-74], "20261022_000044_order_attribution.sql")
        self.assertEqual(names[-73], "20261027_000045_mcp_oauth.sql")
        self.assertEqual(names[-72], "20261028_000046_ga4_campaign_channel_group.sql")
        self.assertEqual(names[-71], "20261029_000047_ga4_report_rollup.sql")
        self.assertEqual(names[-70], "20261030_000048_ga4_transaction_attribution.sql")
        self.assertEqual(names[-69], "20261031_000049_ig_online_followers.sql")
        self.assertEqual(names[-68], "20261101_000050_studio_calendar.sql")
        self.assertEqual(names[-67], "20261102_000051_studio_client_approvals.sql")
        self.assertEqual(names[-66], "20261103_000052_studio_assets.sql")
        self.assertEqual(names[-65], "20261104_000053_studio_approval_flow.sql")
        self.assertEqual(names[-64], "20261105_000054_media_plans.sql")
        self.assertEqual(names[-63], "20261106_000055_media_plan_strategy.sql")
        self.assertEqual(names[-62], "20261107_000056_media_strategy_history.sql")
        self.assertEqual(names[-61], "20261108_000057_campaign_learning_weekly_digest.sql")
        self.assertEqual(names[-60], "20261109_000058_studio_client_calendar_invites.sql")
        self.assertEqual(names[-59], "20261110_000059_studio_clipping_campaigns.sql")
        self.assertEqual(names[-58], "20261111_000060_creator_intelligence.sql")
        self.assertEqual(names[-57], "20261112_000061_creator_client_links.sql")
        self.assertEqual(names[-56], "20261113_000062_automation_center.sql")
        self.assertEqual(names[-55], "20261114_000063_studio_item_comments.sql")
        self.assertEqual(names[-54], "20261115_000064_reuniao_variaveis_nomeadas.sql")
        self.assertEqual(names[-53], "20261116_000065_studio_profile_suggestions.sql")
        self.assertEqual(names[-52], "20261117_000066_studio_art_link_import.sql")
        self.assertEqual(names[-51], "20261118_000067_instagram_engagement.sql")
        self.assertEqual(names[-50], "20261119_000068_ig_ai_autoreply_schedule.sql")
        self.assertEqual(names[-49], "20261120_000069_ig_publish.sql")
        self.assertEqual(names[-48], "20261121_000070_social_reports.sql")
        self.assertEqual(names[-47], "20261122_000071_studio_message_delivery.sql")
        self.assertEqual(names[-46], "20261123_000072_studio_art_upload.sql")
        self.assertEqual(names[-45], "20261124_000073_clipping_intelligence.sql")
        self.assertEqual(names[-44], "20261125_000074_studio_references.sql")
        self.assertEqual(names[-43], "20261126_000075_studio_references_item.sql")
        self.assertEqual(names[-42], "20261127_000076_ig_reply_tone.sql")
        self.assertEqual(names[-41], "20261128_000077_studio_chat.sql")
        self.assertEqual(names[-40], "20261129_000078_account_manager_role.sql")
        self.assertEqual(names[-39], "20261130_000079_brand_knowledge.sql")
        self.assertEqual(names[-38], "20261201_000080_item_history_collaborators.sql")
        self.assertEqual(names[-37], "20261202_000081_brand_agent.sql")
        self.assertEqual(names[-36], "20261203_000082_engagement_ai_greeting.sql")
        self.assertEqual(names[-35], "20261204_000083_team_permissions.sql")
        self.assertEqual(names[-34], "20261205_000084_social_media_matrix.sql")
        self.assertEqual(names[-33], "20261206_000085_studio_documents.sql")
        self.assertEqual(names[-32], "20261207_000086_content_matrix_pinterest.sql")
        self.assertEqual(names[-31], "20261208_000087_whatsapp_native.sql")
        self.assertEqual(names[-30], "20261209_000088_ai_usage_events.sql")
        self.assertEqual(names[-29], "20261210_000089_studio_tasks.sql")
        self.assertEqual(names[-28], "20261211_000090_matrix_content_creation.sql")
        self.assertEqual(names[-27], "20261212_000091_meta_ad_drafts.sql")
        self.assertEqual(names[-26], "20261213_000092_media_retention_remarketing.sql")
        self.assertEqual(names[-25], "20261214_000093_ig_direct.sql")
        self.assertEqual(names[-24], "20261215_000094_brand_health.sql")
        self.assertEqual(names[-23], "20261216_000095_brand_mentions_scope.sql")
        self.assertEqual(names[-22], "20261217_000096_task_approvals.sql")
        self.assertEqual(names[-21], "20261218_000097_task_calendar_link.sql")
        self.assertEqual(names[-20], "20261219_000098_post_product_tags.sql")
        self.assertEqual(names[-19], "20261220_000099_agent_pipeline.sql")
        self.assertEqual(names[-18], "20261221_000100_task_assignee_user.sql")
        self.assertEqual(names[-17], "20261222_000101_briefs.sql")
        self.assertEqual(names[-16], "20261223_000102_pipeline_two_phases_mugo_ia.sql")
        self.assertEqual(names[-15], "20261225_000103_library_projects.sql")
        self.assertEqual(names[-14], "20261226_000104_event_radar_suppliers.sql")
        self.assertEqual(names[-13], "20261227_000105_brand_health_index_weights.sql")
        self.assertEqual(names[-12], "20261228_000106_benchmarking.sql")
        self.assertEqual(names[-11], "20261229_000107_customer_journey.sql")
        self.assertEqual(names[-10], "20261230_000108_email_marketing_cart_recovery.sql")
        self.assertEqual(names[-9], "20261231_000109_commercial_flows.sql")
        self.assertEqual(names[-8], "20270101_000110_ai_actions.sql")
        self.assertEqual(names[-7], "20270102_000111_benchmark_prices.sql")
        self.assertEqual(names[-6], "20270103_000112_saas_plans.sql")
        self.assertEqual(names[-5], "20270104_000113_channels_tiktok_pinterest_clarity.sql")
        self.assertEqual(names[-4], "20270105_000114_tenant_commercial_modules.sql")
        self.assertEqual(names[-3], "20270106_000115_brand_mentions_review.sql")
        self.assertEqual(names[-2], "20270107_000116_task_multi_assignees.sql")
        self.assertEqual(names[-1], "20270108_000117_task_assignment_notifications.sql")

    def test_versions_are_unique_and_logical_numbers_are_ordered(self):
        names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
        assert_migration_sequence(self, names)

    def test_any_new_collision_is_rejected(self):
        names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
        with self.assertRaises(AssertionError):
            assert_migration_sequence(
                self,
                [*names, "20270130_000164_unexpected_collision.sql"],
            )
        with self.assertRaises(AssertionError):
            assert_migration_sequence(
                self,
                [*names, "20270130_000163_unexpected_collision.sql"],
            )

    def test_shopify_coverage_uses_completed_query_end(self):
        sql = (
            MIGRATIONS / "20260817_000032_shopify_explicit_sync_coverage.sql"
        ).read_text().lower()
        self.assertIn("refresh_dashboard_read_model_000030", sql)
        self.assertIn("if p_provider = 'shopify'", sql)
        self.assertIn("p_client_id, 'shopify', now(), p_start, p_end", sql)
        self.assertIn("data_max_available = greatest", sql)
        self.assertNotIn("max(metric_date)", sql)

    def test_meta_backfill_queue_is_service_only_and_restartable(self):
        sql = (MIGRATIONS / "20260818_000033_meta_ads_backfill_queue.sql").read_text().lower()
        self.assertIn("meta_ads_backfill_jobs", sql)
        self.assertIn("meta_ads_backfill_slices", sql)
        self.assertIn("for update of s skip locked", sql)
        self.assertIn("worker interrompido; slice retomado", sql)
        self.assertIn("unique(backfill_job_id, slice_since, slice_until)", sql)
        self.assertIn("revoke all on public.meta_ads_backfill_jobs from anon, authenticated", sql)
        self.assertIn("grant execute on function public.claim_meta_ads_backfill_slice(integer) to service_role", sql)

    def test_cron_job_runs_supports_both_connection_catalogs(self):
        sql = (
            MIGRATIONS / "20260816_000031_cron_job_runs_polymorphic_connections.sql"
        ).read_text().lower()
        self.assertIn("references public.meta_connections(id)", sql)
        self.assertIn("references public.integration_connections(id)", sql)
        self.assertIn("unexpected cron_job_runs.connection_id reference", sql)
        self.assertIn("trg_cron_job_runs_resolve_connection", sql)
        self.assertIn("new.meta_connection_id := new.connection_id", sql)

    def test_shopify_recognized_sales_are_separate_from_non_cancelled_orders(self):
        sql = (
            MIGRATIONS / "20260814_000029_shopify_recognized_sales_metrics.sql"
        ).read_text().lower()
        self.assertIn("current_total_price numeric(18, 2)", sql)
        self.assertIn("shopify_orders_created", sql)
        self.assertIn("shopify_orders_non_cancelled", sql)
        self.assertIn("shopify_pending_orders", sql)
        self.assertIn("shopify_sales_revenue", sql)
        self.assertIn("in ('paid', 'partially_refunded')", sql)
        self.assertIn("shopify_net_revenue = coalesce(x.sales_revenue, 0)", sql)
        self.assertIn("shopify_orders = x.recognized_orders", sql)
        self.assertNotIn("delete from shopify_", sql)
        self.assertIn("from public, anon, authenticated", sql)

    def test_shopify_read_model_excludes_cancelled_orders_and_materializes_customer_keys(self):
        sql = (
            MIGRATIONS / "20260813_000028_shopify_read_model_canonical_metrics.sql"
        ).read_text().lower()
        self.assertIn("o.cancelled_at is null", sql)
        self.assertIn("nullif(trim(coalesce(o.cancel_reason, '')), '') is null", sql)
        self.assertIn("shopify_customer_keys text[]", sql)
        self.assertIn("count(distinct nullif(trim(o.customer_id), ''))", sql)
        self.assertIn("array_agg(distinct ('customer_md5:' || md5(trim(o.customer_id)))", sql)
        self.assertNotIn("o.email", sql)
        self.assertIn("at time zone 'america/sao_paulo'", sql)
        self.assertIn("between p_start and p_end", sql)
        self.assertIn("update dashboard_daily_metrics set", sql)
        self.assertIn("delete from dashboard_product_metrics", sql)
        self.assertNotIn("delete from shopify_", sql)
        self.assertIn("from public, anon, authenticated", sql)
        self.assertIn("to service_role", sql)

    def test_shopify_customer_metrics_follow_recognized_sales_rule(self):
        sql = (
            MIGRATIONS / "20260815_000030_shopify_recognized_customer_metrics.sql"
        ).read_text().lower()
        self.assertIn("refresh_dashboard_read_model_000029", sql)
        self.assertIn("in ('paid', 'partially_refunded')", sql)
        self.assertIn("shopify_customer_keys = r.customer_keys", sql)
        self.assertIn("shopify_customers = 0", sql)
        self.assertIn("from public, anon, authenticated", sql)
        self.assertIn("to service_role", sql)

    def test_dashboard_read_model_is_tenant_scoped_read_only_and_incremental(self):
        sql = (MIGRATIONS / "20260811_000026_dashboard_read_model.sql").read_text().lower()
        for table in (
            "dashboard_daily_metrics", "dashboard_campaign_metrics",
            "dashboard_product_metrics", "dashboard_source_snapshots",
        ):
            self.assertIn(f"create table if not exists public.{table}", sql)
            self.assertIn(f"alter table public.{table} enable row level security", sql)
            self.assertIn("public.is_client_member(client_id)", sql)
        self.assertIn("grant select on public.dashboard_daily_metrics", sql)
        self.assertIn("from anon, authenticated", sql)
        self.assertIn("grant execute on function public.refresh_dashboard_read_model", sql)
        self.assertIn("to service_role", sql)
        refresh_body = sql.split("create or replace function public.refresh_dashboard_read_model", 1)[1]
        self.assertNotIn("delete from dashboard_", refresh_body)

    def test_dashboard_read_model_platform_admin_select_is_additive(self):
        member_sql = (MIGRATIONS / "20260811_000026_dashboard_read_model.sql").read_text().lower()
        admin_sql = (
            MIGRATIONS / "20260812_000027_dashboard_read_model_platform_admin_select.sql"
        ).read_text().lower()
        policy_names = (
            "dashboard_daily_platform_admin_select",
            "dashboard_campaign_platform_admin_select",
            "dashboard_product_platform_admin_select",
            "dashboard_sources_platform_admin_select",
        )
        self.assertEqual(member_sql.count("using (public.is_client_member(client_id))"), 4)
        self.assertNotIn("drop policy", admin_sql)
        for policy_name in policy_names:
            self.assertIn(f"create policy {policy_name}", admin_sql)
        self.assertEqual(admin_sql.count("for select to authenticated"), 4)
        self.assertEqual(admin_sql.count("using (public.is_platform_admin())"), 4)

    def test_dashboard_read_model_browser_roles_remain_read_only(self):
        sql = (
            MIGRATIONS / "20260812_000027_dashboard_read_model_platform_admin_select.sql"
        ).read_text().lower()
        self.assertIn("from anon, authenticated", sql)
        self.assertIn("to authenticated", sql)
        self.assertNotIn("for insert", sql)
        self.assertNotIn("for update", sql)
        self.assertNotIn("for delete", sql)
        self.assertIn(
            "revoke all on function public.refresh_dashboard_read_model(text, date, date, text)",
            sql,
        )
        self.assertIn("from public, anon, authenticated", sql)
        self.assertIn("to service_role", sql)


if __name__ == "__main__":
    unittest.main()
