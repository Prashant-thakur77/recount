"""The inputs: one household for one month, and the state options that apply to it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

AllotmentArea = Literal[
    "contiguous",
    "guam",
    "virgin_islands",
    "alaska_urban",
    "alaska_rural_1",
    "alaska_rural_2",
    "hawaii",
]
NonNegativeCents = int


class Household(BaseModel):
    """One SNAP unit in one month. All money is integer cents per month."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    fiscal_year: int = Field(ge=2000, le=2100)
    area: AllotmentArea = "contiguous"
    unit_size: int = Field(ge=1, le=60)
    elderly_or_disabled_members: int = Field(default=0, ge=0)

    earned_income_cents: NonNegativeCents = Field(default=0, ge=0)
    unearned_income_cents: NonNegativeCents = Field(default=0, ge=0)

    dependent_care_cents: NonNegativeCents = Field(default=0, ge=0)
    child_support_paid_cents: NonNegativeCents = Field(default=0, ge=0)
    medical_expenses_cents: NonNegativeCents = Field(
        default=0, ge=0, description="Out-of-pocket medical costs of elderly or disabled members."
    )
    shelter_costs_cents: NonNegativeCents = Field(
        default=0, ge=0, description="Rent or mortgage, taxes, insurance and actual utility costs."
    )
    homeless_shelter_deduction: bool = False
    # Left out of dumps while unstated, so a household that never sets it serialises exactly as
    # before: the lookback hands recorded households to earlier engine releases (which forbid
    # unknown fields) and hashes them.
    shelter_costs_verified: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description=(
            "Whether the shelter costs are verified; None when not stated. 7 CFR 273.9(d)(6)(i): "
            "a homeless household may claim actual costs instead of the homeless shelter "
            "deduction if actual costs are higher and verified."
        ),
    )

    assets_cents: NonNegativeCents | None = Field(
        default=None, ge=0, description="Countable resources; None when unknown."
    )
    categorically_eligible: bool | None = Field(
        default=None, description="True (TANF, SSI or BBCE), False, or None when unknown."
    )

    program: Literal["regular", "mfip", "ssi_cap"] = "regular"
    utilities: Literal["actual", "state_sua"] = "actual"
    initial_month: bool = False

    @model_validator(mode="after")
    def _members_fit_the_unit(self) -> Household:
        if self.elderly_or_disabled_members > self.unit_size:
            raise ValueError("elderly_or_disabled_members cannot exceed unit_size")
        return self

    def has_elderly_or_disabled(self) -> bool:
        return self.elderly_or_disabled_members > 0


class Options(BaseModel):
    """The state options in 7 CFR 273 that change the arithmetic."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    income_rounding: Literal["whole_dollars", "state_tanf_procedure"] = "whole_dollars"
    net_30pct_rounding: Literal["round_30pct_up", "round_allotment_down"] = "round_30pct_up"
    child_support: Literal["deduction", "exclusion"] | None = None
