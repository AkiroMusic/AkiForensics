"""Deterministic RX review workflow: offers, projections, scope comparison.

No hidden orchestration: an offer requires a supported finding, a fixed
template and an evidence reason. Comparisons are only attempted when the
engine and human measured the same object; screenshots can never upgrade a
comparison beyond indicative.
"""

from __future__ import annotations

import uuid

from .models import (CaseSnapshot, ComparisonResult, ConfirmedObservation,
                     ReviewOffer, ScopedMeasurement, TaskSpec)

SUPPORTED_KINDS = ("rx_spectral",)
MAX_AUTO_REVIEWS = 3

RX_INSTRUCTIONS = [
    "打开工作台提供的托管音频副本，选中卡片标注的区间（整段，不要改选）。",
    "Spectrogram：FFT Size = 8192，Window = Hann，截图需包含时间轴与频率轴刻度。",
    "Spectrum Analyzer：分别对 L / R 声道做整段平均，各截一张图，设置必须入镜。",
    "记录你在全频段看到的所有明显频率边界或异常；看不清的项保留为“无法读取”。",
    "该测量只记录边界位置与稳定性，不用于区分编码器低通与均衡器/母带低通。",
]

RX_SETTINGS = {"fft_size": 8192, "window": "hann",
               "channels": "L/R separately", "display": "full band"}

DEFAULT_TOLERANCE_HZ = 200.0


def offer_next(snapshot: CaseSnapshot) -> ReviewOffer | None:
    """Offer an RX review only when a supported finding needs confirmation."""
    if snapshot.analysis is None:
        return None
    legs = (snapshot.analysis.legacy_assessment or {}).get("legs") or {}
    spectral = (legs.get("spectral") or {}).get("verdict")
    if spectral != "lossy_source_fingerprint":
        return None
    scopes = [s for s in snapshot.analysis.candidate_scopes
              if s.algorithm == "spectral_cutoff"]
    if not scopes:
        return None
    scope = scopes[0]
    return ReviewOffer(
        kind="rx_spectral", finding_id="hf_boundary",
        interval_start_s=scope.start_sample / scope.sample_rate,
        interval_end_s=scope.end_sample / scope.sample_rate,
        reason="自动频谱检测到一个稳定的高频边界，值得用独立工具确认其位置与稳定性")


def build_spec(snapshot: CaseSnapshot, finding_id: str) -> TaskSpec:
    if finding_id != "hf_boundary":
        raise ValueError(f"unsupported finding {finding_id}")
    offer = offer_next(snapshot)
    if offer is None:
        raise ValueError("no supported review offer for this case")
    return TaskSpec(kind="rx_spectral", source_asset_id=snapshot.source.id,
                    interval_start_s=offer.interval_start_s,
                    interval_end_s=offer.interval_end_s,
                    settings=dict(RX_SETTINGS), finding_id=finding_id,
                    mode=snapshot.mode)


def compare_scope(engine: ScopedMeasurement, observation: ConfirmedObservation,
                  *, human_scope=None,
                  tolerance: float | None = DEFAULT_TOLERANCE_HZ
                  ) -> ComparisonResult:
    """Compare only same-object measurements. Anything else is not_comparable."""
    obs = observation.observation
    common = {"comparison_id": uuid.uuid4(), "engine": engine,
              "human": observation, "tolerance": tolerance}
    if obs.outcome != "value" or obs.value is None:
        return ComparisonResult(result="not_comparable", strength="descriptive",
                                reason=f"observation outcome is {obs.outcome}, "
                                       "no numeric comparison possible", **common)
    if human_scope is None:
        return ComparisonResult(result="not_comparable", strength="indicative",
                                reason="human measurement scope is unknown; "
                                       "cannot confirm same interval/channel",
                                **common)
    if (human_scope.start_sample != engine.scope.start_sample
            or human_scope.end_sample != engine.scope.end_sample):
        return ComparisonResult(result="not_comparable", strength="indicative",
                                reason="interval differs from the engine scope",
                                **common)
    if human_scope.channel_selector != engine.scope.channel_selector:
        return ComparisonResult(
            result="not_comparable", strength="indicative",
            reason=(f"channel differs ({engine.scope.channel_selector} vs "
                    f"{human_scope.channel_selector}); mono downmix and "
                    "single-channel readings are different objects"),
            **common)
    if obs.reading_method == "user_note":
        return ComparisonResult(result="not_comparable", strength="descriptive",
                                reason="no instrument reading; note only", **common)
    if tolerance is None:
        return ComparisonResult(result="not_comparable", strength="indicative",
                                reason="no documented tolerance for this feature",
                                **common)
    delta = abs(engine.value - obs.value) if engine.value is not None else None
    if delta is None:
        return ComparisonResult(result="not_comparable", strength="indicative",
                                reason="engine value unknown", **common)
    result = "consistent" if delta <= tolerance else "conflicting"
    strength = ("indicative" if obs.reading_method == "screen_display"
                else "descriptive")
    reason = (f"|engine - human| = {delta:.1f} Hz within ±{tolerance:.0f} Hz"
              if result == "consistent" else
              f"|engine - human| = {delta:.1f} Hz exceeds ±{tolerance:.0f} Hz")
    return ComparisonResult(result=result, strength=strength, reason=reason,
                            **common)
