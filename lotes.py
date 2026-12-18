"""Buscas grandes no Supabase, sem perder linhas.

Duas travas do Supabase faziam telas virem incompletas para quem treina há muito tempo:
- ele devolve no máximo 1000 linhas por pedido (o resto some sem avisar);
- ele recusa endereços muito longos (uma lista com uns 500 ids já dá erro).
"""
from concurrent.futures import ThreadPoolExecutor

PAGINA = 1000
LOTE = 150
# Só consultas soltas rodam aqui (elas nunca abrem outro lote), então não há risco de travar.
_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="tt-lote")


def todas(consulta):
    """Junta todas as páginas. `consulta()` devolve a busca pronta, com uma ordem fixa (order)."""
    linhas, ini = [], 0
    while True:
        r = consulta().range(ini, ini + PAGINA - 1).execute().data or []
        linhas += r
        if len(r) < PAGINA:
            return linhas
        ini += PAGINA


def por_lotes(consulta, ids, tamanho=LOTE):
    """Divide uma lista grande de ids e busca os pedaços ao mesmo tempo.
    `consulta(pedaco)` devolve a busca pronta (com .in_(coluna, pedaco) e .order)."""
    ids = list(dict.fromkeys(i for i in ids if i))
    pedacos = [ids[i:i + tamanho] for i in range(0, len(ids), tamanho)]
    if len(pedacos) < 2:
        return todas(lambda: consulta(pedacos[0])) if pedacos else []
    futuros = [_POOL.submit(todas, lambda p=p: consulta(p)) for p in pedacos]
    return [linha for f in futuros for linha in f.result(timeout=40)]
