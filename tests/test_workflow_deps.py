import importlib.util
import sys
import types

import pytest

# Bypass the broken __init__.py import chain by loading the module directly
spec = importlib.util.spec_from_file_location(
    "workflow_module", "src/orchestrator/workflow.py"
)
workflow_mod = importlib.util.module_from_spec(spec)
sys.modules["workflow_module"] = workflow_mod
spec.loader.exec_module(workflow_mod)

Workflow = workflow_mod.Workflow
WorkflowManager = workflow_mod.WorkflowManager
WorkflowStep = workflow_mod.WorkflowStep
WorkflowValidationError = workflow_mod.WorkflowValidationError
metrics = workflow_mod.metrics


def test_duplicate_step_name_is_rejected():
    """Regression: duplicate step names must be caught at registration."""
    manager = WorkflowManager()

    step_a = WorkflowStep(name="INGEST", handler=lambda: None)
    step_b = WorkflowStep(name="ingest", handler=lambda: None)

    wf = manager.create_workflow("dup-test")
    wf.add_step(step_a)
    wf.add_step(step_b)

    with pytest.raises(WorkflowValidationError) as exc_info:
        manager.register_workflow(wf)

    assert "ingest" in str(exc_info.value)


def test_unknown_dependency_is_rejected():
    """Regression: unknown dependency identifiers must be caught before execution."""
    manager = WorkflowManager()

    step_a = WorkflowStep(name="ingest", handler=lambda: None)
    step_b = WorkflowStep(
        name="transform",
        handler=lambda: None,
        depends_on=["nonexistent_step"],
    )

    wf = manager.create_workflow("unknown-dep-test")
    wf.add_step(step_a)
    wf.add_step(step_b)

    with pytest.raises(WorkflowValidationError) as exc_info:
        manager.register_workflow(wf)

    assert "nonexistent_step" in str(exc_info.value)
    assert "ingest" in str(exc_info.value)


def test_case_insensitive_dependency_matching():
    """Dependencies must match case-insensitively."""
    manager = WorkflowManager()

    step_a = WorkflowStep(name="Ingest_Data", handler=lambda: None)
    step_b = WorkflowStep(
        name="Transform",
        handler=lambda: None,
        depends_on=["ingest_data"],
    )

    wf = manager.create_workflow("case-test")
    wf.add_step(step_a)
    wf.add_step(step_b)
    manager.register_workflow(wf)
    assert wf.id in manager._workflows


def test_metrics_record_validation_failure():
    """Failed validations must increment metrics."""
    before = metrics.snapshot()["counters"].get("workflow.validation.failure", 0)

    with pytest.raises(WorkflowValidationError):
        manager = WorkflowManager()
        wf = manager.create_workflow("metrics-test")
        wf.add_step(WorkflowStep(name="a", handler=lambda: None))
        wf.add_step(WorkflowStep(name="A", handler=lambda: None))
        manager.register_workflow(wf)

    after = metrics.snapshot()["counters"]["workflow.validation.failure"]
    assert after == before + 1


def test_metrics_record_successful_registration():
    """Successful registration must increment workflow.registered."""
    before = metrics.snapshot()["counters"].get("workflow.registered", 0)

    manager = WorkflowManager()
    wf = manager.create_workflow("success-test")
    wf.add_step(WorkflowStep(name="step1", handler=lambda: None))
    manager.register_workflow(wf)

    after = metrics.snapshot()["counters"]["workflow.registered"]
    assert after > before


def test_metrics_record_execution_started():
    """Execution start must increment metrics."""
    before = metrics.snapshot()["counters"].get("workflow.execution.started", 0)

    manager = WorkflowManager()
    wf = manager.create_workflow("exec-test")
    wf.add_step(WorkflowStep(name="step1", handler=lambda: "ok"))
    manager.register_workflow(wf)
    manager.execute_workflow(wf.id)

    after = metrics.snapshot()["counters"]["workflow.execution.started"]
    assert after == before + 1


def test_metrics_record_step_failure():
    """Step failure must increment metrics."""
    before = metrics.snapshot()["counters"].get("workflow.step.failed", 0)

    manager = WorkflowManager()
    wf = manager.create_workflow("fail-test")
    wf.add_step(WorkflowStep(
        name="step1",
        handler=lambda: (_ for _ in ()).throw(ValueError("boom")),
    ))
    manager.register_workflow(wf)
    manager.execute_workflow(wf.id)

    after = metrics.snapshot()["counters"]["workflow.step.failed"]
    assert after == before + 1


def test_stale_dependency_not_executed():
    """A workflow with a stale dependency must never execute."""
    manager = WorkflowManager()

    step_a = WorkflowStep(name="step1", handler=lambda: "ok")
    step_b = WorkflowStep(
        name="step2",
        handler=lambda: "ok",
        depends_on=["old_step_name"],
    )

    wf = Workflow("stale-test")  # do NOT register via create_workflow
    wf.add_step(step_a)
    wf.add_step(step_b)

    with pytest.raises(WorkflowValidationError):
        manager.register_workflow(wf)

    assert wf.id not in manager._workflows
    assert manager.execute_workflow(wf.id) is False


def test_dependency_order_preserved():
    """Valid workflow must execute all steps successfully."""
    manager = WorkflowManager()
    results = []

    def make_handler(val):
        def handler():
            results.append(val)
            return val
        return handler

    wf = manager.create_workflow("order-test")
    wf.add_step(WorkflowStep(name="ingest", handler=make_handler("i")))
    wf.add_step(
        WorkflowStep(
            name="transform",
            handler=make_handler("t"),
            depends_on=["ingest"],
        )
    )
    manager.register_workflow(wf)
    manager.execute_workflow(wf.id)

    assert results == ["i", "t"]
    assert wf.status.name == "COMPLETED"
