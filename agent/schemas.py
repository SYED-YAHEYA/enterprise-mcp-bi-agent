from typing import List
from pydantic import BaseModel, Field


class MetricItem(BaseModel):
    label: str = Field(..., description="Human-readable name of the KPI or metric")
    value: str = Field(..., description="Formatted metric value, e.g., '$48,000.00'")
    context: str = Field(default="", description="Comparison or segment breakdown")


class AnalyticsReport(BaseModel):
    executive_summary: str = Field(
        ...,
        min_length=20,
        description="Concise answer to the business question grounded strictly in query results.",
    )
    key_metrics: List[MetricItem] = Field(
        default_factory=list,
        description="Structured KPIs extracted from the database output.",
    )
    sql_queries_executed: List[str] = Field(
        ...,
        min_length=1,
        description="Exact read-only SQL queries run to produce this report.",
    )
    analytical_insights: List[str] = Field(
        ...,
        min_length=1,
        description="Actionable findings or trends observed in the data.",
    )
    data_limitations: str = Field(
        default="None",
        description="Any caveats, missing data, or row-cap notices.",
    )
