"""Deterministic monthly acquisition-cohort retention from caller-supplied CSV.

The caller supplies the full signup population, including customers with no
activity, and declares complete activity observation through a closed month.
An event is one observed activity, not proof of subscription/churn or causality.
No external source lookup. No customer identifier leaves this analysis.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import PurePath
from typing import Any

MAX_COHORT_BYTES = 1024 * 1024
MAX_COHORT_ROWS = 10_000
MAX_COHORT_MONTHS = 36
_MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])\Z")
_DATE = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])\Z")


class CohortInputError(ValueError):
    """Safe user-facing validation error; no raw source values."""


def _month(value: str) -> int:
    if not isinstance(value,str) or not _MONTH.fullmatch(value) or value[:4]=="0000":
        raise CohortInputError("Choose valid calendar months in YYYY-MM format.")
    return int(value[:4])*12+int(value[5:])-1


def _label(value: int) -> str:
    year, offset=divmod(value,12)
    return f"{year:04d}-{offset+1:02d}"


def _date(value: str | None, row: int, field: str) -> date:
    if not isinstance(value,str) or not _DATE.fullmatch(value):
        raise CohortInputError(f"Data row {row}: {field} must use a valid YYYY-MM-DD calendar date.")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise CohortInputError(f"Data row {row}: {field} is not a valid calendar date.") from exc


def _date_month(value: date) -> int:
    return value.year*12+value.month-1


def _percentage(active: int, denominator: int) -> float | None:
    return round(active*100/denominator,2) if denominator else None


def analyze_cohort_retention(content: bytes, *, filename: str, customer_column: str, acquisition_column: str,
                             activity_column: str, cohort_start: str, cohort_end: str, observed_through: str,
                             confirm_complete_population: bool, confirm_complete_activity: bool) -> dict[str,Any]:
    if not (confirm_complete_population and confirm_complete_activity):
        raise CohortInputError("Confirm the complete signup population (including inactive customers) and complete activity coverage through the last closed month.")
    if not content or len(content)>MAX_COHORT_BYTES:
        raise CohortInputError("Provide a nonempty UTF-8 CSV of at most 1 MiB.")
    selected=(customer_column,acquisition_column,activity_column)
    if any(not isinstance(col,str) or not col.strip() or len(col)>128 for col in selected) or len(set(selected))!=3:
        raise CohortInputError("Choose three distinct CSV column headers (customer, acquisition, activity).")
    first,last,through=map(_month,(cohort_start,cohort_end,observed_through))
    current=_date_month(datetime.now(timezone.utc).date())
    if first>last or last>through or through>=current or through-first+1>MAX_COHORT_MONTHS:
        raise CohortInputError("Choose acquisition months through a fully closed UTC calendar month; the complete observation span must be at most 36 months.")

    acquired: dict[str,date]={}
    customer_months: set[tuple[str,int]]=set()
    active_by_cohort_period: Counter[tuple[int,int]]=Counter()
    active_customers: set[str]=set()
    blank_events=duplicate_events=rows=0
    try:
        reader=csv.DictReader(io.StringIO(content.decode("utf-8-sig")),strict=True)
        headings=reader.fieldnames or []
        if len(headings)>128 or len(headings)!=len(set(headings)) or not set(selected).issubset(headings):
            raise CohortInputError("CSV must have unique headers including each selected column, with at most 128 columns.")
        for rows,record in enumerate(reader,start=1):
            if rows>MAX_COHORT_ROWS:
                raise CohortInputError(f"CSV exceeds {MAX_COHORT_ROWS:,} source rows; provide a smaller complete cohort population.")
            if None in record or any(value is None for value in record.values()):
                raise CohortInputError(f"Data row {rows}: all CSV fields must be present; blank activity is allowed.")
            customer=record[customer_column]
            if not customer or len(customer)>128 or customer!=customer.strip():
                raise CohortInputError(f"Data row {rows}: customer identifier must be nonempty, at most 128 characters and have no surrounding whitespace.")
            signup=_date(record[acquisition_column],rows,"acquisition date")
            cohort=_date_month(signup)
            if not first<=cohort<=last:
                raise CohortInputError(f"Data row {rows}: acquisition falls outside the selected cohort range; filter the source explicitly.")
            prior=acquired.setdefault(customer,signup)
            if prior!=signup:
                raise CohortInputError(f"Data row {rows}: inconsistent acquisition date for an existing customer identifier.")
            event=record[activity_column]
            if event=="":
                blank_events+=1
                continue
            when=_date(event,rows,"activity date")
            activity_month=_date_month(when)
            if when<signup or activity_month>through:
                raise CohortInputError(f"Data row {rows}: activity precedes acquisition or exceeds the declared observed-through month.")
            key=(customer,activity_month)
            if key in customer_months:
                duplicate_events+=1
                continue
            customer_months.add(key)
            active_customers.add(customer)
            active_by_cohort_period[(cohort,activity_month-cohort)]+=1
    except (UnicodeError,csv.Error) as exc:
        raise CohortInputError("Provide a well-formed UTF-8 CSV with unique headers.") from exc
    if not acquired:
        raise CohortInputError("The CSV has no customer records; a retention denominator cannot be established.")

    cohort_sizes=Counter(_date_month(d) for d in acquired.values())
    offsets=list(range(through-first+1))
    cohorts=[]
    total_active: Counter[int]=Counter()
    total_eligible: Counter[int]=Counter()
    contributing: Counter[int]=Counter()
    for cohort in range(first,last+1):
        size=cohort_sizes[cohort]
        cells=[]
        for offset in offsets:
            if cohort+offset>through:
                cell={"month_offset":offset,"status":"right_censored","eligible_customers":None,"active_customers":None,"retention_pct":None}
            elif size==0:
                cell={"month_offset":offset,"status":"empty_cohort","eligible_customers":0,"active_customers":0,"retention_pct":None}
            else:
                active=active_by_cohort_period[(cohort,offset)]
                cell={"month_offset":offset,"status":"observed","eligible_customers":size,"active_customers":active,"retention_pct":_percentage(active,size)}
                total_active[offset]+=active
                total_eligible[offset]+=size
                contributing[offset]+=1
            cells.append(cell)
        cohorts.append({"acquisition_month":_label(cohort),"cohort_size":size,"cells":cells})
    weighted_curve=[{"month_offset":offset,"eligible_customers":total_eligible[offset],"active_customers":total_active[offset],
                     "contributing_cohorts":contributing[offset],"retention_pct":_percentage(total_active[offset],total_eligible[offset])} for offset in offsets]
    return {
        "status":"ready",
        "artifact":{"kind":"cohort_retention","title":"Monthly acquisition-cohort retention","data":{
            "method":"distinct_activity_customer_month_over_acquired_population_v1","calendar":"UTC calendar date labels supplied by caller",
            "cohort_start":cohort_start,"cohort_end":cohort_end,"observed_through":observed_through,
            "month_offsets":offsets,"cohorts":cohorts,"weighted_curve":weighted_curve,
            "coverage":{"source_rows":rows,"acquired_customers":len(acquired),"customers_with_activity":len(active_customers),
                "customers_without_recorded_activity":len(acquired)-len(active_customers),"distinct_customer_activity_months":len(customer_months),
                "duplicate_activity_month_rows":duplicate_events,"blank_activity_rows":blank_events,
                "nonempty_cohorts":len(cohort_sizes),"expected_cohorts":last-first+1},
        }},
        "source_evidence":{"filename":PurePath(filename.replace("\\","/")).name[:255],"sha256":hashlib.sha256(content).hexdigest(),
            "byte_size":len(content),"customer_column":customer_column,"acquisition_column":acquisition_column,"activity_column":activity_column,
            "population_and_capture":"Caller confirmed complete signup population including inactive customers and complete activity through the selected closed month; completeness is not independently verified.",
            "row_limit":MAX_COHORT_ROWS,"observation_month_limit":MAX_COHORT_MONTHS},
        "limitations":[
            "Retention means at least one recorded activity in that calendar month divided by all acquired customers in that cohort. Month 0 is observed acquisition-month activation, not automatically 100%.",
            "Repeated activity within one customer-month counts once. Blank activity records establish population membership but do not establish permanent inactivity.",
            "Observed zero means no activity was recorded for that eligible cohort-month under the caller's completeness assumption. Right-censored future periods and empty-cohort percentages are null, never zero retention.",
            "Weighted retention divides active customers by eligible customers across observed nonempty cohorts; later offsets may contain different cohort populations. It is not an average of percentages.",
            "Activity rates are descriptive. They do not establish subscription status, permanent churn, reasons for change, or causal effects. Partial source capture or selection bias can invalidate the rates.",
            "No raw customer identifiers or source rows are returned, no external source is queried and this review is not persisted.",
        ],
    }
