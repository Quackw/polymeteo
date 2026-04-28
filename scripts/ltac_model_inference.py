#!/usr/bin/env python3
"""
Artifact-driven LTAC checkpoint model loading and inference helpers.
"""

from __future__ import annotations

import hashlib
import os
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from scripts.ltac_runtime_paths import CHECKPOINT_MODELS_DIR


TARGET = "tmax_c"


class ModelInferenceError(RuntimeError):
    def __init__(
        self,
        status: str,
        reason: str,
        *,
        checkpoint_hour: Optional[int] = None,
        artifact_path: Optional[Path] = None,
        details: Optional[Dict[str, object]] = None,
    ) -> None:
        super().__init__(f"{status}: {reason}")
        self.status = status
        self.reason = reason
        self.checkpoint_hour = checkpoint_hour
        self.artifact_path = artifact_path
        self.details = details or {}


@dataclass
class LoadedCheckpointArtifact:
    checkpoint_hour: int
    artifact_path: Path
    artifact: Dict[str, object]
    artifact_hash: str
    model_version: str


def checkpoint_models_dir() -> Path:
    override = os.environ.get("LTAC_MODEL_CHECKPOINTS_DIR")
    return Path(override).expanduser() if override else CHECKPOINT_MODELS_DIR


def checkpoint_artifact_path(checkpoint_hour: int) -> Path:
    return checkpoint_models_dir() / f"ltac_model_{checkpoint_hour:02d}.pkl"


def artifact_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def artifact_version_label(
    checkpoint_hour: int,
    artifact: Dict[str, object],
    artifact_hash: str,
) -> str:
    base_name = str(artifact.get("model_name", "unknown_model"))
    checkpoint_local = str(artifact.get("checkpoint_local", f"{checkpoint_hour:02d}:00")).replace(":", "")
    train_end = str(artifact.get("train_end", "unknown_train_end"))
    return f"{base_name}__ckpt_{checkpoint_local}__trainend_{train_end}__sha256_{artifact_hash[:12]}"


def _require_dict_artifact(obj: object, checkpoint_hour: int, artifact_path: Path) -> Dict[str, object]:
    if not isinstance(obj, dict):
        raise ModelInferenceError(
            "model_unavailable",
            f"checkpoint artifact is not a dict for {checkpoint_hour:02d}:00",
            checkpoint_hour=checkpoint_hour,
            artifact_path=artifact_path,
            details={"artifact_python_type": type(obj).__name__},
        )
    return obj


def load_checkpoint_artifact(checkpoint_hour: int) -> LoadedCheckpointArtifact:
    artifact_path = checkpoint_artifact_path(checkpoint_hour)
    if not artifact_path.exists():
        raise ModelInferenceError(
            "model_unavailable",
            f"checkpoint artifact missing for {checkpoint_hour:02d}:00",
            checkpoint_hour=checkpoint_hour,
            artifact_path=artifact_path,
        )
    try:
        with artifact_path.open("rb") as fh:
            artifact = _require_dict_artifact(pickle.load(fh), checkpoint_hour, artifact_path)
    except ModelInferenceError:
        raise
    except Exception as exc:
        raise ModelInferenceError(
            "model_unavailable",
            f"failed to load checkpoint artifact for {checkpoint_hour:02d}:00: {exc}",
            checkpoint_hour=checkpoint_hour,
            artifact_path=artifact_path,
            details={"exception_type": type(exc).__name__},
        ) from exc

    required_keys = {"artifact_type", "model_name", "features", "metrics"}
    missing = sorted(required_keys - set(artifact))
    if missing:
        raise ModelInferenceError(
            "model_unavailable",
            f"checkpoint artifact missing required keys: {', '.join(missing)}",
            checkpoint_hour=checkpoint_hour,
            artifact_path=artifact_path,
        )
    artifact_hash = artifact_sha256(artifact_path)
    model_version = artifact_version_label(checkpoint_hour, artifact, artifact_hash)
    return LoadedCheckpointArtifact(
        checkpoint_hour=checkpoint_hour,
        artifact_path=artifact_path,
        artifact=artifact,
        artifact_hash=artifact_hash,
        model_version=model_version,
    )


def artifact_metrics_frame(checkpoint_hour: int, artifact: Dict[str, object]) -> pd.DataFrame:
    metrics = artifact.get("metrics", {})
    return pd.DataFrame(
        [
            {
                "checkpoint_local": f"{checkpoint_hour:02d}:00",
                "forecast_hour_local": checkpoint_hour,
                "model": artifact.get("model_name"),
                "mae_c": float(metrics.get("mae_c", np.nan)),
                "rmse_c": float(metrics.get("rmse_c", np.nan)),
                "bias_c": float(metrics.get("bias_c", np.nan)),
                "medae_c": float(metrics.get("medae_c", np.nan)),
            }
        ]
    )


def _normalize_month_mapping(mapping: Dict[object, object]) -> Dict[int, float]:
    normalized: Dict[int, float] = {}
    for key, value in mapping.items():
        try:
            normalized[int(key)] = float(value)
        except Exception:
            continue
    return normalized


def _missing_features(frame: pd.DataFrame, features: Sequence[str]) -> Sequence[str]:
    return [feature for feature in features if feature not in frame.columns]


def predict_from_checkpoint_artifact(
    checkpoint_hour: int,
    artifact: Dict[str, object],
    frame: pd.DataFrame,
) -> np.ndarray:
    features = list(artifact.get("features", []))
    missing_features = _missing_features(frame, features)
    if missing_features:
        raise ModelInferenceError(
            "inference_failed",
            f"feature frame missing required columns for {checkpoint_hour:02d}:00: {', '.join(missing_features[:12])}",
            checkpoint_hour=checkpoint_hour,
            details={"missing_features": missing_features},
        )

    artifact_type = str(artifact.get("artifact_type"))
    model_name = str(artifact.get("model_name"))
    metrics = artifact.get("metrics", {})
    global_median = float(metrics.get("mae_c", np.nan))
    del global_median  # explicit: serialized artifacts should not infer from benchmark metrics

    try:
        if artifact_type == "baseline_monthly_climatology":
            monthly_medians = _normalize_month_mapping(artifact.get("monthly_medians", {}))
            fallback_global = float(np.nanmedian(list(monthly_medians.values()))) if monthly_medians else np.nan
            return frame["month"].map(monthly_medians).fillna(fallback_global).to_numpy(dtype=float)

        if artifact_type == "baseline_persistence":
            fallback_global = float(artifact.get("fallback_global_median", np.nan))
            return frame["prev_day_tmax_c"].fillna(fallback_global).to_numpy(dtype=float)

        if artifact_type == "baseline_hour_anchor":
            anchor_col = str(artifact.get("anchor_col"))
            if anchor_col not in frame.columns:
                raise ModelInferenceError(
                    "inference_failed",
                    f"anchor column `{anchor_col}` missing for {checkpoint_hour:02d}:00 inference",
                    checkpoint_hour=checkpoint_hour,
                    details={"anchor_col": anchor_col},
                )
            residual_by_month = _normalize_month_mapping(artifact.get("residual_by_month", {}))
            residual_global = float(artifact.get("residual_global", 0.0))
            return (
                frame[anchor_col]
                + frame["month"].map(residual_by_month).fillna(residual_global)
            ).to_numpy(dtype=float)

        if artifact_type == "sklearn_pipeline":
            pipeline = artifact.get("pipeline")
            if pipeline is None:
                raise ModelInferenceError(
                    "model_unavailable",
                    f"serialized pipeline missing for {checkpoint_hour:02d}:00",
                    checkpoint_hour=checkpoint_hour,
                )
            return np.asarray(pipeline.predict(frame[features]), dtype=float)

        raise ModelInferenceError(
            "model_unavailable",
            f"unsupported artifact_type `{artifact_type}` for model `{model_name}`",
            checkpoint_hour=checkpoint_hour,
        )
    except ModelInferenceError:
        raise
    except Exception as exc:
        raise ModelInferenceError(
            "inference_failed",
            f"artifact inference failed for {checkpoint_hour:02d}:00: {exc}",
            checkpoint_hour=checkpoint_hour,
            details={
                "artifact_type": artifact_type,
                "model_name": model_name,
                "exception_type": type(exc).__name__,
            },
        ) from exc


def interval_from_artifact_quantiles(
    artifact: Dict[str, object],
    base_forecast: float,
    *,
    scale: float = 1.0,
) -> Tuple[float, float]:
    quantiles = artifact.get("interval_residual_quantiles", {})
    q10 = quantiles.get("q10")
    q90 = quantiles.get("q90")
    if q10 is None or q90 is None:
        raise ModelInferenceError(
            "model_unavailable",
            "artifact is missing interval_residual_quantiles",
            details={"available_keys": sorted(artifact.keys())},
        )
    lower = float(base_forecast + float(q10) * scale)
    upper = float(base_forecast + float(q90) * scale)
    return (round(min(lower, upper), 1), round(max(lower, upper), 1))


def feature_source_columns(frame: pd.DataFrame) -> Sequence[str]:
    return [col for col in frame.columns if col in {"source", "aux_source"}]


def input_sources_used(frame: pd.DataFrame) -> Sequence[str]:
    values = []
    for column in feature_source_columns(frame):
        values.extend(frame[column].dropna().astype(str).tolist())
    return sorted({value for value in values if value and value.lower() != "nan"})
