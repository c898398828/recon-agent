from dataclasses import fields

from langgraph.graph import END, StateGraph

from recon_agent.pipeline.nodes.aggregate import aggregate
from recon_agent.pipeline.nodes.classify import classify
from recon_agent.pipeline.nodes.load import load
from recon_agent.pipeline.nodes.match import match
from recon_agent.pipeline.nodes.persist import persist
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.audit import audit


def _route_after(next_node: str):
    def router(state: ReconState) -> str:
        return "error_sink" if state.error is not None else next_node

    return router


async def error_sink(state: ReconState) -> ReconState:
    await audit.log(
        trace_id=state.batch_id,
        actor="system",
        action="pipeline_error",
        target=state.batch_id,
        payload={
            "node": state.error.node if state.error else None,
            "message": state.error.message if state.error else None,
        },
    )
    return state


def build_graph():
    g = StateGraph(ReconState)
    g.add_node("load", load)
    g.add_node("aggregate", aggregate)
    g.add_node("match", match)
    g.add_node("classify", classify)
    g.add_node("persist", persist)
    g.add_node("error_sink", error_sink)

    g.set_entry_point("load")
    g.add_conditional_edges("load", _route_after("aggregate"))
    g.add_conditional_edges("aggregate", _route_after("match"))
    g.add_conditional_edges("match", _route_after("classify"))
    g.add_conditional_edges("classify", _route_after("persist"))
    g.add_edge("persist", END)
    g.add_edge("error_sink", END)
    return g.compile()


_compiled = None


def _to_state(result) -> ReconState:
    """LangGraph 1.x returns the final state as a dict; reconstruct the dataclass."""
    if isinstance(result, ReconState):
        return result
    if isinstance(result, dict):
        names = {f.name for f in fields(ReconState)}
        return ReconState(**{k: v for k, v in result.items() if k in names})
    return result


async def run_pipeline(state: ReconState) -> ReconState:
    global _compiled
    if _compiled is None:
        _compiled = build_graph()
    out = await _compiled.ainvoke(state)
    return _to_state(out)
