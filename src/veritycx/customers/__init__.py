"""Provide verified synthetic-customer directory and scoped read-only evidence interfaces."""

from veritycx.customers.models import CustomerLookup, CustomerSummary, LookupResult
from veritycx.customers.source import CustomerDataError, CustomerSnapshot, load_customers

__all__ = [
    "CustomerDataError",
    "CustomerLookup",
    "CustomerSnapshot",
    "CustomerSummary",
    "LookupResult",
    "load_customers",
]
