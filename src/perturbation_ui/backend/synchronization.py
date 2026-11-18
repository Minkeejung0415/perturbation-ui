"""Prepare synchronization separately from perturbation variables, before arming."""
from dataclasses import replace

from perturbation_ui.backend.compiler import CompileResult, ExecutionPlan
from perturbation_ui.backend.generator.signals import SyncMsSpec, generate
from perturbation_ui.backend.library import limits
from perturbation_ui.backend.schedule import ScheduleIssue


def prepare_synchronization(plan: ExecutionPlan, spec: SyncMsSpec | None) -> CompileResult:
    if spec is None:
        return CompileResult(True, (), plan)
    total = sum(t.sample_count for t in plan.trials)
    if 8 * (len(plan.variables) + 2) * total > limits.MAX_PLAN_BYTES:
        return CompileResult(False, (ScheduleIssue("plan_too_large", "Plan including synchronization exceeds the memory limit"),), None)
    trials = []
    issues = []
    for trial in plan.trials:
        signal, errors = generate(spec, trial.sample_rate_hz,
                                  trial.sample_count / trial.sample_rate_hz,
                                  variable="SyncMs")
        issues.extend(ScheduleIssue("synchronization", e.format_line(), trial=trial.index) for e in errors)
        if signal is not None:
            trials.append(replace(trial, synchronization=signal.values))
    if issues:
        return CompileResult(False, tuple(issues), None)
    return CompileResult(True, (), replace(plan, trials=tuple(trials)))
