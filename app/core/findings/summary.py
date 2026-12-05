"""Savings summary: spend and finding savings per currency, with breakdowns by rule, provider and region."""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal

from app.core.enums import FindingStatus
from app.core.findings.config import SummaryConfig
from app.core.findings.models import Breakdown, CurrencySummary, SavingsGroup, SavingsSummary, SpendTotal
from app.core.interfaces import UnitOfWork, WorkflowRepositories

# Breakdown dimensions: name -> key of a savings group (add a dimension by adding an entry).
DIMENSIONS: Mapping[str, Callable[[SavingsGroup], str | None]] = {
    "rule": lambda group: group.rule_id,
    "provider": lambda group: group.provider.value,
    "region": lambda group: group.region,
}


def _total(groups: Iterable[SavingsGroup]) -> Decimal:
    return sum((group.monthly_savings for group in groups), Decimal(0))


def _breakdown(groups: Iterable[SavingsGroup], key: Callable[[SavingsGroup], str | None]) -> tuple[Breakdown, ...]:
    """Groups folded by one dimension, largest savings first. O(g log g)."""
    counts: Counter[str | None] = Counter()
    savings: defaultdict[str | None, Decimal] = defaultdict(Decimal)
    for group in groups:
        counts[key(group)] += group.findings
        savings[key(group)] += group.monthly_savings
    rows = (Breakdown(value, counts[value], savings[value]) for value in counts)
    return tuple(sorted(rows, key=lambda row: (-row.monthly_savings, str(row.key))))


class SummaryService:
    """Builds the dashboard summary from two aggregate queries."""

    def __init__(self, unit_of_work: UnitOfWork[WorkflowRepositories], config: SummaryConfig) -> None:
        self._uow = unit_of_work
        self._config = config

    def summary(self) -> SavingsSummary:
        """Current spend and savings KPIs.

        Raises:
            PersistenceError: if a query fails.
        """
        with self._uow() as repositories:
            groups = repositories.findings.savings_groups()
            spend = repositories.spend.spend_by_currency()
        by_status: Counter[FindingStatus] = Counter()
        for group in groups:
            by_status[group.status] += group.findings
        currencies = sorted({total.currency for total in spend} | {g.currency for g in groups if g.currency})
        spend_by_currency = {total.currency: total for total in spend}
        return SavingsSummary(
            findings_by_status={status: by_status[status] for status in FindingStatus},
            currencies=tuple(
                self._currency(currency, spend_by_currency.get(currency), groups) for currency in currencies
            ),
        )

    def _currency(self, currency: str, spend: SpendTotal | None, groups: list[SavingsGroup]) -> CurrencySummary:
        mine = [group for group in groups if group.currency == currency]
        potential = [group for group in mine if group.status in self._config.potential_statuses]
        approved = [group for group in mine if group.status in self._config.approved_statuses]
        return CurrencySummary(
            currency=currency,
            total_spend=spend.total if spend else Decimal(0),
            period_start=spend.period_start if spend else None,
            period_end=spend.period_end if spend else None,
            potential_monthly_savings=_total(potential),
            approved_monthly_savings=_total(approved),
            breakdowns={name: _breakdown(potential, key) for name, key in DIMENSIONS.items()},
        )
