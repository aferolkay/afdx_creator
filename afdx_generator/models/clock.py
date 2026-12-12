"""Configuration of one free-running device clock, independent of simulation time."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ClockSettings(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    oscillator: Literal["constant", "random"] = "constant"
    drift_ppm: float = Field(default=0, gt=-1_000_000)
    initial_time_s: float = Field(default=0, ge=0)
    tick_length_s: float = Field(default=10e-9, ge=1e-12)
    # Zero disables periodic recording; it does not disable the clock itself.
    recording_interval_s: float = Field(default=0, ge=0)
    change_interval_s: float = Field(default=1e-3, ge=1e-12)
    drift_change_ppm: float = Field(default=10, ge=0)
    lower_limit_ppm: float = Field(default=-200, gt=-1_000_000)
    upper_limit_ppm: float = Field(default=200, gt=-1_000_000)

    @model_validator(mode="after")
    def validate_clock(self):
        tick_fs = Decimal(str(self.tick_length_s)) * 10**15
        initial_fs = Decimal(str(self.initial_time_s)) * 10**15
        # Unit conversion in the browser may add tiny floating point noise.
        # Accept it below a millionth of a femtosecond, then check the actual grid.
        tolerance = Decimal("0.000001")
        if any(abs(value - value.to_integral_value()) > tolerance for value in (tick_fs, initial_fs)):
            raise ValueError("Tick length and initial time must be representable in whole femtoseconds")
        if int(initial_fs.to_integral_value()) % int(tick_fs.to_integral_value()):
            raise ValueError("Initial clock time must be a multiple of the nominal tick length")
        if self.oscillator == "random":
            if not self.lower_limit_ppm <= self.drift_ppm <= self.upper_limit_ppm:
                raise ValueError("Random clock initial drift must lie between the drift limits")
        return self
