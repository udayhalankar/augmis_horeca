from dataclasses import dataclass
from . import models as m, schemas as s

@dataclass(frozen=True)
class Resource:
    key: str
    title: str
    model: type
    schema: type
    manager_only: bool = False
    readonly: bool = False

RESOURCES = [
    Resource('prospects', 'Prospect directory', m.Prospect, s.ProspectInput),
    Resource('allocations', 'Territory allocation', m.TerritoryAllocation, s.AllocationInput, True),
    Resource('locations', 'Customer coordinates', m.CustomerLocation, s.LocationInput, True),
    Resource('work-plans', 'Daily work plan', m.WorkPlan, s.WorkPlanInput),
    Resource('opportunities', 'Opportunities', m.Opportunity, s.OpportunityInput),
    Resource('samples', 'Sampling', m.Sample, s.SampleInput),
    Resource('expenses', 'Sales expenses', m.Expense, s.ExpenseInput),
    Resource('targets', 'Targets', m.SalesTarget, s.SalesTargetInput, True),
    Resource('attendance', 'Attendance history', m.Attendance, s.RecordInput, readonly=True),
    Resource('visits', 'Customer visits', m.Visit, s.RecordInput, readonly=True),
]
BY_KEY = {r.key: r for r in RESOURCES}
