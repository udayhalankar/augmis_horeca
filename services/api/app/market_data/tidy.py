"""Tidy uploaded places: merge duplicates and keep territory outlet counts current.

Restaurant lists often carry the same outlet two or three times under different ids (one per source they were merged
from). Two places are the same outlet when their names match, ignoring case, spaces and punctuation, and they sit at the
same spot: coordinates equal to 4 decimal places, about 11 m. Names in any script are compared as written, so
unrelated places with non-Latin names are never lumped together. Of each set, the most complete record is kept."""
import uuid
from sqlalchemy import text
from sqlalchemy.orm import Session

NAME_KEY = "regexp_replace(lower(name), '[[:space:][:punct:]]', '', 'g')"
COMPLETENESS = """(case when pincode is not null then 4 else 0 end) + (case when cuisines <> '' then 1 else 0 end)
  + (case when hours <> '' then 1 else 0 end) + (case when cost_for_two is not null then 1 else 0 end)
  + (case when price_band is not null then 1 else 0 end) + (case when menu_items <> '' then 1 else 0 end)
  + (case when phone <> '' then 2 else 0 end) + (case when email <> '' then 2 else 0 end) + (case when website <> '' then 1 else 0 end)
  + least(length(address), 200) / 100.0"""


def merge_duplicates(db: Session, company_id: uuid.UUID) -> int:
    """Archive all but the most complete record of each duplicated outlet (places are never deleted). Returns how many were archived."""
    removed = db.execute(text(f"""
        with keyed as (
          select id, {NAME_KEY} as k, round(latitude::numeric, 4) as la, round(longitude::numeric, 4) as lo, {COMPLETENESS} as score, source_id
          from market_outlets where company_id = :c and is_active and latitude is not null and longitude is not null),
        ranked as (
          select id, row_number() over (partition by k, la, lo order by score desc, source_id) as r from keyed where k <> '')
        update market_outlets set is_active = false, updated_at = now() where id in (select id from ranked where r > 1)"""), {'c': company_id}).rowcount
    db.commit()
    return removed


def refresh_territory_counts(db: Session, company_id: uuid.UUID) -> None:
    """Recount the outlets in each territory from the pincodes it covers."""
    db.execute(text("""
        update market_territories t set outlets = coalesce((
          select count(*) from market_outlets o join market_territory_pincodes tp on tp.company_id = o.company_id and tp.pincode = o.pincode
          where tp.territory_id = t.id and o.is_active), 0)
        where t.company_id = :c"""), {'c': company_id})
    db.commit()
