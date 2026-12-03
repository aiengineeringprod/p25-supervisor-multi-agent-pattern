"""LangGraph wiring. Every edge is explicit. Terminal decisions in any node route to finish, then END."""

from langgraph.graph import END, START, StateGraph

from .deps import SupervisorDeps
from .nodes import make_authorize_node, make_finish_node, make_supervisor_node, make_worker_node, traced
from .state import SupervisorState

NODES = ("supervisor", "authorize", "worker", "finish")
# Each handoff costs three supersteps (supervisor, authorize, worker). Budgets bound the run far below this.
RECURSION_LIMIT = 100


def _route(state: SupervisorState) -> str:
    if state.get("terminal"):
        return "finish"
    return state.get("next") or "finish"


def build_graph(deps: SupervisorDeps):
    graph = StateGraph(SupervisorState)
    graph.add_node("supervisor", traced("supervisor", make_supervisor_node(deps)))
    graph.add_node("authorize", traced("authorize", make_authorize_node(deps)))
    graph.add_node("worker", traced("worker", make_worker_node(deps)))
    graph.add_node("finish", traced("finish", make_finish_node(deps)))
    graph.add_edge(START, "supervisor")
    targets = {name: name for name in NODES}
    for source in ("supervisor", "authorize", "worker"):
        graph.add_conditional_edges(source, _route, targets)
    graph.add_edge("finish", END)
    return graph.compile()
