ALTER TABLE public.user_trade_history
    ADD COLUMN IF NOT EXISTS app_trade_id bigint;

CREATE UNIQUE INDEX IF NOT EXISTS user_trade_history_user_app_trade_id_uidx
    ON public.user_trade_history (user_id, app_trade_id)
    WHERE app_trade_id IS NOT NULL;

CREATE OR REPLACE FUNCTION public.close_user_paper_trade(
    p_user_id uuid,
    p_app_trade_id bigint,
    p_cash_balance numeric,
    p_open_positions jsonb,
    p_next_trade_id integer,
    p_trade jsonb
)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_account public.user_paper_accounts%ROWTYPE;
    v_position jsonb;
    v_position_count integer;
    v_entry_price numeric;
    v_exit_price numeric;
    v_quantity numeric;
    v_pnl numeric;
    v_payload_pnl numeric;
    v_expected_cash numeric;
    v_expected_positions jsonb;
    v_expected_trade_ids text[];
    v_submitted_trade_ids text[];
    v_exit_reason text;
    v_closed_at timestamptz;
    v_opened_at timestamptz;
BEGIN
    IF p_user_id IS NULL
       OR p_app_trade_id IS NULL
       OR p_app_trade_id <= 0
       OR p_cash_balance IS NULL
       OR p_open_positions IS NULL
       OR jsonb_typeof(p_open_positions) <> 'array'
       OR p_next_trade_id IS NULL
       OR p_trade IS NULL
       OR jsonb_typeof(p_trade) <> 'object' THEN
        RETURN 'INVALID_REQUEST';
    END IF;

    SELECT account.*
    INTO v_account
    FROM public.user_paper_accounts AS account
    WHERE account.user_id = p_user_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN 'ACCOUNT_NOT_FOUND';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.user_trade_history AS history
        WHERE history.user_id = p_user_id
          AND history.app_trade_id = p_app_trade_id
    ) THEN
        RETURN 'ALREADY_CLOSED';
    END IF;

    IF jsonb_typeof(v_account.open_positions) IS DISTINCT FROM 'array' THEN
        RETURN 'INVALID_ACCOUNT_STATE';
    END IF;

    SELECT count(*)::integer
    INTO v_position_count
    FROM jsonb_array_elements(v_account.open_positions) AS item(value)
    WHERE item.value ->> 'trade_id' = p_app_trade_id::text;

    IF v_position_count = 0 THEN
        RETURN 'TRADE_NOT_OPEN';
    ELSIF v_position_count <> 1 THEN
        RETURN 'INVALID_ACCOUNT_STATE';
    END IF;

    SELECT item.value
    INTO v_position
    FROM jsonb_array_elements(v_account.open_positions) AS item(value)
    WHERE item.value ->> 'trade_id' = p_app_trade_id::text
    LIMIT 1;

    v_entry_price := NULLIF(v_position ->> 'entry_price', '')::numeric;
    v_quantity := NULLIF(v_position ->> 'quantity', '')::numeric;
    v_exit_price := NULLIF(p_trade ->> 'exit_price', '')::numeric;
    v_payload_pnl := NULLIF(p_trade ->> 'pnl', '')::numeric;
    v_exit_reason := NULLIF(p_trade ->> 'exit_reason', '');
    v_closed_at := NULLIF(p_trade ->> 'closed_at', '')::timestamptz;
    v_opened_at := NULLIF(v_position ->> 'opened_at', '')::timestamptz;

    IF v_entry_price IS NULL
       OR v_quantity IS NULL
       OR v_exit_price IS NULL
       OR v_payload_pnl IS NULL
       OR v_exit_reason IS NULL
       OR v_closed_at IS NULL
       OR v_entry_price <= 0
       OR v_quantity <= 0
       OR v_exit_price <= 0
       OR v_entry_price::text IN ('NaN', 'Infinity', '-Infinity')
       OR v_quantity::text IN ('NaN', 'Infinity', '-Infinity')
       OR v_exit_price::text IN ('NaN', 'Infinity', '-Infinity')
       OR p_trade ->> 'status' IS DISTINCT FROM 'CLOSED'
       OR p_trade ->> 'symbol' IS DISTINCT FROM COALESCE(v_position ->> 'symbol', '')
       OR p_trade ->> 'side' IS DISTINCT FROM COALESCE(v_position ->> 'side', 'LONG')
       OR NULLIF(p_trade ->> 'entry_price', '')::numeric IS DISTINCT FROM v_entry_price
       OR NULLIF(p_trade ->> 'quantity', '')::numeric IS DISTINCT FROM v_quantity THEN
        RETURN 'INVALID_TRADE';
    END IF;

    v_pnl := (v_exit_price - v_entry_price) * v_quantity;
    IF abs(v_payload_pnl - v_pnl) > 0.00000001 THEN
        RETURN 'INVALID_TRADE';
    END IF;

    v_expected_cash := v_account.cash_balance + (v_exit_price * v_quantity);
    SELECT COALESCE(
        jsonb_agg(item.value ORDER BY item.ordinality),
        '[]'::jsonb
    )
    INTO v_expected_positions
    FROM jsonb_array_elements(v_account.open_positions)
         WITH ORDINALITY AS item(value, ordinality)
    WHERE item.value ->> 'trade_id' <> p_app_trade_id::text;

    SELECT COALESCE(
        array_agg(item.value ->> 'trade_id' ORDER BY item.ordinality),
        ARRAY[]::text[]
    )
    INTO v_expected_trade_ids
    FROM jsonb_array_elements(v_expected_positions)
         WITH ORDINALITY AS item(value, ordinality);

    SELECT COALESCE(
        array_agg(item.value ->> 'trade_id' ORDER BY item.ordinality),
        ARRAY[]::text[]
    )
    INTO v_submitted_trade_ids
    FROM jsonb_array_elements(p_open_positions)
         WITH ORDINALITY AS item(value, ordinality);

    IF p_next_trade_id IS DISTINCT FROM v_account.next_trade_id
       OR v_submitted_trade_ids IS DISTINCT FROM v_expected_trade_ids
       OR abs(p_cash_balance - v_expected_cash) > 0.00000001 THEN
        RETURN 'STATE_MISMATCH';
    END IF;

    UPDATE public.user_paper_accounts
    SET cash_balance = v_expected_cash,
        open_positions = v_expected_positions,
        updated_at = now()
    WHERE user_id = p_user_id;

    INSERT INTO public.user_trade_history (
        user_id,
        app_trade_id,
        symbol,
        side,
        entry_price,
        exit_price,
        quantity,
        pnl,
        status,
        exit_reason,
        opened_at,
        closed_at
    )
    VALUES (
        p_user_id,
        p_app_trade_id,
        COALESCE(v_position ->> 'symbol', ''),
        COALESCE(v_position ->> 'side', 'LONG'),
        v_entry_price,
        v_exit_price,
        v_quantity,
        v_pnl,
        'CLOSED',
        v_exit_reason,
        v_opened_at,
        v_closed_at
    );

    RETURN 'CLOSED';
END;
$function$;

REVOKE ALL ON FUNCTION public.close_user_paper_trade(
    uuid, bigint, numeric, jsonb, integer, jsonb
) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.close_user_paper_trade(
    uuid, bigint, numeric, jsonb, integer, jsonb
) TO service_role;
