"""L'assemblage LangGraph du backtest : **trois nœuds, pas dix**.

`data_fetcher → ai_analyst → optimizer`. La chaîne à dix agents de `agents/`
est un autre système, qui n'a jamais produit une seule des périodes publiées.
Un test épingle cette frontière.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .optimiseur import optimizer_node
from .schemas import PortfolioState
from .sources import data_fetcher_node
from .vues import ai_analyst_node

# ==============================================================================
# 7. ASSEMBLAGE DU GRAPHE LANGGRAPH
# ==============================================================================


def build_graph():
    graph = StateGraph(PortfolioState)

    graph.add_node("data_fetcher", data_fetcher_node)
    graph.add_node("ai_analyst", ai_analyst_node)
    graph.add_node("optimizer", optimizer_node)

    graph.add_edge(START, "data_fetcher")
    graph.add_edge("data_fetcher", "ai_analyst")
    graph.add_edge("ai_analyst", "optimizer")
    graph.add_edge("optimizer", END)

    return graph.compile()
