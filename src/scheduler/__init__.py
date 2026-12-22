"""nurse-injection-scheduler: равномерное расписание уколов по дням."""

from .exact import exact_schedule
from .generator import generate_all, generate_injections
from .greedy import greedy_schedule
from .metrics import build_schedule, compute_metrics, is_feasible
from .models import Injection, Prescription, Schedule

__version__ = "0.1.0"

__all__ = [
    "Injection",
    "Prescription",
    "Schedule",
    "build_schedule",
    "compute_metrics",
    "exact_schedule",
    "generate_all",
    "generate_injections",
    "greedy_schedule",
    "is_feasible",
    "__version__",
]
