"""Recount's SNAP allotment engine.

All money is integer cents. Every rounding step is a named rule that cites its regulation
paragraph in regs/registry.yaml. The engine never guesses: anything the federal formula cannot
settle comes back INCONCLUSIVE with a reason.
"""

from recount_engine.calculate import calculate
from recount_engine.household import Household, Options
from recount_engine.result import Line, Result, Status

__all__ = ["Household", "Line", "Options", "Result", "Status", "calculate"]
