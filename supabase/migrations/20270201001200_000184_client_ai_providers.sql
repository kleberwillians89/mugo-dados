-- Aditiva: preserva configurações e credenciais existentes. Não aplicada remotamente.
BEGIN;
ALTER TABLE public.client_ai_settings DROP CONSTRAINT client_ai_settings_provider_check;
ALTER TABLE public.client_ai_settings DROP CONSTRAINT client_ai_settings_model_check;
ALTER TABLE public.client_ai_settings ADD CONSTRAINT client_ai_settings_provider_check
  CHECK (provider IN ('openai', 'anthropic', 'google'));
ALTER TABLE public.client_ai_settings ADD CONSTRAINT client_ai_settings_model_check CHECK (
  (provider = 'openai' AND model IN ('gpt-4.1-mini', 'gpt-4.1', 'gpt-4o-mini', 'gpt-4o', 'gpt-5', 'gpt-5-mini'))
  OR (provider = 'anthropic' AND model IN ('claude-sonnet-5-5', 'claude-haiku-5-5'))
  OR (provider = 'google' AND model IN ('gemini-3.6-flash', 'gemini-3.5-flash-lite'))
);
ALTER TABLE public.client_ai_settings ADD CONSTRAINT client_ai_settings_managed_provider_check
  CHECK (mode <> 'platform_managed' OR provider = 'openai');
NOTIFY pgrst, 'reload schema';
COMMIT;
