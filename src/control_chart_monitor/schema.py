"""Column layout of the Power BI data folder: the contract between export and the model."""

from __future__ import annotations

# dataType names follow TMDL: int64, double, string, dateTime
TABLES: dict[str, list[tuple[str, str]]] = {
    "DimLine": [
        ("LineKey", "int64"),
        ("LineId", "string"),
        ("LineName", "string"),
        ("ProductKey", "int64"),
        ("PacksPerMinute", "double"),
        ("RunHoursPerYear", "double"),
        ("CostPerGram", "double"),
    ],
    "DimProduct": [
        ("ProductKey", "int64"),
        ("ProductId", "string"),
        ("ProductName", "string"),
        ("NominalG", "double"),
        ("TneG", "double"),
        ("T1G", "double"),
        ("T2G", "double"),
    ],
    "DimDate": [
        ("DateKey", "int64"),
        ("Date", "dateTime"),
        ("DayNumber", "int64"),
        ("WeekdayName", "string"),
    ],
    "DimShift": [
        ("ShiftKey", "int64"),
        ("ShiftName", "string"),
        ("StartTime", "string"),
    ],
    "FactSubgroup": [
        ("SubgroupKey", "int64"),
        ("LineKey", "int64"),
        ("DateKey", "int64"),
        ("ShiftKey", "int64"),
        ("Slot", "int64"),
        ("Seq", "int64"),
        ("Mean", "double"),
        ("Range", "double"),
        ("PeriodKey", "int64"),
        ("Phase", "string"),
    ],
    "FactLimits": [
        ("PeriodKey", "int64"),
        ("LineKey", "int64"),
        ("PeriodId", "string"),
        ("PeriodNumber", "int64"),
        ("StartSeq", "int64"),
        ("EndSeq", "int64"),
        ("BaselineRetained", "int64"),
        ("Passes", "int64"),
        ("SigmaHat", "double"),
        ("XbarCL", "double"),
        ("XbarUCL", "double"),
        ("XbarLCL", "double"),
        ("RangeCL", "double"),
        ("RangeUCL", "double"),
        ("RangeLCL", "double"),
    ],
    "FactSignal": [
        ("SignalKey", "int64"),
        ("LineKey", "int64"),
        ("SubgroupKey", "int64"),
        ("DateKey", "int64"),
        ("Chart", "string"),
        ("Rule", "int64"),
        ("Zone", "string"),
    ],
    "FactTarget": [
        ("TargetKey", "int64"),
        ("LineKey", "int64"),
        ("FirstDay", "int64"),
        ("LastDay", "int64"),
        ("SigmaHat", "double"),
        ("CurrentMean", "double"),
        ("LegalTarget", "double"),
        ("T1G", "double"),
        ("AnnualPacks", "double"),
        ("CostPerGram", "double"),
        ("PacksBelowT1Share", "double"),
    ],
}

# Limit columns must never aggregate: summing frozen limits over subgroups is meaningless.
LIMIT_COLUMNS = (
    "SigmaHat",
    "XbarCL",
    "XbarUCL",
    "XbarLCL",
    "RangeCL",
    "RangeUCL",
    "RangeLCL",
)

MAX_DATA_BYTES = 1_500_000
