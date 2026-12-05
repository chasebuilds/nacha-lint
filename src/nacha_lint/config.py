"""Validator configuration. Everything that changes over time or between banks lives here."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from nacha_lint.findings import CHECKS, SEVERITIES
from nacha_lint.money import parse_dollars


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class SecRule:
    max_addenda: int
    addenda_type: str = "05"
    addenda_count_field: bool = False


@dataclass(frozen=True)
class TxCode:
    account: str  # checking, savings, or whatever the allowlist says (gl, loan)
    direction: str  # credit or debit
    kind: str  # live, prenote, zero


def _codes(account: str, base: int) -> dict[str, TxCode]:
    return {
        f"{base + 2}": TxCode(account, "credit", "live"),
        f"{base + 3}": TxCode(account, "credit", "prenote"),
        f"{base + 4}": TxCode(account, "credit", "zero"),
        f"{base + 7}": TxCode(account, "debit", "live"),
        f"{base + 8}": TxCode(account, "debit", "prenote"),
        f"{base + 9}": TxCode(account, "debit", "zero"),
    }


STANDARD_TX_CODES: dict[str, TxCode] = {**_codes("checking", 20), **_codes("savings", 30)}

DEFAULT_SEC_RULES: dict[str, SecRule] = {
    "PPD": SecRule(max_addenda=1),
    "CCD": SecRule(max_addenda=1),
    "WEB": SecRule(max_addenda=1),
    "TEL": SecRule(max_addenda=0),
    "CTX": SecRule(max_addenda=9999, addenda_count_field=True),
}

# Placeholder, not a statement of the current rule. Set it to the limit your ODFI gives you.
DEFAULT_SAME_DAY_LIMIT_CENTS = 100_000_000

SAME_DAY_MODES = ("auto", "always", "never")


@dataclass
class Config:
    sec_rules: dict[str, SecRule] = field(default_factory=lambda: dict(DEFAULT_SEC_RULES))
    extra_tx_codes: dict[str, TxCode] = field(default_factory=dict)
    same_day_limit_cents: int = DEFAULT_SAME_DAY_LIMIT_CENTS
    same_day: str = "auto"
    zero_dollar_secs: tuple[str, ...] = ("CCD", "CTX")
    severity: dict[str, str] = field(default_factory=dict)

    def tx_code(self, code: str) -> TxCode | None:
        return STANDARD_TX_CODES.get(code) or self.extra_tx_codes.get(code)

    def severity_for(self, check_id: str) -> str:
        return self.severity.get(check_id, CHECKS[check_id].severity)


def config_from_dict(data: dict) -> Config:
    cfg = Config()
    same_day = data.get("same_day", {})
    if "mode" in same_day:
        if same_day["mode"] not in SAME_DAY_MODES:
            raise ConfigError(f"same_day.mode must be one of {SAME_DAY_MODES}")
        cfg.same_day = same_day["mode"]
    if "limit" in same_day:
        cfg.same_day_limit_cents = parse_dollars(str(same_day["limit"]))
    for sec, rule in data.get("sec", {}).items():
        if not isinstance(rule, dict):
            raise ConfigError(f"sec.{sec} must be a table")
        base = cfg.sec_rules.get(sec, SecRule(max_addenda=1))
        cfg.sec_rules[sec] = SecRule(
            max_addenda=int(rule.get("max_addenda", base.max_addenda)),
            addenda_type=str(rule.get("addenda_type", base.addenda_type)),
            addenda_count_field=bool(rule.get("addenda_count_field", base.addenda_count_field)),
        )
    for code, spec in data.get("transaction_codes", {}).items():
        if len(code) != 2 or not code.isascii() or not code.isdigit():
            raise ConfigError(f"transaction code {code!r} must be two digits")
        direction = spec.get("direction")
        kind = spec.get("kind", "live")
        if direction not in ("credit", "debit") or kind not in ("live", "prenote", "zero"):
            raise ConfigError(f"transaction_codes.{code}: bad direction or kind")
        cfg.extra_tx_codes[code] = TxCode(str(spec.get("account", "other")), direction, kind)
    if "zero_dollar_secs" in data:
        cfg.zero_dollar_secs = tuple(data["zero_dollar_secs"])
    for check_id, level in data.get("severity", {}).items():
        if check_id not in CHECKS:
            raise ConfigError(f"unknown check id {check_id!r}")
        if level not in (*SEVERITIES, "off"):
            raise ConfigError(f"severity for {check_id} must be error, warning, info or off")
        cfg.severity[check_id] = level
    return cfg


def load_config(path: str | Path) -> Config:
    with open(path, "rb") as fh:
        try:
            data = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{path}: {exc}") from None
    return config_from_dict(data)
