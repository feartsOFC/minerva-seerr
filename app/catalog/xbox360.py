"""Jogos de Xbox (clássico) que rodam no Xbox 360: lista oficial de retrocompatibilidade da Microsoft (fechada em
11/2007, 466 jogos), copiada da Wikipédia ("List of Xbox games compatible with Xbox 360", CC BY-SA 4.0) para
`dados/xbox360_retro.json`. Regerar: `python -m app.catalog.xbox360 atualizar`.

O nome na lista nem sempre é o do Redump ("SpongeBob SquarePants: Battle for Bikini Bottom" × "Nickelodeon SpongeBob
SquarePants - Battle for Bikini Bottom"), então vale igual, prefixo ou sufixo do título — com trava de números para
"Halo 2" nunca casar com "Halo".
"""
import html
import json
import os
import re
import sys
import urllib.request

from .titles import chave_titulo

SISTEMA = "Microsoft - Xbox"
ARQ = os.path.join(os.path.dirname(__file__), "dados", "xbox360_retro.json")
WIKI = ("https://en.wikipedia.org/w/api.php?action=parse&page=List_of_Xbox_games_compatible_with_Xbox_360"
        "&prop=wikitext&format=json&formatversion=2")
_ROMANOS = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}


def lista() -> list:
    with open(ARQ, encoding="utf-8") as f:
        return json.load(f)["jogos"]


def _numeros(chave: str) -> set:
    return {_ROMANOS.get(t, t) for t in chave.split() if t.isdigit() or t in _ROMANOS}


def _casa(k: str, c: str) -> bool:
    if k == c:
        return True
    if not (c.endswith(" " + k) or c.startswith(k + " ") or k.startswith(c + " ") or k.endswith(" " + c)):
        return False
    return _numeros(k) == _numeros(c) and len(min(k, c, key=len)) >= 5


def marcar(con, plataforma_id: int, jogos_bc: list | None = None) -> int:
    """Grava jogos.x360 (1 = roda no 360) e x360_obs (região/problemas) nos jogos de Xbox. Devolve quantos casaram."""
    jogos_bc = lista() if jogos_bc is None else jogos_bc
    cat = con.execute("SELECT id, chave FROM jogos WHERE plataforma_id=?", (plataforma_id,)).fetchall()
    por_chave = {}
    for jid, chave in cat:
        por_chave.setdefault(chave, []).append(jid)
    con.execute("UPDATE jogos SET x360=NULL, x360_obs=NULL WHERE plataforma_id=?", (plataforma_id,))
    casados = 0
    for b in jogos_bc:
        ks = [chave_titulo(t) for t in b["titulos"]]
        ids = [j for k in ks for j in por_chave.get(k, [])]
        if not ids:  # sem nome igual: prefixo/sufixo, só se for um jogo só
            achados = {j for k in ks for c, js in por_chave.items() if _casa(k, c) for j in js}
            ids = list(achados) if len(achados) == 1 else []
        obs = " · ".join(x for x in ({"NA": "só América do Norte", "PAL": "só PAL", "J": "só Japão"}.get(r, r)
                                      for r in (b["regiao"] or "").split(",") if r) if x)
        if b.get("problemas"):
            obs = (obs + " · " if obs else "") + b["problemas"]
        for j in ids:
            con.execute("UPDATE jogos SET x360=1, x360_obs=? WHERE id=?", (obs or None, j))
        casados += bool(ids)
    return casados


# ------------------------------------------------------------------------------------------ regerar a lista

def de_wikitext(t: str) -> list:
    t = t[t.find('id="x360bclist"'):]
    t = t[:t.find("\n|}")]
    r = []
    for bloco in t.split("\n|-")[1:]:
        cel = re.split(r"\n\|", "\n" + bloco.strip())[1:]
        if len(cel) < 5:
            continue
        nomes = []
        for parte in re.split(r"<br\s*/?>", cel[0]):
            parte = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", parte)
            parte = re.sub(r"^\s*''\|", "", parte)  # linha com marcação quebrada na Wikipédia ("''|[[…|''Nome'']]")
            m = re.search(r"''(.+?)''", parte)
            if m:
                n = m.group(1)
                n = html.unescape(re.sub(r"<[^>]+>|\{\{[^}]*\}\}", "", n)).strip()
                if n:
                    nomes.append(n)
        prob = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|\{\{[^}]*\}\}", "", cel[2], flags=re.S)
        prob = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", prob)
        prob = html.unescape(re.sub(r"<[^>]+>", " ", prob))
        if nomes:
            r.append({"titulos": nomes, "regiao": ",".join(re.findall(r"&nbsp;(NA|PAL|J)&nbsp;", cel[4])),
                      "xbox_originals": "&nbsp;XO&nbsp;" in bloco, "problemas": re.sub(r"\s+", " ", prob).strip()})
    return r


def atualizar():
    req = urllib.request.Request(WIKI, headers={"User-Agent": "minerva-seerr (lista de retrocompatibilidade)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        t = json.load(resp)["parse"]["wikitext"]
    jogos = de_wikitext(t)
    if len(jogos) < 400:
        raise SystemExit(f"lista veio com {len(jogos)} jogos — a página mudou? (nada gravado)")
    dados = {"fonte": "https://en.wikipedia.org/wiki/List_of_Xbox_games_compatible_with_Xbox_360",
             "licenca": "CC BY-SA 4.0 (Wikipédia)", "jogos": jogos}
    with open(ARQ, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
    print(f"{len(jogos)} jogos gravados em {ARQ}")


if __name__ == "__main__" and sys.argv[1:] == ["atualizar"]:
    atualizar()
