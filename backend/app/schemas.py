"""Versioned, allowlisted strategy contract. No generated code is executed."""

from __future__ import annotations
from typing import Literal, Annotated
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from functools import lru_cache
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Timeframe = Literal["1m", "5m", "15m", "30m", "1h", "4h", "1d"]
INTERVAL_MS = dict(
    zip(
        ("1m", "5m", "15m", "30m", "1h", "4h", "1d"),
        (60000, 300000, 900000, 1800000, 3600000, 14400000, 86400000),
    )
)
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,39}$")]


class Market(StrictModel):
    symbol: str = Field(default="BTCUSDT", pattern=r"^[A-Z0-9]{1,24}USDT$")
    timeframe: Timeframe = "15m"


class Indicator(StrictModel):
    id: Identifier
    type: Literal[
        "EMA",
        "SMA",
        "RSI",
        "ATR",
        "ADX",
        "MACD",
        "STRUCTURE_BIAS",
        "RANGE_POSITION",
        "BOLLINGER_BANDS",
        "SUPERTREND",
        "VWAP",
        "STOCH_RSI",
        "DONCHIAN",
    ]
    timeframe: Timeframe | None = None
    period: int = Field(default=14, ge=2, le=500)
    fast: int = Field(default=12, ge=2, le=500)
    slow: int = Field(default=26, ge=2, le=500)
    signal: int = Field(default=9, ge=2, le=500)
    stddev: float = Field(default=2, gt=0, le=10)
    multiplier: float = Field(default=3, gt=0, le=20)
    stochastic_period: int = Field(default=14, ge=2, le=500)
    smooth_k: int = Field(default=3, ge=1, le=100)
    smooth_d: int = Field(default=3, ge=1, le=100)

    @model_validator(mode="after")
    def check(self):
        if self.type != "BOLLINGER_BANDS" and self.stddev != 2:
            raise ValueError("stddev is only for BOLLINGER_BANDS")
        if self.type != "SUPERTREND" and self.multiplier != 3:
            raise ValueError("multiplier is only for SUPERTREND")
        if self.type != "STOCH_RSI" and (
            self.stochastic_period,
            self.smooth_k,
            self.smooth_d,
        ) != (14, 3, 3):
            raise ValueError("stochastic parameters are only for STOCH_RSI")
        if self.type == "MACD" and self.fast >= self.slow:
            raise ValueError("MACD fast must be below slow")
        return self


INDICATOR_OUTPUTS = {
    "MACD": ("signal", "histogram"),
    "BOLLINGER_BANDS": ("upper", "lower"),
    "DONCHIAN": ("upper", "lower"),
    "SUPERTREND": ("direction",),
    "STOCH_RSI": ("k", "d"),
}


def indicator_keys(ind):
    return [ind.id] + [ind.id + "." + x for x in INDICATOR_OUTPUTS.get(ind.type, ())]


# Offsets are in execution bars, including for close-aligned HTF series.
_OPERAND = re.compile(
    r"([A-Za-z][A-Za-z0-9_]{0,39}(?:\.[a-z]+)?)(?:\[(0|[1-9][0-9]{0,2})\])?"
)


@lru_cache(maxsize=4096)
def operand_parts(value):
    match = _OPERAND.fullmatch(value)
    if not match:
        raise ValueError(
            "invalid operand; use field or indicator ID optionally followed by [0..500]"
        )
    offset = int(match[2] or 0)
    if offset > 500:
        raise ValueError("operand offset exceeds 500 execution bars")
    return match[1], offset


def htf_field_keys(base):
    return {
        f"{field}_{tf}"
        for tf, width in INTERVAL_MS.items()
        if width > INTERVAL_MS[base] and width % INTERVAL_MS[base] == 0
        for field in ("open", "high", "low", "close", "volume")
    }


def referenced_htf_fields(strategy):
    allowed = htf_field_keys(strategy.market.timeframe)

    def walk(group):
        if group is None:
            return
        for c in group.conditions:
            if isinstance(c, ConditionGroup):
                yield from walk(c)
            else:
                for operand in (c.left, c.right):
                    if isinstance(operand, str):
                        key = operand_parts(operand)[0]
                        if key in allowed:
                            yield key

    groups = [strategy.bias, strategy.entry]
    if strategy.entries:
        groups += [strategy.entries.long, strategy.entries.short]
    if strategy.position_exit:
        groups += [strategy.position_exit.long, strategy.position_exit.short]
    return {key for group in groups for key in walk(group)}


class Condition(StrictModel):
    left: str
    operator: Literal[
        "greater_than",
        "less_than",
        "equal_to",
        "crosses_above",
        "crosses_below",
        "greater_or_equal",
        "less_or_equal",
    ]
    right: str | float


class ConditionGroup(StrictModel):
    mode: Literal["all", "any", "not"] = "all"
    conditions: list[Condition | ConditionGroup] = Field(min_length=1, max_length=30)


class DirectionalEntries(StrictModel):
    long: ConditionGroup
    short: ConditionGroup


class EventStep(StrictModel):
    id: Identifier
    event: Literal[
        "liquidity_sweep",
        "bos",
        "choch",
        "fvg",
        "zone_retest",
        "breakout",
        "level_retest",
        "engulfing",
        "swing_high",
        "swing_low",
        "order_block",
        "equal_highs",
        "equal_lows",
        "displacement",
        "rejection",
        "inside_bar",
        "outside_bar",
        "doji",
        "double_top",
        "double_bottom",
        "higher_high",
        "higher_low",
        "lower_high",
        "lower_low",
    ]
    timeframe: Timeframe | None = None
    direction: Literal["bullish", "bearish"] = "bullish"
    within_bars: int = Field(default=20, ge=1, le=1000)
    reference: str | None = None
    tolerance_percent: float = Field(default=0.2, ge=0, le=5)
    confirmation: Literal["touch", "directional_close", "wick_rejection"] = (
        "directional_close"
    )
    wick_fraction: float = Field(default=0.5, gt=0, le=1)
    require_directional_body: bool = True
    close_outside_zone: bool = True
    max_opposite_wick_fraction: float | None = Field(default=None, ge=0, le=1)
    first_touch_only: bool = False
    min_displacement_ratio: float | None = Field(default=None, gt=0, le=20)
    ob_mode: Literal["legacy", "confirmed_impulse", "structure_leg"] = "legacy"
    ob_zone: Literal["wick", "body"] = "wick"
    ob_require_fvg: bool = False
    fvg_mode: Literal["legacy", "confirmed_gap"] = "legacy"
    min_gap_percent: float = Field(default=0, ge=0, le=20)
    sweep_mode: Literal["legacy", "fresh_pool"] = "legacy"

    @model_validator(mode="after")
    def event_parameters(self):
        wick_mode = self.event == "rejection" or self.confirmation == "wick_rejection"
        if not wick_mode and (
            self.wick_fraction != 0.5
            or not self.require_directional_body
            or not self.close_outside_zone
            or self.max_opposite_wick_fraction is not None
        ):
            raise ValueError("custom wick settings require rejection confirmation")
        if self.event == "rejection" and not self.close_outside_zone:
            raise ValueError("close_outside_zone only meaningful for retest")
        if self.first_touch_only and self.event not in ("zone_retest", "level_retest"):
            raise ValueError("first_touch_only requires retest")
        if (
            self.ob_mode != "legacy" or self.ob_zone != "wick"
        ) and self.event != "order_block":
            raise ValueError("OB settings require order_block")
        if self.ob_require_fvg and (
            self.event != "order_block" or self.ob_mode != "structure_leg"
        ):
            raise ValueError("OB FVG confluence requires structure_leg order_block")
        if (
            self.fvg_mode != "legacy" or self.min_gap_percent != 0
        ) and self.event != "fvg":
            raise ValueError("FVG settings require fvg")
        if self.min_gap_percent and self.fvg_mode != "confirmed_gap":
            raise ValueError("minimum gap requires confirmed_gap")
        if self.sweep_mode != "legacy" and self.event != "liquidity_sweep":
            raise ValueError("sweep mode requires liquidity_sweep")
        if self.min_displacement_ratio is not None and self.event != "order_block":
            raise ValueError("min_displacement_ratio requires order_block")
        if self.confirmation == "wick_rejection" and self.event not in (
            "zone_retest",
            "level_retest",
            "rejection",
        ):
            raise ValueError("wick_rejection requires rejection or retest")
        return self


class StopLoss(StrictModel):
    type: Literal[
        "percent",
        "reference_level",
        "atr",
        "fixed_points",
        "fixed_pips",
        "price_distance",
        "signal_candle",
    ] = "percent"
    value: float = Field(default=1, gt=0, le=100000000)
    reference: str | None = None
    buffer_percent: float = Field(default=0, ge=0, le=10)
    buffer_price_distance: float = Field(default=0, ge=0, le=100000000)
    short_reference: str | None = None

    @model_validator(mode="after")
    def check(self):
        if self.type == "reference_level" and not self.reference:
            raise ValueError("stop reference required")
        if self.short_reference is not None and self.type != "reference_level":
            raise ValueError("short_reference requires reference_level stop")
        if self.buffer_price_distance and (
            self.type not in ("reference_level", "signal_candle") or self.buffer_percent
        ):
            raise ValueError(
                "absolute stop buffer requires reference_level or signal_candle and zero percentage buffer"
            )
        if self.type != "reference_level" and self.reference is not None:
            raise ValueError("unexpected stop reference")
        if (
            self.type not in ("fixed_points", "fixed_pips", "price_distance")
            and self.value > 100
        ):
            raise ValueError("non-point stop value cannot exceed 100")
        if (
            self.type in ("fixed_points", "fixed_pips", "price_distance")
            and self.buffer_percent
        ):
            raise ValueError("fixed distances require zero buffer")
        if self.type == "percent" and self.value >= 100:
            raise ValueError("percent stop must be below 100")
        return self


class TakeProfit(StrictModel):
    reference: str | None = None
    type: Literal[
        "percent",
        "risk_reward",
        "fixed_points",
        "fixed_pips",
        "price_distance",
        "reference_level",
        "atr",
        "none",
    ] = "risk_reward"
    value: float = Field(default=3, gt=0, le=100000000)

    @model_validator(mode="after")
    def check(self):
        if (
            self.type not in ("fixed_points", "fixed_pips", "price_distance")
            and self.value > 100
        ):
            raise ValueError("non-point target value cannot exceed 100")
        if (self.type == "reference_level") != (self.reference is not None):
            raise ValueError("target reference required only for reference_level")
        return self


class TrailingStop(StrictModel):
    type: Literal["percent", "atr", "price_distance", "risk_multiple"]
    value: float = Field(gt=0, le=1000000)
    activation_r: float = Field(ge=0, le=100)
    atr_id: Identifier | None = None
    activation_mode: Literal["close", "touch"] = "close"
    basis: Literal["close", "favorable_extreme"] = "close"

    @model_validator(mode="after")
    def check(self):
        if (self.type == "atr") != (self.atr_id is not None):
            raise ValueError("ATR trailing requires atr_id; other types forbid it")
        if self.type == "percent" and self.value >= 100:
            raise ValueError("trailing percent must be below 100")
        return self


class Breakeven(StrictModel):
    trigger_r: float = Field(gt=0, le=100)
    trigger_mode: Literal["close", "touch"] = "close"  # both activate on next bar


class StopLock(StrictModel):
    trigger_r: float = Field(gt=0, le=100)
    lock_r: float = Field(ge=0, le=100)
    trigger_mode: Literal["close", "touch"] = "touch"

    @model_validator(mode="after")
    def check(self):
        if self.lock_r >= self.trigger_r:
            raise ValueError("locked R must be below trigger R")
        return self


class PartialTarget(StrictModel):
    at_r: float = Field(gt=0, le=100)
    quantity_percent: float = Field(gt=0, lt=100)


class ExitManagement(StrictModel):
    trailing_stop: TrailingStop | None = None
    breakeven: Breakeven | None = None
    stop_locks: list[StopLock] = Field(default_factory=list, max_length=12)
    partial_targets: list[PartialTarget] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def check(self):
        if not (
            self.trailing_stop
            or self.breakeven
            or self.partial_targets
            or self.stop_locks
        ):
            raise ValueError("empty exit management")
        triggers = [p.trigger_r for p in self.stop_locks]
        locks = [p.lock_r for p in self.stop_locks]
        if triggers != sorted(set(triggers)) or locks != sorted(set(locks)):
            raise ValueError(
                "stop locks must have strictly increasing triggers and locked R levels"
            )
        levels = [p.at_r for p in self.partial_targets]
        if levels != sorted(set(levels)):
            raise ValueError("partial target R levels must be strictly increasing")
        if sum(p.quantity_percent for p in self.partial_targets) >= 100:
            raise ValueError("partial targets must leave quantity for final target")
        return self


class Risk(StrictModel):
    account_risk_percent: float | None = Field(default=1, gt=0, le=100)
    sizing_policy: Literal["legacy", "rpt_research", "rpt_initial"] = "legacy"
    account_risk_usdt: float | None = Field(default=None, gt=0, le=1e9)
    fixed_quantity: float | None = Field(default=None, gt=0, le=1e9)
    pip_size: float | None = Field(default=None, gt=0, le=1000000)
    max_notional_multiple: float | None = Field(default=1, gt=0, le=1)
    point_size_source: Literal["exchange_tick_size", "manual"] | None = None
    point_size: float | None = Field(default=None, gt=0, le=1000000)
    stop_loss: StopLoss = Field(default_factory=StopLoss)
    take_profit: TakeProfit = Field(default_factory=TakeProfit)
    exit_management: ExitManagement | None = None

    @model_validator(mode="after")
    def budget(self):
        if (
            sum(
                x is not None
                for x in (
                    self.account_risk_percent,
                    self.account_risk_usdt,
                    self.fixed_quantity,
                )
            )
            != 1
        ):
            raise ValueError(
                "choose exactly one sizing mode: account risk percent, USDT or fixed base-asset quantity"
            )
        if self.sizing_policy in ("rpt_research", "rpt_initial"):
            if (
                self.account_risk_percent is None
                or self.max_notional_multiple is not None
            ):
                raise ValueError(
                    "RPT research requires percentage sizing and null exposure cap"
                )
        elif self.max_notional_multiple is None or (
            self.account_risk_percent is not None and self.account_risk_percent > 10
        ):
            raise ValueError(
                "Legacy sizing requires an exposure cap and risk at most 10%"
            )
        return self

    def budget_for(self, balance, unit_risk=None, *, initial_capital=None):
        if self.sizing_policy == "rpt_initial":
            if initial_capital is None:
                raise ValueError("Fixed starting-balance RPT requires initial capital")
            return initial_capital * self.account_risk_percent / 100
        if self.fixed_quantity is not None:
            if unit_risk is None:
                raise ValueError("fixed quantity requires stop risk per unit")
            return self.fixed_quantity * unit_risk
        return (
            min(balance, self.account_risk_usdt)
            if self.account_risk_usdt is not None
            else balance * self.account_risk_percent / 100
        )


class Invalidation(StrictModel):
    reference: str
    condition: Literal["close_below", "close_above"]
    timeframe: Timeframe | None = None  # null preserves execution-timeframe semantics


EVENT_OUTPUTS = {
    "liquidity_sweep": {"low", "high", "level"},
    "bos": {"level"},
    "choch": {"level"},
    "fvg": {"zone", "low", "high"},
    "zone_retest": {"low", "high"},
    "breakout": {"level"},
    "level_retest": {"low", "high"},
    "engulfing": {"low", "high"},
    "swing_high": {"level"},
    "swing_low": {"level"},
    "order_block": {"zone", "low", "high"},
    "equal_highs": {"level"},
    "equal_lows": {"level"},
    "displacement": {"low", "high"},
    **{
        k: {"low", "high"}
        for k in (
            "rejection",
            "inside_bar",
            "outside_bar",
            "doji",
            "double_top",
            "double_bottom",
        )
    },
    **{k: {"level"} for k in ("higher_high", "higher_low", "lower_high", "lower_low")},
}


class SideSetup(StrictModel):
    sequence: list[EventStep] = Field(min_length=1, max_length=12)
    invalidation: Invalidation | None = None


class DirectionalSetups(StrictModel):
    long: SideSetup
    short: SideSetup


Weekday = Literal[
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
]


class Schedule(StrictModel):
    timezone: Literal["UTC"] = "UTC"
    candle_open_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    frequency: Literal["daily"] = "daily"
    max_trades_per_day: Literal[1] = 1
    signal: Literal["candle_direction"] = "candle_direction"
    doji: Literal["skip"] = "skip"
    allowed_weekdays: list[Weekday] | None = Field(
        default=None, min_length=1, max_length=7
    )

    @model_validator(mode="after")
    def canonical_days(self):
        from .schedule_days import DAYS

        if self.allowed_weekdays is not None:
            if len(set(self.allowed_weekdays)) != len(self.allowed_weekdays):
                raise ValueError("Duplicate UTC entry weekday")
            self.allowed_weekdays = [d for d in DAYS if d in self.allowed_weekdays]
        return self


class TradingWindow(StrictModel):
    timezone: str = Field(min_length=1, max_length=80)
    start: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    end: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")

    @model_validator(mode="after")
    def window(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(
                "use an IANA timezone such as Europe/London or America/New_York"
            )
        if self.start == self.end:
            raise ValueError("session start and end must differ")
        return self


class PositionExit(StrictModel):
    """Close-confirmed exits; next execution open, never same-candle hindsight."""

    max_holding_bars: int | None = Field(default=None, ge=1, le=250000)
    long: ConditionGroup | None = None
    short: ConditionGroup | None = None

    @model_validator(mode="after")
    def check(self):
        if not (self.max_holding_bars or self.long or self.short):
            raise ValueError("position_exit requires an explicit exit rule")
        return self


class Strategy(StrictModel):
    version: Literal["1.0"] = "1.0"
    name: str = Field(min_length=1, max_length=120)
    market: Market = Field(default_factory=Market)
    direction: Literal["long", "short", "dynamic", "both"] = "long"
    schedule: Schedule | None = None
    trading_window: TradingWindow | None = None
    allowed_weekdays: list[Weekday] | None = Field(
        default=None, min_length=1, max_length=7
    )
    max_trades_per_day: int | None = Field(default=None, ge=1, le=1000)

    def effective_weekdays(self):
        return (
            self.allowed_weekdays
            if self.allowed_weekdays is not None
            else self.schedule.allowed_weekdays
            if self.schedule
            else None
        )

    def effective_daily_limit(self):
        return (
            self.max_trades_per_day
            if self.max_trades_per_day is not None
            else self.schedule.max_trades_per_day
            if self.schedule
            else None
        )

    def uses_legacy_schedule(self):
        # Preserve Decimal/tick semantics of previously exported pure schedules.
        return bool(
            self.schedule
            and not self.indicators
            and not self.bias
            and not (
                self.position_exit
                and (self.position_exit.long or self.position_exit.short)
            )
            and self.risk.stop_loss.type
            in ("fixed_points", "fixed_pips", "price_distance")
            and self.risk.take_profit.type
            in ("fixed_points", "fixed_pips", "price_distance", "risk_reward")
        )

    swing_length: int = Field(default=3, ge=1, le=50)
    indicators: list[Indicator] = Field(default_factory=list, max_length=30)
    bias: ConditionGroup | None = None
    entry: ConditionGroup | None = None
    entries: DirectionalEntries | None = None
    sequence: list[EventStep] = Field(default_factory=list, max_length=12)
    setups: DirectionalSetups | None = None
    setup_tracking: Literal["auto", "single", "parallel"] = "auto"

    def all_steps(self):
        return (
            self.sequence
            if not self.setups
            else [*self.setups.long.sequence, *self.setups.short.sequence]
        )

    position_exit: PositionExit | None = None
    execution: Literal["next_candle_open"] = "next_candle_open"
    risk: Risk = Field(default_factory=Risk)
    invalidation: Invalidation | None = None

    @model_validator(mode="before")
    @classmethod
    def scheduled_explicit_market(cls, data):
        if isinstance(data, dict) and data.get("schedule") is not None:
            market = data.get("market")
            if (
                isinstance(market, dict)
                and ("timeframe" not in market or "symbol" not in market)
                or market is None
            ):
                raise ValueError(
                    "scheduled strategy requires explicit symbol and timeframe"
                )
        return data

    @model_validator(mode="after")
    def validate_rules(self):
        from .schedule_days import DAYS

        if self.allowed_weekdays is not None:
            if len(set(self.allowed_weekdays)) != len(self.allowed_weekdays):
                raise ValueError("Duplicate UTC entry weekday")
            self.allowed_weekdays = [d for d in DAYS if d in self.allowed_weekdays]
        if (
            self.schedule
            and self.schedule.allowed_weekdays is not None
            and self.allowed_weekdays is not None
            and self.schedule.allowed_weekdays != self.allowed_weekdays
        ):
            raise ValueError("Conflicting UTC entry weekdays")
        if self.schedule and self.max_trades_per_day not in (None, 1):
            raise ValueError("Daily candle schedule has one signal per day")
        mg = self.risk.exit_management
        pe = self.position_exit
        if pe:
            if (self.direction == "long" and pe.short) or (
                self.direction == "short" and pe.long
            ):
                raise ValueError("position exit direction must match strategy")
        if self.risk.take_profit.type == "none":
            for side in (
                ("long", "short")
                if self.direction in ("both", "dynamic")
                else (self.direction,)
            ):
                if not (
                    (mg and mg.trailing_stop)
                    or (pe and (pe.max_holding_bars or getattr(pe, side, None)))
                ):
                    raise ValueError(
                        "no fixed target requires a trailing stop, time exit or explicit condition for each active direction"
                    )
        if mg:
            if (
                self.schedule
                and self.risk.point_size_source == "exchange_tick_size"
                and (mg.partial_targets or mg.trailing_stop or mg.stop_locks)
            ):
                raise ValueError(
                    "scheduled exchange tick strategies support breakeven only; trailing, profit locks and partial exits require additional tick/lot handling"
                )
            tp = self.risk.take_profit
            sl = self.risk.stop_loss
            final_r = (
                tp.value
                if tp.type == "risk_reward"
                else tp.value / sl.value
                if tp.type == sl.type
                and sl.type
                in ("price_distance", "fixed_points", "fixed_pips", "percent")
                else None
            )
            if (
                final_r is not None
                and mg.partial_targets
                and mg.partial_targets[-1].at_r >= final_r
            ):
                raise ValueError(
                    "partial targets require final R target strictly beyond all partial targets"
                )
            if final_r is not None and any(
                x.trigger_r >= final_r for x in mg.stop_locks
            ):
                raise ValueError("profit lock trigger must be below final target R")
            tr = mg.trailing_stop
            if (
                tr
                and tr.type == "atr"
                and not any(
                    x.id == tr.atr_id
                    and x.type == "ATR"
                    and x.timeframe in (None, self.market.timeframe)
                    for x in self.indicators
                )
            ):
                raise ValueError(
                    "trailing ATR must reference a declared execution-timeframe ATR indicator"
                )
        fixed = (
            self.risk.stop_loss.type == "fixed_points"
            or self.risk.take_profit.type == "fixed_points"
        )
        if self.schedule:
            h, m = map(int, self.schedule.candle_open_time.split(":"))
            if (h * 60 + m) * 60000 % INTERVAL_MS[self.market.timeframe]:
                raise ValueError(
                    "scheduled time must align with candle open on selected timeframe"
                )
            if self.direction != "dynamic":
                raise ValueError(
                    "scheduled candle direction requires dynamic direction"
                )
            if (
                self.entry
                or self.entries
                or self.sequence
                or self.invalidation
                or self.setups
            ):
                raise ValueError(
                    "scheduled candle direction uses its own entry trigger; use bias for shared filters, not a second entry sequence"
                )
            if (
                self.risk.point_size_source == "exchange_tick_size"
                and not self.uses_legacy_schedule()
            ):
                raise ValueError(
                    "scheduled exchange tick mode requires fixed-distance execution; use price_distance for advanced indicator rules"
                )
        else:
            if self.direction == "dynamic":
                raise ValueError("dynamic direction requires schedule")
            if self.direction == "both":
                if (
                    (self.entries is None and self.setups is None)
                    or self.entry is not None
                    or self.sequence
                    or self.invalidation
                ):
                    raise ValueError(
                        "both requires directional entries or setups; no common entry, sequence or invalidation"
                    )
            elif self.setups is not None:
                raise ValueError("setups require direction both")
            elif self.entries is not None:
                raise ValueError("directional entries require direction both")
            elif self.entry is None and not self.sequence:
                raise ValueError("entry or sequence required")
        if fixed:
            if self.risk.point_size_source is None:
                raise ValueError("explicit point size source required")
            if self.risk.point_size_source == "exchange_tick_size" and any(
                x.type == "fixed_points" and not x.value.is_integer()
                for x in (self.risk.stop_loss, self.risk.take_profit)
            ):
                raise ValueError("exchange ticks require whole units")
            if (self.risk.point_size_source == "manual") != (
                self.risk.point_size is not None
            ):
                raise ValueError(
                    "manual requires point_size; exchange_tick_size must not supply point_size"
                )
        elif (
            self.risk.point_size_source is not None or self.risk.point_size is not None
        ):
            raise ValueError("point size requires fixed points")
        pips = any(
            x.type == "fixed_pips" for x in (self.risk.stop_loss, self.risk.take_profit)
        )
        if pips != (self.risk.pip_size is not None):
            raise ValueError("fixed_pips require explicit pip_size; otherwise omit it")
        base = INTERVAL_MS[self.market.timeframe]
        for item in [*self.indicators, *self.all_steps()]:
            tf = INTERVAL_MS[item.timeframe or self.market.timeframe]
            if tf < base or tf % base:
                raise ValueError(
                    "indicator/event timeframe must be an integer multiple of execution timeframe"
                )
        allowed = {"open", "high", "low", "close", "volume"} | htf_field_keys(
            self.market.timeframe
        )
        for ind in self.indicators:
            if ind.id in allowed:
                raise ValueError(f"duplicate/reserved indicator {ind.id}")
            allowed.update(indicator_keys(ind))

        def walk(group, depth=0):
            if depth > 5:
                raise ValueError("condition nesting too deep")
            if group.mode == "not" and len(group.conditions) != 1:
                raise ValueError("not requires one condition")
            for c in group.conditions:
                if isinstance(c, ConditionGroup):
                    walk(c, depth + 1)
                elif operand_parts(c.left)[0] not in allowed or (
                    isinstance(c.right, str)
                    and operand_parts(c.right)[0] not in allowed
                ):
                    raise ValueError("unknown condition operand")

        if self.position_exit:
            for g in (self.position_exit.long, self.position_exit.short):
                if g:
                    walk(g)
        if self.bias:
            walk(self.bias)
        if self.entry:
            walk(self.entry)
        if self.entries:
            walk(self.entries.long)
            walk(self.entries.short)
        if self.risk.stop_loss.short_reference is not None and not self.setups:
            raise ValueError("short_reference requires separate long and short setups")

        def validate_sequence(sequence, invalidation, side=None):
            refs = {}

            def ref(value, kind=None):
                if not value or not value.startswith("$") or "." not in value:
                    raise ValueError("invalid event reference")
                key, field = value[1:].split(".", 1)
                if (
                    field not in refs.get(key, set())
                    or (kind == "zone" and field != "zone")
                    or (kind == "number" and field == "zone")
                ):
                    raise ValueError(f"unknown or incompatible reference {value}")

            for event in sequence:
                if event.id in refs:
                    raise ValueError("duplicate event id")
                if event.event in ("zone_retest", "level_retest"):
                    ref(
                        event.reference,
                        "zone" if event.event == "zone_retest" else "number",
                    )
                elif event.reference is not None:
                    raise ValueError("unexpected event reference")
                refs[event.id] = EVENT_OUTPUTS[event.event]
            if self.risk.stop_loss.type == "reference_level":
                sl = self.risk.stop_loss
                ref(
                    sl.short_reference
                    if side == "short" and sl.short_reference is not None
                    else sl.reference,
                    "number",
                )
            if self.risk.take_profit.type == "reference_level":
                ref(self.risk.take_profit.reference, "number")
            if invalidation:
                ref(invalidation.reference, "number")
                tf = INTERVAL_MS[invalidation.timeframe or self.market.timeframe]
                if tf < base or tf % base:
                    raise ValueError(
                        "invalidation timeframe must be an integer multiple of execution timeframe"
                    )

        if self.setups:
            for name in ("long", "short"):
                setup = getattr(self.setups, name)
                validate_sequence(setup.sequence, setup.invalidation, name)
        else:
            validate_sequence(self.sequence, self.invalidation)
        if (
            self.risk.stop_loss.type == "atr" or self.risk.take_profit.type == "atr"
        ) and not any(x.type == "ATR" for x in self.indicators):
            raise ValueError("ATR stop requires ATR indicator")
        if (
            self.risk.stop_loss.type == "atr" or self.risk.take_profit.type == "atr"
        ) and next(x for x in self.indicators if x.type == "ATR").timeframe not in (
            None,
            self.market.timeframe,
        ):
            raise ValueError(
                "ATR stop requires first ATR indicator on execution timeframe"
            )
        return self


class Candle(StrictModel):
    timestamp: int = Field(ge=0)  # UTC epoch milliseconds; candle OPEN time
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(ge=0)

    @model_validator(mode="after")
    def check(self):
        if self.high < max(self.open, self.close, self.low) or self.low > min(
            self.open, self.close
        ):
            raise ValueError("invalid OHLC")
        return self


class Settings(StrictModel):
    initial_capital: float = Field(default=10000, gt=0, le=1e9)
    fee_bps: float = Field(default=4, ge=0, le=100)
    slippage_bps: float = Field(default=2, ge=0, le=100)


class DataRequest(StrictModel):
    source: Literal["demo", "binance", "bybit", "inline", "binance_cache"] = "demo"
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    count: int = Field(default=2000, ge=50, le=250000)
    candles: list[Candle] | None = Field(default=None, max_length=50000)

    @model_validator(mode="after")
    def check(self):
        if self.source == "inline" and not self.candles:
            raise ValueError("inline candles required")
        if self.source != "inline" and self.candles is not None:
            raise ValueError("candles only valid with inline source")
        if self.source not in ("binance", "binance_cache") and self.count > 50000:
            raise ValueError("this data source is capped at 50000 candles")
        if self.source in ("binance", "bybit", "binance_cache") and (
            self.start_ms is None or self.end_ms is None or self.end_ms <= self.start_ms
        ):
            raise ValueError("exchange requires ordered start/end milliseconds")
        return self


class BacktestRequest(StrictModel):
    strategy: Strategy
    data: DataRequest = Field(default_factory=DataRequest)
    settings: Settings = Field(default_factory=Settings)

    @model_validator(mode="after")
    def check_exchange(self):
        if (
            self.strategy.risk.point_size_source == "exchange_tick_size"
            and self.data.source == "bybit"
        ):
            raise ValueError("Binance tick size cannot be used with Bybit data")
        return self


def append_entry_filter(data, condition):
    """Compose a shared filter with each side, preserving original conditions."""

    def conjunction(group):
        return {"mode": "all", "conditions": ([group] if group else []) + [condition]}

    if data.get("entries") is not None:
        data["entries"] = {
            side: conjunction(group) for side, group in data["entries"].items()
        }
    else:
        data["entry"] = conjunction(data.get("entry"))
    return data
