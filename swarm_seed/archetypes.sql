create or replace temp table arch as
with o as (
  select o.LEAD_ID, o.ORDER_CREATED_AT t, o.GROSS_SALES rev, d.IS_SUBSCRIPTION sub,
    case when d.SOURCE_NAME='tiktok' then 'tiktok' when d.SOURCE_NAME like 'subscription%' then 'subscription' when d.SOURCE_NAME='web' then 'web' else 'other' end ch
  from ORDER_FACTS o join DIM_ORDERS d using(ORDER_ID)),
b as (
  select LEAD_ID, count(*) n_orders, sum(rev) ltv, max(t) last_order, min(t) first_order,
    max(sub::int) ever_sub, max(case when sub then t end) last_sub_order,
    sum((ch='tiktok')::int) n_tiktok, arg_min(ch, t) first_ch
  from o group by 1),
ev as (
  select LEAD_ID,
    sum((EVENT_ACTION in ('viewed_product','started_checkout','product_viewed','add_to_cart','checkout_started'))::int) n_site_intent,
    max(case when EVENT_ACTION in ('viewed_product','started_checkout','product_viewed','add_to_cart','checkout_started','clicked_email') then EVENT_TIMESTAMP end) last_intent
  from EVENT_FACTS group by 1),
m as (select LEAD_ID, count(*) n_sends, sum(IS_HUMAN_OPEN::int) n_human_open, sum(IS_CLICKED::int) n_click, max(case when IS_HUMAN_OPEN or IS_CLICKED then SENT_AT end) last_engaged from MARKETING_MESSAGE_FACTS group by 1),
p as (
  select pe.LEAD_ID, (le.LEAD_ID is not null) enriched, case when le.LEAD_ID is not null then 1 else 2 end w,
    b.*, ev.n_site_intent, ev.last_intent, m.n_sends, m.n_human_open, m.n_click, m.last_engaged, pe.LEAD_CREATED_AT
  from DIM_PEOPLE pe left join LEADS_ENRICHED le using(LEAD_ID) left join b using(LEAD_ID) left join ev using(LEAD_ID) left join m using(LEAD_ID))
select *,
  case
    when n_orders is null and (n_site_intent>0) then 'A08'
    when n_orders is null and n_sends>0 then 'A09'
    when n_orders is null then 'A10'
    when ever_sub=1 and date_diff('day', last_sub_order, timestamp '2026-12-08') <= 45 then 'A01'
    when ever_sub=1 then 'A02'
    when first_ch='tiktok' and n_orders>=2 then 'A03'
    when first_ch='tiktok' then 'A04'
    when n_orders>=2 then 'A05'
    when date_diff('day', last_order, timestamp '2026-12-08') <= 90 then 'A06'
    else 'A07' end archetype_id,
  case
    when n_orders is null and (n_site_intent>0) then 'Window shopper (browsed/started checkout, never bought)'
    when n_orders is null and n_sends>0 then 'Email-list subscriber, never bought'
    when n_orders is null then 'Dormant lead (no orders, no recent activity)'
    when ever_sub=1 and date_diff('day', last_sub_order, timestamp '2026-12-08') <= 45 then 'Active Focus+ subscriber'
    when ever_sub=1 then 'Lapsed subscriber'
    when first_ch='tiktok' and n_orders>=2 then 'TikTok Shop repeat buyer'
    when first_ch='tiktok' then 'TikTok Shop one-time buyer'
    when n_orders>=2 then 'Repeat website buyer (2+ orders, no subscription)'
    when date_diff('day', last_order, timestamp '2026-12-08') <= 90 then 'New one-time website buyer (last 90 days)'
    else 'Lapsed one-time website buyer' end archetype
from p;
