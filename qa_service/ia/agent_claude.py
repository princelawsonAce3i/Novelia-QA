"""
Agent Claude (Claude Agent SDK) : même mission, même MCP Playwright, même proxy de verrou.
Outils : lecture/écriture de fichiers dans le dossier de la proposition + navigateur.
Mode « dontAsk » : tout ce qui n'est pas explicitement autorisé est refusé (pas de Bash, pas de web).
"""
import json
import pathlib

import anyio

from .agent_opencode import args_playwright_mcp

MODELE_PAR_DEFAUT = "claude-opus-5-5"
OUTILS_FICHIERS = ["Read", "Write", "Edit", "Glob", "Grep"]


async def _executer(mission, modele, session, proxy_url, dossier, journal, env, budget):
    from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock,
                                  ToolUseBlock, query)
    options = ClaudeAgentOptions(
        cwd=str(dossier),
        model=modele or MODELE_PAR_DEFAUT,
        tools=OUTILS_FICHIERS,
        mcp_servers={"playwright": {"type": "stdio", "command": "npx",
                                    "args": args_playwright_mcp(session, proxy_url, dossier)}},
        strict_mcp_config=True,
        setting_sources=[],
        allowed_tools=OUTILS_FICHIERS + ["mcp__playwright"],
        disallowed_tools=["Bash", "WebFetch", "WebSearch",
                          "mcp__playwright__browser_install", "mcp__playwright__browser_file_upload"],
        permission_mode="dontAsk",
        max_budget_usd=budget,
        env=env,
    )
    resultat = 0
    async for message in query(prompt=mission, options=options):
        if isinstance(message, AssistantMessage):
            for bloc in message.content:
                if isinstance(bloc, TextBlock) and bloc.text.strip():
                    journal(bloc.text.strip())
                elif isinstance(bloc, ToolUseBlock):
                    journal(f"  → {bloc.name} {json.dumps(bloc.input, ensure_ascii=False)[:160]}")
        elif isinstance(message, ResultMessage):
            journal(f"Fin de l'agent : {message.num_turns} tour(s), coût {message.total_cost_usd} $")
            resultat = 1 if message.is_error else 0
    return resultat


def lancer(mission: str, modele: str | None, session: pathlib.Path, proxy_url: str,
           dossier: pathlib.Path, journal, env: dict, budget: float = 5.0) -> int:
    (dossier / "mission.md").write_text(mission, encoding="utf-8")
    if not env.get("ANTHROPIC_API_KEY"):
        journal("Pas de clé ANTHROPIC_API_KEY dans les Réglages : l'agent utilise la connexion Claude locale si elle existe.")
    return anyio.run(_executer, mission, modele, session, proxy_url, dossier, journal, env, budget)
