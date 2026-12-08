"""DuitCheck - a Malaysian personal-finance research agent.

Package layout:
    config.py  paths + env loading
    tools.py   the 6 tools (live data + pure functions + retrieval)
    llm.py     Foundry / OpenAI-compatible client factory
    state.py   graph state + planner schema
    graph.py   4 nodes, 3 conditional edges, SQLite checkpointer
"""

__version__ = "0.1.0"
