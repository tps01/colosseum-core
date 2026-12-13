"""WATS WSJF JSON report generation and metadata merge."""

from __future__ import annotations

import getpass
import json
import re
import shutil
import socket
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from colosseum.context import RuntimeContext
    from colosseum.database.manager import MeasurementRecord, VerificationRecord
    from colosseum.results.aggregation import ResultAggregator

_WATS_START_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$",
)

# Client MaxLength (tighter of WSJF converter and WATS Client API).
_MAX_STRING_MEAS = 100
_MAX_UNIT = 20
_MAX_PART_SN_REV_STATION = 50
_MAX_USER_LOCATION_PURPOSE = 100
_MAX_UUT_COMMENT = 1000
_MAX_MISC_DESCRIPTION = 50
_MAX_MISC_TEXT = 100
_MAX_PART_TYPE = 50
_MAX_SEQ_PATH = 500
_MAX_SEQ_NAME = 200
_MAX_SEQ_VERSION = 30
_MAX_STEP_NAME = 100
_MAX_TS_GUID = 30
_MAX_REPORT_TEXT = 5000


@dataclass
class _ClipEvent:
    path: str
    original: str

    @property
    def original_len(self) -> int:
        return len(self.original)


@dataclass
class _ClipLog:
    events: list[_ClipEvent] = field(default_factory=list)

    def record(self, event: _ClipEvent) -> None:
        self.events.append(event)

    def extend(self, events: list[_ClipEvent]) -> None:
        self.events.extend(events)

    def summary(self) -> str:
        return ", ".join(f"{event.path}={event.original_len}" for event in self.events)


def _clip(
    value: object | None,
    max_len: int,
    *,
    path: str,
    events: list[_ClipEvent],
) -> str | None:
    """Return a hard-prefix clip of ``value``, recording overflow on ``events``."""
    if value is None:
        return None
    text = str(value)
    if len(text) <= max_len:
        return text
    events.append(_ClipEvent(path, text))
    return text[:max_len]


def _clip_str(
    value: object,
    max_len: int,
    *,
    path: str,
    events: list[_ClipEvent],
) -> str:
    clipped = _clip(value, max_len, path=path, events=events)
    return clipped if clipped is not None else ""


def _merge_report_text(existing: str, events: list[_ClipEvent]) -> str | None:
    if not existing and not events:
        return None
    parts: list[str] = []
    if existing:
        parts.append(existing)
    for event in events:
        parts.append(f"{event.path}: {event.original}")
    return "\n".join(parts)[:_MAX_REPORT_TEXT]

STRING_METADATA_KEYS = frozenset(
    {
        "location",
        "process_code",
        "process_name",
        "revision",
        "serial_number",
        "test_intent",
        "user_name",
        "uut",
        "wats_folder",
        "report_text",
        "seq_version",
        "batch_serial",
        "fixture_id",
        "comment",
    },
)
COMPLEX_METADATA_KEYS = frozenset({"misc_infos", "sub_units"})
KNOWN_METADATA_KEYS = STRING_METADATA_KEYS | COMPLEX_METADATA_KEYS

_UUT_FIELD_MAP = (
    ("batchSN", "batch_serial"),
    ("fixtureId", "fixture_id"),
    ("comment", "comment"),
)


def format_wats_start(dt: datetime) -> str:
    """Format timezone-aware datetime as WATS ``start`` (offset with colon)."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("WATS start time requires a timezone-aware datetime")
    offset = dt.utcoffset()
    if offset is None:
        raise ValueError("WATS start time requires a timezone-aware datetime")
    wall = dt.strftime("%Y-%m-%dT%H:%M:%S")
    total_seconds = int(offset.total_seconds())
    sign = "+" if total_seconds >= 0 else "-"
    total_seconds = abs(total_seconds)
    hours, remainder = divmod(total_seconds, 3600)
    minutes = remainder // 60
    return f"{wall}{sign}{hours:02d}:{minutes:02d}"


def _coerce_metadata_value(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _normalize_misc_infos(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [
        {
            "description": str(item.get("description", "")),
            "text": item.get("text"),
            "numeric": item.get("numeric"),
        }
        for item in value
        if isinstance(item, dict)
    ]


def _normalize_sub_units(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    return [
        {
            "partType": str(item.get("partType", item.get("part_type", ""))),
            "pn": str(item.get("pn", "")),
            "rev": str(item.get("rev", "")),
            "sn": str(item.get("sn", "")),
        }
        for item in value
        if isinstance(item, dict)
    ]


def normalize_metadata_dict(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if key in STRING_METADATA_KEYS:
            out[key] = _coerce_metadata_value(value)
        elif key == "misc_infos":
            normalized = _normalize_misc_infos(value)
            if normalized:
                out[key] = normalized
        elif key == "sub_units":
            normalized = _normalize_sub_units(value)
            if normalized:
                out[key] = normalized
    return out


def extract_colosseum_metadata_from_config(ctx: RuntimeContext) -> dict[str, Any]:
    if ctx.config is None:
        return {}
    section = ctx.config.get_section("colosseum.metadata")
    if not isinstance(section, dict):
        return {}
    return normalize_metadata_dict(section)


def metadata_sources_label(ctx: RuntimeContext) -> str:
    sources: list[str] = []
    if ctx.metadata_path:
        sources.append(f"yaml={ctx.metadata_path}")
    if extract_colosseum_metadata_from_config(ctx):
        sources.append("[colosseum.metadata]")
    return ", ".join(sources) if sources else "defaults (no metadata YAML or [colosseum.metadata])"


def default_wats_metadata() -> dict[str, str]:
    return {
        "location": "",
        "process_code": "",
        "process_name": "",
        "revision": "",
        "serial_number": "",
        "test_intent": "",
        "user_name": getpass.getuser(),
        "uut": "",
        "wats_folder": "",
        "report_text": "",
        "seq_version": "",
        "batch_serial": "",
        "fixture_id": "",
        "comment": "",
        "machine_name": socket.gethostname(),
    }


def merge_wats_metadata(ctx: RuntimeContext) -> dict[str, Any]:
    merged: dict[str, Any] = dict(default_wats_metadata())
    merged.update(extract_colosseum_metadata_from_config(ctx))
    merged.update(ctx.metadata_yaml)
    return merged


def wats_export_enabled(ctx: RuntimeContext) -> bool:
    if ctx.no_artifacts or ctx.output_dir is None:
        return False
    return "wats" in ctx.enabled_reports


def _wats_status(status: str) -> str:
    if status == "PASS":
        return "P"
    if status == "ERROR":
        return "E"
    return "F"


def _overall_wats_result(
    verifications: list[VerificationRecord],
    aggregator: ResultAggregator,
) -> str:
    if aggregator.suite_error or aggregator.teardown_failed:
        return "E"
    if aggregator.has_required_procedural_command_error():
        return "E"
    if any(not row.optional and row.status == "ERROR" for row in verifications):
        return "E"
    if not aggregator.overall_pass():
        return "F"
    return "P"


def _build_units_lookup(
    measurements: list[MeasurementRecord],
) -> tuple[dict[tuple[str, str, str], str], dict[str, str]]:
    by_triple: dict[tuple[str, str, str], str] = {}
    by_key: dict[str, str] = {}
    for row in measurements:
        unit = row.units or ""
        by_triple[(row.domain, row.command, row.key)] = unit
        if unit:
            by_key[row.key] = unit
    return by_triple, by_key


def _units_for(
    row: VerificationRecord,
    by_triple: dict[tuple[str, str, str], str],
    by_key: dict[str, str],
) -> str:
    return by_triple.get((row.domain, row.command, row.key), by_key.get(row.key, ""))


def _parse_timestamp(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _step_timings(verifications: list[VerificationRecord], started: datetime) -> list[float]:
    timings: list[float] = []
    previous = started
    for row in verifications:
        ts = _parse_timestamp(row.timestamp)
        if ts is None:
            timings.append(0.0)
            continue
        if ts.tzinfo is None and previous.tzinfo is not None:
            ts = ts.replace(tzinfo=previous.tzinfo)
        timings.append(max((ts - previous).total_seconds(), 0.0))
        previous = ts
    return timings


def _first_failure_step_id(verifications: list[VerificationRecord]) -> int | None:
    for index, row in enumerate(verifications, start=2):
        if not row.optional and row.status in ("FAIL", "ERROR", "BLOCKED"):
            return index
    return None


def _as_float(value: object) -> float:
    if isinstance(value, bool):
        raise TypeError("bool is not a numeric WATS limit")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        return float(value)
    raise TypeError(f"expected numeric WATS limit, got {type(value)!r}")


def _numeric_extra(
    compare_op: str,
    expected: object,
    tolerance: object,
) -> dict[str, Any]:
    from colosseum.decorators.tolerance import gele_limits

    if compare_op == "LOG":
        return {"compOp": "LOG", "lowLimit": None, "highLimit": None}
    if compare_op == "GELE":
        low, high = gele_limits(expected, tolerance)
        return {"compOp": "GELE", "lowLimit": low, "highLimit": high}
    return {"compOp": compare_op, "lowLimit": _as_float(expected)}


def _numeric_measurement(
    row: VerificationRecord,
    *,
    unit: str,
    events: list[_ClipEvent],
) -> dict[str, Any]:
    compare_op = row.compare_op or "GELE"
    return {
        "status": _wats_status(row.status),
        "unit": _clip_str(unit, _MAX_UNIT, path="numericMeas.unit", events=events),
        "value": float(row.actual),
        **_numeric_extra(compare_op, row.expected, row.tolerance),
    }


def _string_measurement(
    row: VerificationRecord,
    *,
    comp_op: str,
    limit: object | None,
    events: list[_ClipEvent],
) -> dict[str, Any]:
    return {
        "compOp": comp_op,
        "name": None,
        "status": _wats_status(row.status),
        "value": _clip_str(row.actual, _MAX_STRING_MEAS, path="stringMeas.value", events=events),
        "limit": _clip(limit, _MAX_STRING_MEAS, path="stringMeas.limit", events=events),
    }


def _verification_step(
    step_id: int,
    row: VerificationRecord,
    *,
    caused_failure: bool,
    unit: str,
    tot_time: float,
    clip_log: _ClipLog,
) -> dict[str, Any]:
    events: list[_ClipEvent] = []
    base: dict[str, Any] = {
        "id": step_id,
        "group": "M",
        "name": _clip_str(
            row.description or row.key or row.command,
            _MAX_STEP_NAME,
            path="name",
            events=events,
        ),
        "status": _wats_status(row.status),
        "tsGuid": _clip_str(row.key, _MAX_TS_GUID, path="tsGuid", events=events),
        "totTime": tot_time,
        "causedUUTFailure": caused_failure,
    }

    expected, actual = row.expected, row.actual
    is_num = isinstance(actual, (int, float)) and not isinstance(actual, bool)
    is_str = isinstance(actual, str)
    exp_num = isinstance(expected, (int, float)) and not isinstance(expected, bool)

    if (is_num and exp_num) or (row.compare_op == "LOG" and is_num):
        base["stepType"] = "ET_NLT"
        base["numericMeas"] = [_numeric_measurement(row, unit=unit, events=events)]
    elif is_str and isinstance(expected, str):
        base["stepType"] = "ET_SVT"
        base["stringMeas"] = [
            _string_measurement(row, comp_op="EQ", limit=expected, events=events),
        ]
    elif is_str and expected is None:
        base["stepType"] = "ET_SVT"
        base["stringMeas"] = [
            _string_measurement(row, comp_op="Log", limit=None, events=events),
        ]
    else:
        base["stepType"] = "ET_PFT"
        base["booleanMeas"] = [{"name": None, "status": _wats_status(row.status)}]

    existing = row.message if (row.message and row.status != "PASS") else ""
    report_text = _merge_report_text(existing, events)
    if report_text:
        base["reportText"] = report_text
    clip_log.extend(events)
    return base


def _misc_infos(
    ctx: RuntimeContext,
    meta: dict[str, Any],
    test_name: str,
    events: list[_ClipEvent],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {
            "description": _clip_str(
                "Colosseum Version:",
                _MAX_MISC_DESCRIPTION,
                path="miscInfos[0].description",
                events=events,
            ),
            "text": _clip(
                ctx.framework_version,
                _MAX_MISC_TEXT,
                path="miscInfos[0].text",
                events=events,
            ),
            "numeric": 0,
        },
        {
            "description": _clip_str(
                "Test Script File Version:",
                _MAX_MISC_DESCRIPTION,
                path="miscInfos[1].description",
                events=events,
            ),
            "text": _clip(test_name, _MAX_MISC_TEXT, path="miscInfos[1].text", events=events),
            "numeric": 0,
        },
    ]
    extra = meta.get("misc_infos")
    if isinstance(extra, list):
        for index, item in enumerate(extra):
            if isinstance(item, dict) and "description" in item:
                offset = index + 2
                rows.append(
                    {
                        "description": _clip_str(
                            item.get("description", ""),
                            _MAX_MISC_DESCRIPTION,
                            path=f"miscInfos[{offset}].description",
                            events=events,
                        ),
                        "text": _clip(
                            item.get("text"),
                            _MAX_MISC_TEXT,
                            path=f"miscInfos[{offset}].text",
                            events=events,
                        ),
                        "numeric": item.get("numeric"),
                    },
                )
    return rows


def _uut_payload(meta: dict[str, Any], events: list[_ClipEvent]) -> dict[str, Any]:
    uut: dict[str, Any] = {
        "user": _clip_str(
            meta.get("user_name", ""),
            _MAX_USER_LOCATION_PURPOSE,
            path="uut.user",
            events=events,
        ),
    }
    limits = {
        "batchSN": _MAX_PART_SN_REV_STATION,
        "fixtureId": _MAX_PART_SN_REV_STATION,
        "comment": _MAX_UUT_COMMENT,
    }
    for uut_key, meta_key in _UUT_FIELD_MAP:
        value = meta.get(meta_key, "")
        if value:
            uut[uut_key] = _clip_str(
                value,
                limits[uut_key],
                path=f"uut.{uut_key}",
                events=events,
            )
    return uut


def _clip_sub_units(
    sub_units: list[dict[str, str]],
    events: list[_ClipEvent],
) -> list[dict[str, str]]:
    clipped: list[dict[str, str]] = []
    for index, item in enumerate(sub_units):
        clipped.append(
            {
                "partType": _clip_str(
                    item.get("partType", ""),
                    _MAX_PART_TYPE,
                    path=f"subUnits[{index}].partType",
                    events=events,
                ),
                "pn": _clip_str(
                    item.get("pn", ""),
                    _MAX_PART_SN_REV_STATION,
                    path=f"subUnits[{index}].pn",
                    events=events,
                ),
                "rev": _clip_str(
                    item.get("rev", ""),
                    _MAX_PART_SN_REV_STATION,
                    path=f"subUnits[{index}].rev",
                    events=events,
                ),
                "sn": _clip_str(
                    item.get("sn", ""),
                    _MAX_PART_SN_REV_STATION,
                    path=f"subUnits[{index}].sn",
                    events=events,
                ),
            },
        )
    return clipped


def _wats_root(
    *,
    overall_result: str,
    tot_time: float,
    steps: list[dict[str, Any]],
    test_name: str,
    meta: dict[str, Any],
    events: list[_ClipEvent],
) -> dict[str, Any]:
    seq_version = meta.get("seq_version", "").strip() or "0.0"
    root: dict[str, Any] = {
        "id": 1,
        "group": "M",
        "stepType": "SequenceCall",
        "name": "MainSequence Callback",
        "status": overall_result,
        "totTime": tot_time,
        "causedUUTFailure": overall_result != "P",
        "steps": steps,
        "seqCall": {
            "path": _clip_str(test_name, _MAX_SEQ_PATH, path="seqCall.path", events=events),
            "name": _clip_str(test_name, _MAX_SEQ_NAME, path="seqCall.name", events=events),
            "version": _clip_str(
                seq_version,
                _MAX_SEQ_VERSION,
                path="seqCall.version",
                events=events,
            ),
        },
    }
    report_text = meta.get("report_text", "").strip()
    if report_text:
        if len(report_text) > _MAX_REPORT_TEXT:
            events.append(_ClipEvent("reportText", report_text))
        root["reportText"] = report_text[:_MAX_REPORT_TEXT]
    return root


def _wats_payload(
    *,
    overall_result: str,
    root: dict[str, Any],
    meta: dict[str, Any],
    started: datetime,
    ctx: RuntimeContext,
    test_name: str,
    clip_log: _ClipLog,
    root_events: list[_ClipEvent] | None = None,
) -> dict[str, Any]:
    events: list[_ClipEvent] = list(root_events or [])
    payload: dict[str, Any] = {
        "type": "T",
        "result": overall_result,
        "root": root,
        "pn": _clip_str(
            meta.get("uut", ""),
            _MAX_PART_SN_REV_STATION,
            path="pn",
            events=events,
        ),
        "rev": _clip_str(
            meta.get("revision", ""),
            _MAX_PART_SN_REV_STATION,
            path="rev",
            events=events,
        ),
        "sn": _clip_str(
            meta.get("serial_number", ""),
            _MAX_PART_SN_REV_STATION,
            path="sn",
            events=events,
        ),
        "processCode": meta.get("process_code", ""),
        "location": _clip_str(
            meta.get("location", ""),
            _MAX_USER_LOCATION_PURPOSE,
            path="location",
            events=events,
        ),
        "purpose": _clip_str(
            meta.get("test_intent", ""),
            _MAX_USER_LOCATION_PURPOSE,
            path="purpose",
            events=events,
        ),
        "machineName": _clip_str(
            meta.get("machine_name", ""),
            _MAX_PART_SN_REV_STATION,
            path="machineName",
            events=events,
        ),
        "start": format_wats_start(started),
        "uut": _uut_payload(meta, events),
        "miscInfos": _misc_infos(ctx, meta, test_name, events),
    }
    process_name = meta.get("process_name", "").strip()
    if process_name:
        payload["processName"] = _clip_str(
            process_name,
            _MAX_USER_LOCATION_PURPOSE,
            path="processName",
            events=events,
        )
    sub_units = meta.get("sub_units")
    if isinstance(sub_units, list) and sub_units:
        payload["subUnits"] = _clip_sub_units(sub_units, events)

    existing = str(root.get("reportText", "") or "")
    report_text = _merge_report_text(existing, events)
    if report_text:
        root["reportText"] = report_text
    clip_log.extend(events)
    return payload


def _build_wats_report(
    ctx: RuntimeContext,
    aggregator: ResultAggregator,
    verifications: list[VerificationRecord],
    measurements: list[MeasurementRecord] | None = None,
    *,
    ended_at: datetime | None = None,
) -> tuple[dict[str, Any], _ClipLog]:
    """Build the WATS JSON payload and the clip log for a completed test run."""
    clip_log = _ClipLog()
    meta = merge_wats_metadata(ctx)
    started = ctx.started_at or datetime.now(timezone.utc).astimezone()
    end = ended_at or datetime.now(timezone.utc).astimezone()
    tot_time = max((end - started).total_seconds(), 0.0)
    overall_result = _overall_wats_result(verifications, aggregator)

    by_triple, by_key = _build_units_lookup(measurements or [])
    step_timings = _step_timings(verifications, started)
    failure_step_id = _first_failure_step_id(verifications)

    root_events: list[_ClipEvent] = []
    steps = [
        _verification_step(
            offset + 2,
            row,
            caused_failure=failure_step_id == offset + 2,
            unit=_units_for(row, by_triple, by_key),
            tot_time=step_timings[offset] if offset < len(step_timings) else 0.0,
            clip_log=clip_log,
        )
        for offset, row in enumerate(verifications)
    ]

    test_name = ctx.test_case_name
    root = _wats_root(
        overall_result=overall_result,
        tot_time=tot_time,
        steps=steps,
        test_name=test_name,
        meta=meta,
        events=root_events,
    )
    payload = _wats_payload(
        overall_result=overall_result,
        root=root,
        meta=meta,
        started=started,
        ctx=ctx,
        test_name=test_name,
        clip_log=clip_log,
        root_events=root_events,
    )
    return payload, clip_log


def build_wats_report(
    ctx: RuntimeContext,
    aggregator: ResultAggregator,
    verifications: list[VerificationRecord],
    measurements: list[MeasurementRecord] | None = None,
    *,
    ended_at: datetime | None = None,
) -> dict[str, Any]:
    """Build the WATS JSON payload for a completed test run."""
    payload, _clip_log = _build_wats_report(
        ctx,
        aggregator,
        verifications,
        measurements,
        ended_at=ended_at,
    )
    return payload


def wats_filename(ctx: RuntimeContext, ended_at: datetime) -> str:
    stamp = ended_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S")
    return f"wats_{stamp}_{ctx.test_case_name}.json"


def _log_wats(output_dir: Path, ctx: RuntimeContext, level: str, message: str) -> None:
    if ctx.logger is not None and ctx.logger.handlers:
        log_fn = getattr(ctx.logger, level.lower(), None)
        if callable(log_fn):
            log_fn(message)
            return
    log_path = output_dir / "debug.log"
    if log_path.is_file():
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp} {level.upper()} [colosseum] {message}\n")


def write_wats_report(
    output_dir: Path,
    ctx: RuntimeContext,
    aggregator: ResultAggregator,
    verifications: list[VerificationRecord],
    measurements: list[MeasurementRecord] | None = None,
    commands: list[Any] | None = None,
) -> Path | None:
    """Write the WATS JSON report, or ``None`` when export is disabled."""
    _ = commands  # retained for listener signature parity; overall uses aggregator
    if not wats_export_enabled(ctx):
        _log_wats(
            output_dir,
            ctx,
            "debug",
            f"WATS export skipped (enabled_reports={sorted(ctx.enabled_reports)})",
        )
        return None

    meta = merge_wats_metadata(ctx)
    _log_wats(output_dir, ctx, "debug", f"WATS metadata sources: {metadata_sources_label(ctx)}")
    identity_keys = [
        key
        for key in ("uut", "serial_number", "revision", "process_code", "location")
        if str(meta.get(key, "")).strip()
    ]
    _log_wats(
        output_dir,
        ctx,
        "debug",
        f"WATS identity fields set: {identity_keys or '(none; best-effort defaults)'}",
    )

    ended_at = datetime.now(timezone.utc).astimezone()
    payload, clip_log = _build_wats_report(
        ctx,
        aggregator,
        verifications,
        measurements,
        ended_at=ended_at,
    )
    start = payload.get("start", "")
    if not isinstance(start, str) or not _WATS_START_RE.match(start):
        raise ValueError(f"WATS start timestamp is malformed: {start!r}")

    if clip_log.events:
        _log_wats(
            output_dir,
            ctx,
            "warning",
            f"WATS clipped fields: {clip_log.summary()}",
        )

    filename = wats_filename(ctx, ended_at)
    primary = output_dir / filename
    primary.write_text(json.dumps(payload, indent=4) + "\n", encoding="utf-8")

    folder = meta.get("wats_folder", "").strip()
    if folder:
        dest_dir = Path(folder)
        dest_dir.mkdir(parents=True, exist_ok=True)
        copy_path = dest_dir / filename
        shutil.copy2(primary, copy_path)
        _log_wats(output_dir, ctx, "info", f"Wrote WATS report: {primary} (copied to {copy_path})")
    else:
        _log_wats(output_dir, ctx, "info", f"Wrote WATS report: {primary}")

    _log_wats(
        output_dir,
        ctx,
        "debug",
        f"WATS report result={payload.get('result')} steps={len(verifications)} start={start}",
    )
    return primary
