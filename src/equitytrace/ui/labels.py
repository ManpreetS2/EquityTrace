"""Plain words for the engine's code names. Display only; the code name stays reachable."""

from __future__ import annotations

PLAIN: dict[str, str] = {
    # Factors
    "revenue_growth": "Revenue growth",
    "operating_margin_change": "Operating margin change",
    "free_cash_flow": "Free cash flow",
    "fcf_yield": "Free cash flow yield",
    "price_to_earnings": "Price to earnings",
    "price_to_sales": "Price to sales",
    "price_to_book": "Price to book",
    "debt_change": "Debt change",
    "roa": "Return on assets",
    "accrual_ratio": "Accrual ratio",
    "basic_quality_score": "Basic quality score",
    # Ranking direction
    "higher_is_better": "Higher is better",
    "lower_is_better": "Lower is better",
    # Weighting and schedule
    "equal_weight": "Equal weight",
    "inverse_vol": "Inverse volatility",
    "min_variance": "Minimum variance",
    "monthly": "Monthly",
    "quarterly": "Quarterly",
    "explicit": "Dates you list",
    # Status
    "success": "Success",
    "unavailable": "Unavailable",
    "failed": "Failed",
    "running": "Running",
    # Reasons a run or rebalance has no result
    "factor_universe_too_small": "Too few companies with a usable value",
    "issuer_identity_unavailable": "Unknown company",
    "multiple_securities_same_issuer_unsupported": "Two share classes of one company",
    "calendar_missing": "No trading calendar for these dates",
    "baseline_unavailable": "Weights could not be formed",
    "non_finite_returns": "A return was not a finite number",
    "sigma_overflow": "Returns too large to measure volatility",
    "target_support_missing": "No price on the day the weights take effect",
    "held_return_missing": "A held company has no return for a day",
    "leakage_detected": "Evidence from the future was found",
    "database_error": "Database error",
    "explicit_date_out_of_range": "A listed date is outside the date range",
    "effective_session_out_of_range": "Weights would take effect after the end date",
    "optimizer_fit_failed": "The optimizer gave no weights",
    "optimizer_input_invalid": "The optimizer got invalid returns",
    "optimizer_invalid_weights": "The optimizer gave invalid weights",
    "optimizer_budget_violation": "The optimizer's weights did not sum to one",
    # Warnings
    "provider_adjusted_history_not_vintage_pit": "Prices were adjusted afterwards",
    "survivorship_bias_possible": "Companies that disappeared may be missing",
    "mixed_fiscal_periods": "Companies ranked on different fiscal years",
    "top_n_tie_at_cutoff": "Tie at the cutoff",
    "benchmark_unavailable": "Benchmark dropped: no usable return",
    # Statement lines
    "revenue": "Revenue",
    "cost_of_revenue": "Cost of revenue",
    "gross_profit": "Gross profit",
    "research_and_development": "Research and development",
    "selling_general_and_administrative": "Selling, general and administrative",
    "operating_income": "Operating income",
    "interest_expense": "Interest expense",
    "income_tax_expense": "Income tax expense",
    "net_income": "Net income",
    "diluted_eps": "Diluted earnings per share",
    "diluted_shares": "Diluted shares",
    "cash_and_equivalents": "Cash and equivalents",
    "short_term_investments": "Short-term investments",
    "accounts_receivable": "Accounts receivable",
    "inventory": "Inventory",
    "total_current_assets": "Total current assets",
    "ppe": "Property, plant and equipment",
    "goodwill": "Goodwill",
    "intangible_assets": "Intangible assets",
    "total_assets": "Total assets",
    "total_current_liabilities": "Total current liabilities",
    "short_term_debt": "Short-term debt",
    "long_term_debt": "Long-term debt",
    "total_debt": "Total debt",
    "total_liabilities": "Total liabilities",
    "stockholders_equity": "Stockholders' equity",
    "retained_earnings": "Retained earnings",
    "operating_cash_flow": "Operating cash flow",
    "investing_cash_flow": "Investing cash flow",
    "financing_cash_flow": "Financing cash flow",
    "capital_expenditures": "Capital expenditures",
    "depreciation_and_amortization": "Depreciation and amortization",
    "stock_based_compensation": "Stock-based compensation",
    "dividends_paid": "Dividends paid",
    "share_repurchases": "Share repurchases",
    "debt_issuance": "Debt issued",
    "debt_repayment": "Debt repaid",
    "ebitda": "EBITDA",
    "net_debt": "Net debt",
    "working_capital": "Working capital",
    "invested_capital": "Invested capital",
    "nopat": "Operating profit after tax",
}


def plain(code: str | None) -> str:
    """Plain words for a code name. An unknown code is shown exactly as it is, never guessed."""
    return "—" if not code else PLAIN.get(code, code)


def with_code(code: str | None) -> str:
    """Markdown: plain words followed by the code name, for example Return on assets (`roa`)."""
    if not code:
        return "—"
    return f"{PLAIN[code]} (`{code}`)" if code in PLAIN else f"`{code}`"
