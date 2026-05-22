"""Workflow Manager — Defines and executes multi-step agent workflows."""

import logging
from enum import Enum
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

from src.common.metrics import metrics


logger = logging.getLogger("orchestrator.workflow")


class StepStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class WorkflowValidationError(ValueError):
    """Raised when a workflow contains invalid dependency identifiers.
    
    Includes safe context: step name, dependency id, and available steps
    without exposing runtime state or runtime data.
    """

    def __init__(self, step_name: str, dep_id: str, available: List[str]):
        self.step_name = step_name
        self.dep_id = dep_id
        self.available = available
        super().__init__(
            f"Dependency '{dep_id}' in step '{step_name}' not found. "
            f"Available steps: {available}"
        )


class WorkflowStep:
    def __init__(self, name: str, handler: Callable, retries: int = 0, timeout: int = 300, depends_on: List[str] = None):
        self.id = str(uuid4())
        self.name = name
        self.handler = handler
        self.retries = retries
        self.timeout = timeout
        self.status = StepStatus.PENDING
        self.result: Any = None
        self.error: Optional[str] = None
        self.depends_on: List[str] = depends_on or []


class Workflow:
    def __init__(self, name: str, description: str = ""):
        self.id = str(uuid4())
        self.name = name
        self.description = description
        self.steps: List[WorkflowStep] = []
        self._step_map: Dict[str, WorkflowStep] = {}
        self.status = StepStatus.PENDING

    def add_step(self, step: WorkflowStep) -> "Workflow":
        self.steps.append(step)
        self._step_map[step.id] = step
        return self

    def get_step(self, step_id: str) -> Optional[WorkflowStep]:
        return self._step_map.get(step_id)


class WorkflowManager:
    def __init__(self):
        self._workflows: Dict[str, Workflow] = {}

    def register_workflow(self, workflow: Workflow) -> None:
        """Register a workflow with normalized dependency validation.
        
        Case-insensitive dependency matching is enforced so stale, duplicate,
        or policy-violating bindings are caught before execution starts.
        Metrics and structured logging record every validation decision
        without exposing private runtime data.
        """
        step_names = {step.name.lower() for step in workflow.steps}

        for step in workflow.steps:
            if step.depends_on:
                for dep_id in step.depends_on:
                    dep_lower = dep_id.lower()
                    if dep_lower not in step_names:
                        metrics.increment("workflow.validation.failure", 1)
                        metrics.increment("workflow.validation.failure.unknown_dep", 1)
                        logger.error(
                            "Workflow validation failed: unknown dependency",
                            extra={
                                "workflow_name": workflow.name,
                                "step_name": step.name,
                                "dependency": dep_id,
                                "available_steps": [s.name for s in workflow.steps],
                            },
                        )
                        raise WorkflowValidationError(
                            step_name=step.name,
                            dep_id=dep_id,
                            available=[s.name for s in workflow.steps],
                        )

        # Check for duplicate step names (case-insensitive collision)
        seen = set()
        for step in workflow.steps:
            lower = step.name.lower()
            if lower in seen:
                metrics.increment("workflow.validation.failure", 1)
                metrics.increment("workflow.validation.failure.duplicate_name", 1)
                logger.error(
                    "Workflow validation failed: duplicate step name",
                    extra={
                        "workflow_name": workflow.name,
                        "step_name": step.name,
                    },
                )
                raise WorkflowValidationError(
                    step_name=step.name,
                    dep_id="N/A",
                    available=[s.name for s in workflow.steps],
                )
            seen.add(lower)

        metrics.increment("workflow.registered", 1)
        logger.info(
            "Workflow registered",
            extra={
                "workflow_name": workflow.name,
                "workflow_id": workflow.id,
                "steps": len(workflow.steps),
            },
        )
        self._workflows[workflow.id] = workflow

    def create_workflow(self, name: str, description: str = "") -> Workflow:
        workflow = Workflow(name, description)
        self.register_workflow(workflow)
        return workflow

    def get_workflow(self, workflow_id: str) -> Optional[Workflow]:
        return self._workflows.get(workflow_id)

    def list_workflows(self) -> List[Workflow]:
        return list(self._workflows.values())

    def delete_workflow(self, workflow_id: str) -> bool:
        deleted = self._workflows.pop(workflow_id, None)
        if deleted:
            metrics.increment("workflow.deleted", 1)
            logger.info("Workflow deleted", extra={"workflow_name": deleted.name})
        return deleted is not None

    def execute_workflow(self, workflow_id: str) -> bool:
        workflow = self._workflows.get(workflow_id)
        if not workflow:
            metrics.increment("workflow.execution.not_found", 1)
            logger.warning("Workflow execution: not found", extra={"workflow_id": workflow_id})
            return False

        workflow.status = StepStatus.RUNNING
        logger.info("Workflow execution started", extra={"workflow_name": workflow.name, "steps": len(workflow.steps)})
        metrics.increment("workflow.execution.started", 1)

        for step in workflow.steps:
            step.status = StepStatus.RUNNING
            try:
                result = step.handler()
                step.result = result
                step.status = StepStatus.COMPLETED
                metrics.increment("workflow.step.completed", 1)
                logger.info(
                    "Step completed",
                    extra={"step_name": step.name, "workflow_name": workflow.name},
                )
            except Exception as e:
                step.error = str(e)
                step.status = StepStatus.FAILED
                workflow.status = StepStatus.FAILED
                metrics.increment("workflow.step.failed", 1)
                metrics.increment("workflow.execution.failed", 1)
                logger.error(
                    "Step failed",
                    extra={"step_name": step.name, "error_type": type(e).__name__},
                )
                return False

        workflow.status = StepStatus.COMPLETED
        metrics.increment("workflow.execution.completed", 1)
        logger.info("Workflow execution completed", extra={"workflow_name": workflow.name})
        return True
