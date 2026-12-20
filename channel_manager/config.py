"""Settings: defaults, optional channel_manager.toml, and environment overrides."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ConfigError

# Official Partner Program thresholds. Verified against YouTube Help on 2026-12-18:
#   https://support.google.com/youtube/answer/72851
#   https://support.google.com/youtube/answer/13429240
# They are settings (not code) so you can update them if YouTube changes the rules.
DEFAULT_YPP = {
    "verified_on": "2026-12-18",
    "sources": [
        "https://support.google.com/youtube/answer/72851",
        "https://support.google.com/youtube/answer/13429240",
    ],
    "early": {  # "earlier access" tier: fan funding and Shopping
        "subscribers": 500,
        "public_uploads_90d": 3,
        "watch_hours_365d": 3000,
        "shorts_views_90d": 3_000_000,
    },
    "full": {  # ad revenue sharing tier
        "subscribers": 1000,
        "public_uploads_90d": 0,
        "watch_hours_365d": 4000,
        "shorts_views_90d": 10_000_000,
    },
}


def _env(name: str) -> str | None:
    """An environment variable, treating empty values as unset.

    GitHub Actions passes unset repository variables as empty strings, so an empty
    value must fall back to the config file or the default.
    """
    value = os.environ.get(name, "").strip()
    return value or None


@dataclass(frozen=True)
class Settings:
    niche_keywords: tuple[str, ...] = ()
    region_code: str = "US"
    language: str = "en"
    timezone: str = "UTC"
    shorts_max_seconds: int = 180
    min_video_age_days: int = 7
    underperform_ratio: float = 0.5
    trend_keywords_max: int = 4
    trend_lookback_days: int = 7
    subscriber_milestones: tuple[int, ...] = (
        100, 250, 500, 750, 1000, 2500, 5000, 10000, 25000, 50000, 100000,
    )
    state_path: Path = Path("data/state.json")
    out_dir: Path = Path("out")
    ypp: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_YPP))

    @classmethod
    def load(cls, path: str | os.PathLike[str] | None = None) -> "Settings":
        config_path = Path(path or _env("CM_CONFIG") or "channel_manager.toml")
        raw: dict[str, Any] = {}
        if config_path.exists():
            try:
                raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
            except tomllib.TOMLDecodeError as exc:
                raise ConfigError(f"{config_path} is not valid TOML: {exc}") from exc

        channel = raw.get("channel", {})
        analysis = raw.get("analysis", {})
        storage = raw.get("storage", {})

        keywords = _env("CM_NICHE_KEYWORDS")
        niche = (
            tuple(k.strip() for k in keywords.split(",") if k.strip())
            if keywords is not None
            else tuple(str(k).strip() for k in channel.get("niche_keywords", []) if str(k).strip())
        )

        ypp = dict(DEFAULT_YPP)
        for tier in ("early", "full"):
            if tier in raw.get("ypp", {}):
                ypp[tier] = {**DEFAULT_YPP[tier], **raw["ypp"][tier]}

        settings = cls(
            niche_keywords=niche,
            region_code=(_env("CM_REGION") or channel.get("region_code", "US")).upper(),
            language=_env("CM_LANGUAGE") or channel.get("language", "en"),
            timezone=_env("CM_TIMEZONE") or channel.get("timezone", "UTC"),
            shorts_max_seconds=int(analysis.get("shorts_max_seconds", 180)),
            min_video_age_days=int(analysis.get("min_video_age_days", 7)),
            underperform_ratio=float(analysis.get("underperform_ratio", 0.5)),
            trend_keywords_max=int(analysis.get("trend_keywords_max", 4)),
            trend_lookback_days=int(analysis.get("trend_lookback_days", 7)),
            subscriber_milestones=tuple(
                int(m) for m in analysis.get("subscriber_milestones", cls.subscriber_milestones)
            ),
            state_path=Path(_env("CM_STATE_PATH") or storage.get("state_path", "data/state.json")),
            out_dir=Path(_env("CM_OUT_DIR") or storage.get("out_dir", "out")),
            ypp=ypp,
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ConfigError(f"Unknown timezone {self.timezone!r}. Use a name like 'Asia/Karachi'.") from exc
        if len(self.region_code) != 2:
            raise ConfigError("region_code must be a two-letter ISO country code such as 'US' or 'PK'.")
        if not 0 < self.underperform_ratio < 1:
            raise ConfigError("underperform_ratio must be between 0 and 1.")
        if self.shorts_max_seconds < 60:
            raise ConfigError("shorts_max_seconds must be at least 60.")
