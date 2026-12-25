"""Persist decorated call results as SQLite measurement rows."""

from __future__ import annotations

from dataclasses import dataclass
from functools import wraps
from inspect import signature
from typing import TYPE_CHECKING, Any, ClassVar, Literal, TypeVar, overload

from colosseum.config.parameters import coerce_optional_kwarg
from colosseum.database import MeasurementRow

from ._common import (
    _should_skip,
    bind_dry_run_policy,
    forwarded_kwargs,
    merge_call_parameters,
    missing_key_guidance,
    publish_optional_parameter,
    resolve_auto_key,
    resolve_command,
    resolve_domain,
)
from ._dry_run import finish_dry_run_missing_key
from ._kernel import log_evidence, log_evidence_error, record_error_event, short_repr
from ._pipeline import EarlyReturn, Identity, PreparedCall, run_decorated_call
from ._typing import ParamSpec
from .command import COLOSSEUM_DECORATOR, CommandResult

if TYPE_CHECKING:
    from collections.abc import Callable

    from colosseum.context import RuntimeContext

P = ParamSpec("P")
R = TypeVar("R")


class MeasurementKeyError(RuntimeError):
    """Raised when a measurement is missing ``key=`` or duplicates an existing key."""


@dataclass
class _MeasurementBinding:
    kind: ClassVar[Literal["measurement"]] = "measurement"
    domain: str
    command: str
    func: Callable[..., Any]
    dry_run: object
    multi_row: bool
    wrapper_keywords: frozenset[str]

    def should_skip(self, ctx: RuntimeContext) -> bool:
        return _should_skip(ctx, self.kind)

    def resolve_identity(self, ctx: RuntimeContext, kwargs: dict[str, Any]) -> Identity:
        key, injected = resolve_auto_key(ctx, kwargs, family="measurement")
        key_text = "" if not key else str(key)
        return Identity(key=key, key_text=key_text, injected=injected)

    def before_dry_run(
        self,
        ctx: RuntimeContext,
        identity: Identity,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> EarlyReturn | None:
        if finish_dry_run_missing_key(
            ctx,
            kind="measurement",
            domain=self.domain,
            command=self.command,
            key=identity.key_text,
            call_args=args,
            kwargs=kwargs,
        ):
            return EarlyReturn(None)
        if not identity.key:
            raise MeasurementKeyError(
                missing_key_guidance(kind="measurement", command=self.command),
            )
        return None

    def dry_run_fields(
        self,
        identity: Identity,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "kind": "measurement",
            "domain": self.domain,
            "command": self.command,
            "key": identity.key_text,
            "optional": False,
            "policy": self.dry_run,
            "func": self.func,
            "call_args": args,
            "kwargs": kwargs,
            "wrapper_keywords": self._wrapper_keywords(identity),
            "multi_row": self.multi_row,
        }

    def after_dry_run(
        self,
        ctx: RuntimeContext,
        identity: Identity,
        kwargs: dict[str, Any],
    ) -> None:
        row_index = int(kwargs.get("row_index", 0))
        identity.row_index = row_index
        if self.multi_row and "row_index" not in kwargs:
            raise MeasurementKeyError(
                f"`{self.command}` with multi_row=True requires `row_index=`",
            )
        self._reject_duplicate(ctx, identity, row_index)

    def _reject_duplicate(
        self,
        ctx: RuntimeContext,
        identity: Identity,
        row_index: int,
    ) -> None:
        key = identity.key
        if not self.multi_row:
            if ctx.db.list_measurements(domain=self.domain, command=self.command, key=key):
                raise MeasurementKeyError(
                    f"Duplicate measurement key for ({self.domain}, {self.command}, {key})",
                )
            return
        if (
            ctx.db.get_measurement(
                domain=self.domain,
                command=self.command,
                key=key,
                row_index=row_index,
            )
            is not None
        ):
            raise MeasurementKeyError(
                f"Duplicate measurement key for ({self.domain}, {self.command}, {key}, row_index={row_index})",
            )

    def _wrapper_keywords(self, identity: Identity) -> frozenset[str]:
        return self.wrapper_keywords if identity.injected else self.wrapper_keywords - {"key"}

    def prepare(
        self,
        ctx: RuntimeContext,
        identity: Identity,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> PreparedCall | EarlyReturn:
        resolved = merge_call_parameters(
            ctx, kwargs, identity.key_text, apply_parameters=False, optional_only=True,
        )
        optional = coerce_optional_kwarg(resolved)
        return PreparedCall(
            optional=optional,
            call_kwargs=forwarded_kwargs(resolved, self._wrapper_keywords(identity)),
            logged_kwargs=resolved,
            call_args=args,
            row_index=identity.row_index,
        )

    def persist_success(
        self,
        ctx: RuntimeContext,
        identity: Identity,
        prepared: PreparedCall,
        value: object,
    ) -> object:
        stored = _stored_measurement_value(value)
        row_index = prepared.row_index
        ctx.db.insert_measurement(
            MeasurementRow(
                domain=self.domain,
                command=self.command,
                key=identity.key,
                row_index=row_index,
                value=stored,
                status="PASS",
            ),
        )
        log_evidence(
            ctx,
            kind="measurement",
            domain=self.domain,
            command=self.command,
            key=identity.key,
            status="PASS",
            optional=prepared.optional,
            detail=f"row_index={row_index} value={short_repr(stored)}",
            call_args=prepared.call_args,
            kwargs=prepared.logged_kwargs,
        )
        return value

    def persist_error(
        self,
        ctx: RuntimeContext,
        identity: Identity,
        prepared: PreparedCall,
        exc: Exception,
    ) -> object:
        log_evidence_error(
            ctx,
            kind="measurement",
            domain=self.domain,
            command=self.command,
            key=identity.key,
            optional=prepared.optional,
            call_args=prepared.call_args,
            kwargs=prepared.logged_kwargs,
        )
        record_error_event(ctx, domain=self.domain, command=self.command, exc=exc)
        ctx.db.insert_measurement(
            MeasurementRow(
                domain=self.domain,
                command=self.command,
                key=identity.key,
                row_index=prepared.row_index,
                value=None,
                status="ERROR",
            ),
        )
        ctx.result_aggregator.record_measurement(
            CommandResult(status="ERROR", message=str(exc), optional=prepared.optional),
            key=identity.key,
            command=self.command,
            domain=self.domain,
        )
        if prepared.optional:
            return None
        raise exc


def _stored_measurement_value(value: object) -> object:
    if not isinstance(value, (bytes, bytearray)):
        return value
    raw = bytes(value)
    return {
        "encoding": "hex",
        "data": raw.hex(),
        "nbytes": len(raw),
    }


@overload
def measurement(func: Callable[P, R], /) -> Callable[P, R]: ...


@overload
def measurement(
    func: None = None,
    /,
    *,
    multi_row: bool = False,
    dry_run: object = "log",
) -> Callable[[Callable[P, R]], Callable[P, R]]: ...


def measurement(
    _func: Callable[..., Any] | None = None,
    *,
    multi_row: bool = False,
    dry_run: object = "log",
) -> object:
    """Record a function's return value as a measurement and return it unchanged.

    Identity is domain, command, key and row index. A key is required unless
    ``col.auto_key()`` is active.

    :param multi_row: Record a sequence as indexed rows.
    :param dry_run: ``"log"`` logs and skips the body in dry runs; any other
        value is returned in its place.
    """

    def decorate(func: Callable[..., Any]) -> Callable[..., Any]:
        parameters = signature(func).parameters
        binding = _MeasurementBinding(
            domain=resolve_domain(func),
            command=resolve_command(func),
            func=func,
            dry_run=dry_run,
            multi_row=multi_row,
            wrapper_keywords=frozenset({"key", "optional"}.difference(parameters)),
        )

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            return run_decorated_call(binding, *args, **kwargs)

        setattr(wrapper, COLOSSEUM_DECORATOR, "measurement")
        bind_dry_run_policy(wrapper, dry_run)
        publish_optional_parameter(wrapper, func)
        return wrapper

    if _func is None:
        return decorate
    return decorate(_func)
