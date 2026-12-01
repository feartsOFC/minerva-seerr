"""Monte seu cartão (R36S): escolhe os jogos mais populares de cada console até encher o espaço do cartão.

Popularidade = jogadores no RetroAchievements (jogos.ra_jogadores); depois votos da comunidade do LaunchBox
(jogos.lb_votos); sem nenhum dos dois, nota do IGDB; depois o título. Os consoles
se revezam (1º de cada, depois o 2º de cada...), para um console grande não ocupar o cartão todo. Jogo que não cabe
no espaço que sobra é pulado (um menor ainda pode caber).
Ficam de fora: arcade (romsets com pai/BIOS em pastas específicas), DOS/ScummVM (pacotes do eXo) e PSP (ISO).
"""
FORA = {"eXo - DOS", "eXo - ScummVM", "Sony - PlayStation Portable"}
FOLGA = 0.95                 # o cartão "de 64 GB" tem um pouco menos de espaço útil
POR_CONSOLE = 400            # candidatos lidos por console (o resto nunca entraria num cartão)


def aceita(sistema: str) -> bool:
    return sistema not in FORA and not sistema.startswith("Arcade - ")


def orcamento(gb: int) -> int:
    return int(gb * 1e9 * FOLGA)


def candidatos(con, plataforma_id: int, limite: int = POR_CONSOLE) -> list:
    # um jogo do LaunchBox entra uma vez (a versão japonesa casa com o mesmo id): fica a com mais versões
    return [dict(r) for r in con.execute(
        "SELECT id, titulo, tamanho, lb_votos, ra_jogadores, curto, sistema FROM (SELECT j.id, j.titulo, "
        "j.tamanho_princ AS tamanho, j.lb_votos, j.ra_jogadores, m.nota, p.curto, p.sistema, ROW_NUMBER() OVER "
        "(PARTITION BY COALESCE('r' || j.ra_id, j.lb_id, 'j' || j.id) "
        "ORDER BY j.qtd_versoes DESC, length(j.titulo)) AS n FROM jogos j "
        "JOIN plataformas p ON p.id=j.plataforma_id LEFT JOIN metadados m ON m.jogo_id=j.id "
        "WHERE j.plataforma_id=? AND j.qtd_versoes>0 AND j.so_extras=0 AND j.tamanho_princ>0) WHERE n=1 "
        "ORDER BY ra_jogadores IS NULL, ra_jogadores DESC, lb_votos IS NULL, lb_votos DESC, nota IS NULL, nota DESC, "
        "titulo LIMIT ?",
        (plataforma_id, limite))]


def escolher(con, plataforma_ids, espaco: int) -> list:
    """Jogos escolhidos (na ordem em que entraram), sem passar de `espaco` bytes."""
    filas = [candidatos(con, pid) for pid in plataforma_ids]
    escolhidos, usado, i = [], 0, 0
    while any(i < len(f) for f in filas):
        for f in filas:
            if i < len(f) and usado + f[i]["tamanho"] <= espaco:
                escolhidos.append(f[i])
                usado += f[i]["tamanho"]
        i += 1
    return escolhidos
