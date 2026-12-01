"""Busca tolerante: cada termo digitado vira um grupo de alternativas.

- números ↔ romanos ("4" acha "IV", "vii" acha "7");
- siglas comuns ("gta" acha "Grand Theft Auto", "ff7" vira "ff" + "7" → "Final Fantasy" + "VII");
- acentos ("pokémon" também procura "pokemon": os nomes No-Intro/Redump são quase todos sem acento).

Um jogo entra no resultado se casar com pelo menos uma alternativa de CADA grupo.
"""
import re
import unicodedata

ROMANOS = ["", "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv",
           "xvi", "xvii", "xviii", "xix", "xx"]
DE_ROMANO = {r: str(i) for i, r in enumerate(ROMANOS) if r}

SIGLAS = {
    "gta": "grand theft auto", "ff": "final fantasy", "re": "resident evil", "mgs": "metal gear solid",
    "cod": "call of duty", "gow": "god of war", "nfs": "need for speed", "pes": "pro evolution soccer",
    "rdr": "red dead redemption", "mk": "mortal kombat", "sf": "street fighter", "smb": "super mario bros",
    "sm": "super mario", "loz": "legend of zelda", "dk": "donkey kong", "dkc": "donkey kong country",
    "kh": "kingdom hearts", "dmc": "devil may cry", "sotn": "symphony of the night", "ctr": "crash team racing",
    "thps": "tony hawk's pro skater", "gt": "gran turismo", "ac": "assassin's creed", "bf": "battlefield",
    "mvc": "marvel vs. capcom", "kof": "king of fighters", "ssb": "super smash bros", "pop": "prince of persia",
    "tmnt": "teenage mutant ninja turtles", "bo": "black ops", "mw": "modern warfare", "sor": "streets of rage",
    "pvz": "plants vs. zombies", "lbp": "littlebigplanet", "fh": "forza horizon",
}


def sem_acento(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()


def _separar(termo: str) -> list:
    """"ff7" → ["ff", "7"]; "gta5" → ["gta", "5"] (só quando as letras são uma sigla conhecida)."""
    m = re.fullmatch(r"([a-z]+)(\d+)", termo)
    if m and m.group(1) in SIGLAS:
        return [m.group(1), m.group(2)]
    return [termo]


def alternativas(termo: str) -> list:
    """O próprio termo primeiro, depois as variações (sem repetir)."""
    t = termo.lower()
    alts = [t, sem_acento(t)]
    if t.isdigit() and 0 < int(t) < len(ROMANOS):
        alts.append(ROMANOS[int(t)])
    if t in DE_ROMANO:
        alts.append(DE_ROMANO[t])
    if t in SIGLAS:
        alts.append(SIGLAS[t])
    saida = []
    for a in alts:
        if a and a not in saida:
            saida.append(a)
    return saida


def grupos(q: str) -> list:
    """Texto da busca → lista de grupos de alternativas (um por termo)."""
    termos = []
    for t in re.split(r"\s+", q.strip().lower()):
        if t:
            termos += _separar(t)
    return [alternativas(t) for t in termos]
