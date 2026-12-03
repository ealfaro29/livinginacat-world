"""The executors, as the walk receives them — `STEPS` is the one table
`drive/build.py` hands every `Program`; the walk (`walk/surface.py`)
declares its shape and never imports an executor itself.
"""

from entity.conductor.spec.model import (
    AgentNode,
    AskNode,
    DoNode,
    SelectNode,
    TellNode,
)
from entity.conductor.steps.agent import AgentStep
from entity.conductor.steps.ask import AskStep
from entity.conductor.steps.close import CloseStep
from entity.conductor.steps.do import DoStep
from entity.conductor.steps.select import SelectStep
from entity.conductor.steps.tell import TellStep
from entity.conductor.walk.surface import Steps

# `Node` is a closed union; every kind has its executor here.
STEPS = Steps(
    for_node={
        DoNode: DoStep,
        AgentNode: AgentStep,
        AskNode: AskStep,
        TellNode: TellStep,
        SelectNode: SelectStep,
    },
    close=CloseStep,
)
