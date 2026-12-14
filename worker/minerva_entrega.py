#!/usr/bin/env python3
"""minerva-seerr — worker de entrega (roda no host Proxmox, cron a cada 5 min).

Para cada pedido BAIXADO no app:
  - respeita as faixas bloqueadas (ponta da tarifa, backup) do worker do torrentbot;
  - liga o PC do dono por WoL se estiver desligado;
  - copia SÓ os arquivos do pedido (SSH + tar.exe do Windows) para <pasta de torrents do PC>/Jogos/<plataforma>
    (DLCs em .../DLC/<jogo>, title updates em .../Updates/<jogo>), confere o tamanho e depois o SHA-256 de cada um;
  - avisa o app (que tira o arquivo do torrent, ou apaga o torrent se ninguém mais usa) e apaga do disco do
    servidor o que o app liberou;
  - jogo de console do R36S: grava a arte 640×480 (downloaded_images/) e põe o jogo no gamelist.xml da pasta;
  - desliga o PC se foi o worker que ligou; avisa no #pedidos-torrent pelo bot do torrentbot.

Reaproveita as funções do worker do pedidos-torrent (mesmo config.json dos PCs) e usa o MESMO lock no cron, para
os dois nunca ligarem/desligarem o mesmo PC ao mesmo tempo.

Uso: minerva_entrega.py [--config /etc/minerva-seerr/worker.json] [--teste]
     --teste mostra o que faria, sem copiar, apagar, avisar nem mudar status.
"""
import datetime as dt
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ARGS = sys.argv[1:]
TESTE = "--teste" in ARGS
CFG = json.load(open(ARGS[ARGS.index("--config") + 1] if "--config" in ARGS else "/etc/minerva-seerr/worker.json"))
APP = CFG["app_url"].rstrip("/")
ESTADO = CFG.get("estado", "/var/lib/minerva-seerr/estado.json")
LOG = CFG.get("log", "/var/log/minerva-entrega.log")

# worker do torrentbot como biblioteca (lê o config dos PCs, faixas, ssh, WoL, avisar)
_spec = importlib.util.spec_from_file_location("torrent_destino", CFG.get("base", "/usr/local/bin/pedidos-torrent-worker"))
base = importlib.util.module_from_spec(_spec)
sys.argv = [sys.argv[0], "--config", CFG.get("pcs_config", "/etc/pedidos-torrent/config.json")] + (["--teste"] if TESTE else [])
_spec.loader.exec_module(base)


def log(msg):
    linha = time.strftime("%F %T ") + "minerva-entrega: " + msg
    print(linha, flush=True)
    if not TESTE:
        with open(LOG, "a") as f:
            f.write(linha + "\n")


class AppForaDoAr(urllib.error.URLError):
    """O app não respondeu (conexão recusada, sem rota, tempo esgotado) — diferente de um erro HTTP dele."""


def app(caminho, corpo=None):
    req = urllib.request.Request(APP + caminho, data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"X-Minerva-Token": CFG["token"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise AppForaDoAr(getattr(e, "reason", e)) from e


def app_bytes(caminho):
    """GET binário no app (arte do R36S). None se o app responder 404."""
    req = urllib.request.Request(APP + caminho, headers={"X-Minerva-Token": CFG["token"]})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def relatar(pid, status, mensagem=None, destino=None, falhou=False, conferido=None):
    if TESTE:
        print(f"  [app] #{pid} → {status} {mensagem or ''} {destino or ''}")
        return {}
    return app(f"/api/worker/entregas/{pid}", {"status": status, "mensagem": mensagem, "destino": destino,
                                                     "falhou": falhou, "conferido": conferido}) or {}


def avisar(pid, texto):
    base.avisar(f"minerva-{pid}", texto)  # hash desconhecido → o bot posta no canal, sem responder a nada


def gb(n):
    return f"{n / 1e9:.1f} GB".replace(".", ",")


def dentro(pasta, nome):
    """Caminho de `nome` dentro de `pasta`, ou None se sair dela. O nome vem do app/qBit e este worker roda como
    root no host: um "../" (torrent malformado, app comprometido) apagaria/copiaria arquivo de fora — e a raiz é
    /proc/<pid>/root, de onde ".." chega ao host. Conferência por texto (normpath): o realpath de /proc/<pid>/root
    resolveria para "/" e não serviria."""
    base = os.path.normpath(pasta)
    p = os.path.normpath(os.path.join(base, nome))
    return p if p.startswith(base + os.sep) else None


def local_do_arquivo(raiz, qbit_nome, tamanho):
    """O arquivo pode estar na pasta final ou na temporária do qBit (se o torrent ainda baixa outros)."""
    t = None
    for a in ARQ_TORRENT.get(qbit_nome, []):
        t = a
    if not t:
        return None, "torrent não está no qBit"
    if t["state"] in ("moving", "checkingDL", "checkingUP"):
        return None, "qBit ainda está movendo/conferindo"
    for pasta in (t.get("save_path"), t.get("download_path")):
        if not pasta:
            continue
        p = dentro(raiz + pasta.rstrip("/"), qbit_nome)
        if p and os.path.isfile(p) and os.path.getsize(p) == tamanho:
            return p, None
    return None, "arquivo não encontrado no servidor com o tamanho certo"


ARQ_TORRENT: dict = {}


def apagar_cancelados():
    """Arquivos de pedidos apagados pela interface antes de irem para o PC, num torrent que outros pedidos ainda
    usam (o app já desligou o arquivo no qBit; o torrent inteiro sem uso o próprio qBit apaga). Apaga da pasta final
    ou da de incompletos e confirma ao app."""
    lista = app("/api/worker/apagar") or []
    if not lista:
        return
    raiz = base.raiz_midia()
    info = {t["hash"]: t for t in json.loads(base.qbit("/torrents/info?hashes=" + "|".join({x["infohash"] for x in lista})))}
    for x in lista:
        t = info.get(x["infohash"])
        apagados = []
        for d in ((t.get("save_path"), t.get("download_path")) if t else ()):
            p = dentro(raiz + d.rstrip("/"), x["qbit_nome"]) if d else None
            if p and os.path.isfile(p):
                if not TESTE:
                    os.remove(p)
                apagados.append(p)
        log(f"apagar (pedido apagado na interface): {x['qbit_nome']} → "
            + (", ".join(apagados) if apagados else "já não estava no disco" + ("" if t else " (torrent fora do qBit)")))
        if not TESTE:
            app(f"/api/worker/apagar/{x['id']}", {})


def _ps_longo(pc, script, timeout):
    """base.ps com tempo maior (o Get-FileHash de um ISO de 8 GB num HD leva minutos)."""
    import base64
    script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; " + script
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    return base.ssh(pc, f"powershell -NoProfile -NonInteractive -EncodedCommand {enc}", timeout=timeout)


def conferir_hash(pc, arquivos_host, destino):
    """SHA-256 de cada arquivo no servidor (mesmo limite de leitura do modo cópia) × no PC (Get-FileHash).
    O torrent já garante o arquivo do servidor; isto pega a cópia que chegou corrompida no PC. Se não bater, apaga
    o arquivo do PC (a próxima rodada copia de novo) e falha."""
    for p, tam in arquivos_host:
        nome = os.path.basename(p)
        r = subprocess.run(base.leitor_tar(["sha256sum", p], "minerva"), capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"sha256 no servidor falhou: {r.stderr.strip()[-150:]}")
        local = r.stdout.split()[0].lower()
        alvo = f"{destino}/{nome}".replace("'", "''")
        r = _ps_longo(pc, f"(Get-FileHash -Algorithm SHA256 -LiteralPath '{alvo}').Hash", timeout=max(600, tam / 20e6))
        remoto = (r.stdout.strip().splitlines() or [""])[-1].strip().lower()
        if remoto != local:
            base.ps(pc, f"Remove-Item -LiteralPath '{alvo}' -Force")
            raise RuntimeError(f"{nome} chegou diferente no PC (SHA-256 não confere) — apagado, copio de novo")


# ---------- conversão (formato do pedido: app/conversao.py) ----------
VEL_CONVERSAO = 30e6   # B/s, estimativa para não começar uma entrega que cruze a faixa bloqueada
ISO2GOD = "/usr/local/bin/iso2god"


def nome_seguro(texto):
    t = re.sub(r'[<>:"/\\|?*\'`$]', "", texto)
    return re.sub(r"\s+", " ", t).strip(" .") or "Jogo"


def _rodar(cmd, etapa):
    r = subprocess.run(base.leitor_tar(cmd, "minerva"), capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise RuntimeError(f"{etapa} falhou: {(r.stderr or r.stdout).strip()[-200:]}")


XDVDFS = b"MICROSOFT*XBOX*MEDIA"
# onde começa o sistema de arquivos do jogo dentro da ISO: ISO "limpa"/XISO, XGD2 e XGD3 (360), XGD1 (Xbox clássico)
XDVDFS_INICIOS = (0, 0xFD90000, 0x2080000, 0x18300000)
SETOR = 2048


def extrair_xiso(iso, destino):
    """Extrai uma ISO do Xbox 360 (sistema de arquivos XDVDFS) em `destino`, sem programa externo.
    → (nº de arquivos, tamanho do maior). Tabela de diretório = árvore binária de entradas
    (esquerda u16, direita u16 em palavras de 4 bytes; setor u32; tamanho u32; atributos u8; nome)."""
    with open(iso, "rb") as f:
        for inicio in XDVDFS_INICIOS:
            f.seek(inicio + 32 * SETOR)
            if f.read(20) == XDVDFS:
                break
        else:
            raise RuntimeError("não é uma ISO de Xbox (XDVDFS não encontrado)")
        raiz_setor, raiz_tam = struct.unpack("<II", f.read(8))
        total = os.fstat(f.fileno()).st_size
        cont = {"n": 0, "maior": 0}

        def ler_dir(setor, tam, pasta, prof):
            if not tam:
                return
            if prof > 32 or inicio + setor * SETOR + tam > total:
                raise RuntimeError("ISO de Xbox corrompida (diretório fora do arquivo)")
            f.seek(inicio + setor * SETOR)
            tabela = f.read(tam)
            pilha, vistos = [0], set()
            while pilha:
                off = pilha.pop()
                if off in vistos or off + 14 > len(tabela):
                    continue
                vistos.add(off)
                esq, dire, ini, tamanho, attr, n = struct.unpack_from("<HHIIBB", tabela, off)
                if esq == 0xFFFF or not n:              # enchimento do fim do setor / diretório vazio
                    continue
                nome = tabela[off + 14:off + 14 + n].decode("latin-1")
                if nome in (".", "..") or any(x in nome for x in '/\\\0:'):
                    raise RuntimeError(f"nome inválido na ISO: {nome!r}")
                pilha += [x * 4 for x in (esq, dire) if x]
                alvo = os.path.join(pasta, nome)
                if attr & 0x10:
                    os.makedirs(alvo, exist_ok=True)
                    ler_dir(ini, tamanho, alvo, prof + 1)
                    continue
                if inicio + ini * SETOR + tamanho > total:
                    raise RuntimeError(f"ISO de Xbox incompleta ({nome} passa do fim do arquivo)")
                f.seek(inicio + ini * SETOR)
                falta = tamanho
                with open(alvo, "wb") as o:
                    while falta:
                        bloco = f.read(min(falta, 8 << 20))
                        if not bloco:
                            raise RuntimeError(f"ISO de Xbox incompleta ({nome})")
                        o.write(bloco)
                        falta -= len(bloco)
                cont["n"] += 1
                cont["maior"] = max(cont["maior"], tamanho)

        os.makedirs(destino, exist_ok=True)
        ler_dir(raiz_setor, raiz_tam, destino, 0)
    if not cont["n"]:
        raise RuntimeError("a ISO de Xbox não tem arquivos")
    return cont["n"], cont["maior"]


def _sem_disco(nome):
    """"Final Fantasy VII (USA) (Disc 2)" → "Final Fantasy VII (USA)" (agrupa os discos no .m3u)."""
    return re.sub(r"\s*\((Disc|Disk|CD) \d+[^)]*\)", "", nome).strip()


def converter(p, locais):
    """locais = [(caminho_no_host, tamanho, subpasta, converter)]. Converte os que têm `converter` ("chd"/"god"/"xex"),
    um por vez, num diretório temporário ao lado deles (disco de mídia).
    → (tmp, saida): `saida` tem a árvore a copiar para a pasta do pedido no PC (<subpasta>/...). Quem chama apaga
    `tmp`. Os arquivos sem `converter` não entram (vão pela cópia normal)."""
    alvo = [(c, t, s, v) for c, t, s, v in locais if v]
    if not alvo:
        raise RuntimeError("nada para converter")
    perto = os.path.dirname(alvo[0][0])
    tmp = os.path.join(perto, f".minerva-conv-{p['id']}")
    shutil.rmtree(tmp, ignore_errors=True)
    if shutil.disk_usage(perto).free < sum(t for _, t, _, _ in alvo) + 3 * max(t for _, t, _, _ in alvo) + 5e9:
        raise RuntimeError("pouco espaço no disco de mídia para converter")
    saida = os.path.join(tmp, "saida")
    os.makedirs(saida)
    chds: dict = {}                                     # subpasta → [nomes .chd] (para o .m3u)
    p["_saidas"] = saidas = {}                          # caminho de origem → nomes finais (gamelist do R36S)
    for n, (c, t, sub, fmt) in enumerate(alvo):
        extr = os.path.join(tmp, f"zip{n}")
        os.makedirs(extr)
        if c.lower().endswith(".zip"):
            with zipfile.ZipFile(c) as z:
                z.extractall(extr)                      # extractall já descarta caminhos absolutos e ".."
        else:                                           # arquivo solto: link no mesmo disco, sem copiar
            os.link(c, os.path.join(extr, os.path.basename(c)))

        def achados(*exts):
            return sorted(os.path.join(d, f) for d, _, fs in os.walk(extr) for f in fs if f.lower().endswith(exts))
        dest = os.path.join(saida, sub) if sub else saida
        os.makedirs(dest, exist_ok=True)
        if fmt == "chd":
            fontes = achados(".cue", ".gdi") or achados(".iso")
            if not fontes:
                raise RuntimeError(f"nenhum .cue/.gdi/.iso em {os.path.basename(c)}")
            for f in fontes:
                out = os.path.join(dest, os.path.splitext(os.path.basename(f))[0] + ".chd")
                _rodar(["chdman", "createcd", "-i", f, "-o", out], "chdman")
                chds.setdefault(sub, []).append(os.path.basename(out))
                saidas.setdefault(c, []).append(os.path.basename(out))
        elif fmt == "god":
            isos = achados(".iso")
            if not isos:
                raise RuntimeError(f"nenhum .iso em {os.path.basename(c)}")
            for iso in isos:                            # vários discos: mesmo TitleID, um pacote por disco
                _rodar([ISO2GOD, "--trim", iso, os.path.join(dest, nome_seguro(p["titulo"]))], "iso2god")
        elif fmt == "xex":                              # pasta extraída (default.xex), para mods
            isos = achados(".iso")
            if not isos:
                raise RuntimeError(f"nenhum .iso em {os.path.basename(c)}")
            for i, iso in enumerate(isos, 1):
                nome = nome_seguro(p["titulo"]) + (f" (Disco {i})" if len(isos) > 1 else "")
                _, maior = extrair_xiso(iso, os.path.join(dest, nome))
                p["_maior_arquivo"] = max(p.get("_maior_arquivo", 0), maior)
        else:
            raise RuntimeError(f"formato desconhecido: {fmt}")
        shutil.rmtree(extr, ignore_errors=True)
    for sub, nomes in chds.items():                     # vários discos do mesmo jogo → .m3u (o ArkOS troca o disco)
        grupos: dict = {}
        for x in nomes:
            grupos.setdefault(_sem_disco(os.path.splitext(x)[0]), []).append(x)
        for base_nome, discos in grupos.items():
            if len(discos) > 1:
                m3u = nome_seguro(base_nome) + ".m3u"
                with open(os.path.join(saida, sub, m3u), "w", encoding="utf-8", newline="\n") as f:
                    f.write("\n".join(sorted(discos)) + "\n")
                for c, nomes_c in saidas.items():      # o jogo aparece pelo .m3u; os discos ficam escondidos
                    if set(nomes_c) & set(discos):
                        saidas[c] = [m3u] + [f"!{x}" for x in nomes_c]
    return tmp, saida


def _relativos(raiz):
    return sorted(os.path.relpath(os.path.join(d, f), raiz).replace(os.sep, "/")
                  for d, _, fs in os.walk(raiz) for f in fs)


def _lista_ps(rels):
    return "@(" + ",".join("'" + x.replace("'", "''") + "'" for x in rels) + ")"


def _lotes(rels, limite=1500):
    """Caminhos em lotes curtos: o comando vai em -EncodedCommand (UTF-16 em Base64, ~2,7× maior) e o Windows corta
    a linha de comando em ~8 mil caracteres ("Linha de comando muito longa" com as dezenas de arquivos de um GOD)."""
    lote, tam = [], 0
    for x in rels:
        if lote and tam + len(x) + 3 > limite:
            yield lote
            lote, tam = [], 0
        lote.append(x)
        tam += len(x) + 3
    if lote:
        yield lote


def copiar_arvore(pc, raiz, destino):
    """Copia a árvore `raiz` (saída da conversão) para `destino` no PC; confere tamanho e SHA-256 de cada arquivo."""
    rels = _relativos(raiz)
    tamanhos = {x: os.path.getsize(os.path.join(raiz, x)) for x in rels}
    alvo = destino.replace("'", "''")

    def remotos():
        achados = {}
        for lote in _lotes(rels):
            r = base.ps(pc, f"[IO.Directory]::CreateDirectory('{alvo}') | Out-Null; {_lista_ps(lote)} | % {{ "
                            f"$f = Join-Path '{alvo}' $_; if (Test-Path -LiteralPath $f) {{ $_ + '|' + (Get-Item -LiteralPath $f).Length }} }}")
            if r.returncode:
                raise RuntimeError(r.stderr.strip()[-200:])
            achados.update({l.rsplit("|", 1)[0]: int(l.rsplit("|", 1)[1]) for l in r.stdout.splitlines() if "|" in l})
        return achados

    for _ in range(3):
        if all(remotos().get(x) == t for x, t in tamanhos.items()):
            break
        leitor = subprocess.Popen(base.leitor_tar(["tar", "--format=pax", "-cf", "-", "-C", raiz] + rels, "minerva"),
                                  stdout=subprocess.PIPE)
        r = base.ssh(pc, f'tar -xf - -C "{destino}"', entrada=leitor.stdout, timeout=None)
        leitor.stdout.close()
        leitor.wait()
        if r.returncode or leitor.returncode:
            log(f"erro copiando a conversão: tar {leitor.returncode}, ssh {r.returncode} {r.stderr.strip()[-150:]}")
            time.sleep(30)
    erradas = [x for x, t in tamanhos.items() if remotos().get(x) != t]
    if erradas:
        raise RuntimeError(f"{len(erradas)} arquivo(s) convertidos não conferem no PC (ex.: {erradas[0]})")
    locais = {}
    for x in rels:
        r = subprocess.run(base.leitor_tar(["sha256sum", os.path.join(raiz, x)], "minerva"), capture_output=True, text=True)
        locais[x] = r.stdout.split()[0].lower() if r.returncode == 0 else ""
    remoto = {}
    for lote in _lotes(rels):
        r = _ps_longo(pc, f"{_lista_ps(lote)} | % {{ (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path '{alvo}' $_)).Hash "
                          f"+ '|' + $_ }}", timeout=max(900, sum(tamanhos[x] for x in lote) / 20e6))
        remoto.update({l.split("|", 1)[1]: l.split("|", 1)[0].lower() for l in r.stdout.splitlines() if "|" in l})
    ruins = [x for x in rels if not locais[x] or remoto.get(x) != locais[x]]
    if ruins:
        for lote in _lotes(ruins):
            base.ps(pc, f"{_lista_ps(lote)} | % {{ Remove-Item -LiteralPath (Join-Path '{alvo}' $_) -Force -ErrorAction SilentlyContinue }}")
        raise RuntimeError(f"{len(ruins)} arquivo(s) convertidos chegaram diferentes no PC (SHA-256) — apagados, copio de novo")
    return len(rels)


def copiar(pc, arquivos_host, destino):
    """arquivos_host = [(caminho_no_host, tamanho)]. Copia para `destino` (pasta no PC) e confere os tamanhos."""
    def remotos():
        r = base.ps(pc, f"[IO.Directory]::CreateDirectory('{destino}') | Out-Null; "  # New-Item do PS 5.1 não tem -LiteralPath
                        f"Get-ChildItem -File -LiteralPath '{destino}' | % {{ $_.Name + '|' + $_.Length }}")
        if r.returncode:
            raise RuntimeError(r.stderr.strip()[-200:])
        return {l.rsplit("|", 1)[0]: int(l.rsplit("|", 1)[1]) for l in r.stdout.splitlines() if "|" in l}

    for _ in range(3):
        ja = remotos()
        faltam = [(p, s) for p, s in arquivos_host if ja.get(os.path.basename(p)) != s]
        if not faltam:
            return
        for p, s in faltam:
            # leitor_tar: pausa os torrents / limita a leitura no host do homelab (modo cópia), senão só nice
            leitor = subprocess.Popen(base.leitor_tar(["tar", "--format=pax", "-cf", "-", "-C", os.path.dirname(p),
                                                       os.path.basename(p)], "minerva"), stdout=subprocess.PIPE)
            r = base.ssh(pc, f'tar -xf - -C "{destino}"', entrada=leitor.stdout, timeout=None)
            leitor.stdout.close()
            leitor.wait()
            if r.returncode or leitor.returncode:
                log(f"erro copiando {os.path.basename(p)}: tar {leitor.returncode}, ssh {r.returncode} {r.stderr.strip()[-150:]}")
                time.sleep(30)
    ja = remotos()
    erradas = [os.path.basename(p) for p, s in arquivos_host if ja.get(os.path.basename(p)) != s]
    if erradas:
        raise RuntimeError(f"{len(erradas)} arquivo(s) não conferem no PC (ex.: {erradas[0]})")


# ---------- arte e gamelist.xml do R36S (ArkOS / EmulationStation) ----------
PASTA_ARTE = "downloaded_images"


def mesclar_gamelist(antigo, entradas, existentes):
    """gamelist.xml novo (bytes). `antigo` = o que já estava na pasta (bytes ou None); `entradas` = [{"path", "name",
    "image", "hidden"}]; `existentes` = nomes dos arquivos que estão na pasta. Jogo que já estava é atualizado (nome,
    imagem) sem perder o resto (vezes jogado, favorito...); entrada de arquivo que não existe mais na pasta sai (os
    gamelists de pacotes prontos listam centenas de jogos que não estão lá)."""
    raiz = None
    if antigo:
        try:
            raiz = ET.fromstring(antigo)
        except ET.ParseError:
            raiz = None
    if raiz is None or raiz.tag != "gameList":
        raiz = ET.Element("gameList")
    novas = {e["path"]: e for e in entradas}
    for g in list(raiz.findall("game")):
        caminho = (g.findtext("path") or "").strip()
        nome = caminho[2:] if caminho.startswith("./") else caminho
        if caminho in novas:
            continue
        if nome and "/" not in nome and nome not in existentes:
            raiz.remove(g)
    por_caminho = {(g.findtext("path") or "").strip(): g for g in raiz.findall("game")}
    for e in novas.values():
        g = por_caminho.get(e["path"])
        if g is None:
            g = ET.SubElement(raiz, "game")
            ET.SubElement(g, "path").text = e["path"]
        for campo in ("name", "image", "hidden"):
            valor = e.get(campo)
            filho = g.find(campo)
            if valor:
                if filho is None:
                    filho = ET.SubElement(g, campo)
                filho.text = valor
            elif filho is not None and campo == "hidden":
                g.remove(filho)
    ET.indent(raiz, "  ")
    return b'<?xml version="1.0"?>\n' + ET.tostring(raiz, encoding="utf-8") + b"\n"


def entradas_r36s(locais, info_arte):
    """Por pasta (subpasta do pedido): [(rom, título, jogo_id, escondido)]. `locais` = [(caminho, tam, sub, conv)];
    `info_arte` = caminho → (jogo_id, título); `saidas` (do converter) = caminho → nomes finais."""
    pastas: dict = {}
    for c, _, sub, _ in locais:
        if c not in info_arte:
            continue
        jid, titulo = info_arte[c]
        for nome in info_arte.get(("saidas", c)) or [os.path.basename(c)]:
            lista = pastas.setdefault(sub, [])
            if all(x[0] != nome.lstrip("!") for x in lista):  # os 2 discos apontam para o mesmo .m3u
                lista.append((nome.lstrip("!"), titulo, jid, nome.startswith("!")))
    return pastas


def entregar_arte(pc, pasta, pastas):
    """Grava downloaded_images/<rom>.png e o gamelist.xml em cada pasta. → (com arte, sem arte). Nunca derruba a
    entrega: quem chama pega a exceção e só avisa."""
    com, sem = 0, []
    for sub, roms in pastas.items():
        destino = pasta + ("/" + sub if sub else "")
        alvo = destino.replace("'", "''")
        with tempfile.TemporaryDirectory(prefix="minerva-arte-") as tmp:
            imgs, entradas, cache = [], [], {}
            for rom, titulo, jid, escondido in roms:
                base_rom = os.path.splitext(rom)[0]
                e = {"path": f"./{rom}", "name": titulo if not escondido else base_rom}
                if escondido:
                    e["hidden"] = "true"
                else:
                    if jid not in cache:
                        cache[jid] = app_bytes(f"/api/worker/arte/{jid}")
                    if cache[jid]:
                        arq = os.path.join(tmp, base_rom + ".png")
                        with open(arq, "wb") as f:
                            f.write(cache[jid])
                        imgs.append((arq, len(cache[jid])))
                        e["image"] = f"./{PASTA_ARTE}/{base_rom}.png"
                        com += 1
                    else:
                        sem.append(titulo)
                entradas.append(e)
            if imgs:
                copiar(pc, imgs, f"{destino}/{PASTA_ARTE}")
            r = base.ps(pc, f"$f = Join-Path '{alvo}' 'gamelist.xml'; if (Test-Path -LiteralPath $f) "
                            "{ [Convert]::ToBase64String([IO.File]::ReadAllBytes($f)) }; '---'; "
                            f"Get-ChildItem -File -LiteralPath '{alvo}' | % {{ $_.Name }}")
            if r.returncode:
                raise RuntimeError(r.stderr.strip()[-200:])
            antes, _, lista = r.stdout.partition("---")
            import base64
            antigo = base64.b64decode("".join(antes.split())) if antes.strip() else None
            existentes = {l.strip() for l in lista.splitlines() if l.strip()}
            novo = os.path.join(tmp, "gamelist.xml.minerva")
            with open(novo, "wb") as f:
                f.write(mesclar_gamelist(antigo, entradas, existentes))
            base.ps(pc, f"Remove-Item -LiteralPath (Join-Path '{alvo}' 'gamelist.xml.minerva') -Force -ErrorAction SilentlyContinue")
            copiar(pc, [(novo, os.path.getsize(novo))], destino)
            r = base.ps(pc, f"Move-Item -LiteralPath (Join-Path '{alvo}' 'gamelist.xml.minerva') "
                            f"-Destination (Join-Path '{alvo}' 'gamelist.xml') -Force")
            if r.returncode:
                raise RuntimeError(f"gamelist.xml: {r.stderr.strip()[-200:]}")
    return com, sem


def enviar_agenda(dias=4):
    """Faixas bloqueadas dos próximos dias (já com feriados) + velocidade da cópia → previsão de chegada no app."""
    hoje = dt.date.today()
    faixas = [[a.timestamp(), b.timestamp(), nome] for n in range(dias)
              for a, b, nome in base.bloqueios(hoje + dt.timedelta(days=n))]
    if TESTE:
        print(f"  [app] agenda: {len(faixas)} faixas")
        return
    app("/api/worker/agenda", {"faixas": faixas, "velocidade_mb_s": base.VELOCIDADE / 1e6})


def main():
    try:
        est = json.load(open(ESTADO))
    except Exception:  # noqa: BLE001
        est = {}

    def primeira_vez(pid, chave):
        e = est.setdefault(str(pid), {})
        if e.get(chave):
            return False
        e[chave] = time.time()
        return True

    if base.MODO_COPIA and not TESTE:
        base.MODO_COPIA.limpar()
    try:
        apagar_cancelados()
    except AppForaDoAr as e:
        # CT210 subindo, reinício do container: uma linha só e tenta na próxima rodada, em vez de três erros +
        # traceback no log a cada 5 min (visto em 10/12 e 14/12/2026 depois do boot do host).
        log(f"app fora do ar ({e.reason}); rodada pulada")
        return
    except Exception as e:  # noqa: BLE001 — não impede as entregas
        log(f"apagar cancelados falhou: {e}")
    try:
        enviar_agenda()
    except Exception as e:  # noqa: BLE001 — a previsão é só informativa
        log(f"agenda para a previsão falhou: {e}")
    pend = app("/api/worker/entregas")
    if not pend:
        return
    hashes = {a["infohash"] for p in pend for a in p["arquivos"]}
    for t in json.loads(base.qbit("/torrents/info?hashes=" + "|".join(hashes))):
        for p in pend:
            for a in p["arquivos"]:
                if a["infohash"] == t["hash"]:
                    ARQ_TORRENT.setdefault(a["qbit_nome"], []).append(t)
    raiz = base.raiz_midia()
    acordados = set()
    pc_falhou = set()  # PC que falhou nesta rodada: não tenta os outros pedidos dele (nem outro WoL de 6 min)

    for p in pend:
        pid, pc = p["id"], base.PCS.get(p["pc"] or "")
        rotulo = f"**{p['titulo']}** ({p['plataforma']} · {p['versao']})"
        if not pc:
            log(f"#{pid}: usuário {p['usuario']} sem PC configurado")
            if primeira_vez(pid, "sem_pc"):
                relatar(pid, "erro", f"o usuário {p['usuario']} não tem PC configurado")
            continue
        if p["pc"] in pc_falhou:
            log(f"#{pid}: pulado — a entrega anterior para o {pc['nome']} falhou nesta rodada")
            continue
        fmt = p.get("formato") or "original"
        t_conv = p["tamanho"] / VEL_CONVERSAO if fmt != "original" else 0
        motivo = base.bloqueado(p["tamanho"] / base.VELOCIDADE + t_conv + 600)
        if motivo:
            log(f"#{pid}: esperando ({motivo}) — {p['titulo']}")
            if primeira_vez(pid, "esperando"):
                relatar(pid, "baixado", f"vai para o {pc['nome']} depois do {motivo}")
                if not TESTE:
                    avisar(pid, f"🕔 {rotulo}, pedido por {p['usuario']}, já baixou e vai para o {pc['nome']} depois do {motivo}.")
            continue
        locais, problema, info_arte = [], None, {}
        for a in p["arquivos"]:
            caminho, problema = local_do_arquivo(raiz, a["qbit_nome"], a["tamanho"])
            if not caminho:
                break
            conv = a.get("converter") or (fmt if fmt in ("chd", "god", "xex") and not a.get("subpasta") else None)  # app antigo
            locais.append((caminho, a["tamanho"], a.get("subpasta") or "", conv))
            if a.get("arte_jogo"):
                info_arte[caminho] = (a["arte_jogo"], a.get("arte_nome") or p["titulo"])
        if problema:
            log(f"#{pid}: {problema} — {p['titulo']}")
            if "movendo" not in problema and primeira_vez(pid, "sumiu"):
                relatar(pid, "erro", problema)
                if not TESTE:
                    avisar(pid, f"❌ {rotulo}, pedido por {p['usuario']}: {problema}. Peça de novo pelo minerva.home.")
            continue
        log(f"#{pid}: copiar {p['titulo']} ({gb(p['tamanho'])}) → {pc['nome']}")
        if TESTE:
            continue
        tmp_conv, saida_conv, nota_conv = None, None, ""
        try:
            if relatar(pid, "entregando").get("cancelado"):
                log(f"#{pid}: apagado na interface — não copia")
                continue
            if any(x[3] for x in locais):  # converte antes de ligar o PC (pode levar uns minutos)
                try:
                    tc = time.time()
                    tmp_conv, saida_conv = converter(p, locais)
                    log(f"#{pid}: convertido para {fmt} em {(time.time() - tc) / 60:.0f} min")
                except Exception as e:  # noqa: BLE001 — sem conversão, vai o .zip original
                    log(f"#{pid}: conversão para {fmt} falhou: {e}")
                    nota_conv = f" ⚠️ A conversão para {fmt.upper()} falhou ({str(e)[:120]}); foi o .zip original."
                    if tmp_conv:
                        shutil.rmtree(tmp_conv, ignore_errors=True)
                    tmp_conv = saida_conv = None
            if p["pc"] not in acordados and not base.online(pc):
                log(f"{pc['nome']} desligado → WoL")
                if not base.acordar(pc):
                    raise RuntimeError(f"o {pc['nome']} não ligou pelo WoL em 6 min")
                acordados.add(p["pc"])
            pasta = base.escolher_destino(pc, p["tamanho"]).rstrip("/") + "/" + p["destino_relativo"]
            t0 = time.time()
            # convertidos vão pela árvore da conversão (já confere SHA-256); o resto, como sempre
            normais = [x for x in locais if not (saida_conv and x[3])]
            if saida_conv:
                copiar_arvore(pc, saida_conv, pasta)
                nota_conv = (f" Convertido para GOD: copie a pasta `{nome_seguro(p['titulo'])}\\<TitleID>` para "
                             "`Content\\0000000000000000` no HD do Xbox." if fmt == "god" else
                             f" Extraído em pasta: copie `{nome_seguro(p['titulo'])}` para o HD do Xbox (ex.: `Games`) e "
                             "inclua essa pasta nos caminhos de busca do Aurora (Settings → Content)."
                             + (" ⚠️ Tem arquivo acima de 4 GB: não cabe em pendrive/HD FAT32 — use o HD formatado pelo "
                                "Xbox ou peça em GOD." if p.get("_maior_arquivo", 0) >= 4 << 30 else "") if fmt == "xex" else
                             " CDs convertidos para .chd." if fmt == "cartao" else " Convertido para .chd.")
            if fmt == "cartao":
                nota_conv += " Copie a pasta `roms` para o cartão do R36S (junta com a que já existe)."
            subs = sorted({x[2] for x in normais})
            for sub in subs:  # jogo na pasta da plataforma; DLC/Updates em subpastas
                copiar(pc, [(c, t) for c, t, s, _ in normais if s == sub], pasta + ("/" + sub if sub else ""))
            for sub in subs:  # depois de tudo copiado: confere byte a byte (SHA-256)
                conferir_hash(pc, [(c, t) for c, t, s, _ in normais if s == sub], pasta + ("/" + sub if sub else ""))
            nota_arte = ""
            if info_arte:  # R36S: arte 640×480 + gamelist.xml; se falhar, a entrega vale do mesmo jeito
                try:
                    for c in info_arte.copy():
                        if c in p.get("_saidas", {}) and saida_conv:
                            info_arte[("saidas", c)] = p["_saidas"][c]
                    com, sem = entregar_arte(pc, pasta, entradas_r36s(locais, info_arte))
                    nota_arte = (f" Arte do R36S e gamelist.xml prontos ({com} jogo(s))" +
                                 (f"; sem imagem: {', '.join(sem[:5])}{'…' if len(sem) > 5 else ''}" if sem else "") + ".")
                    log(f"#{pid}: arte R36S {com} ok, {len(sem)} sem imagem")
                except Exception as e:  # noqa: BLE001
                    log(f"#{pid}: arte R36S falhou: {e}")
                    nota_arte = " ⚠️ A arte do R36S/gamelist.xml não foi gravada desta vez."
            r = relatar(pid, "entregue", destino=pasta, conferido="sha256")
            for nome in r.get("apagar_arquivos", []):  # torrent ainda tem outros pedidos: apaga só este arquivo
                for t in ARQ_TORRENT.get(nome, []):
                    for d in (t.get("save_path"), t.get("download_path")):
                        alvo = dentro(raiz + d.rstrip("/"), nome) if d else None
                        if alvo and os.path.isfile(alvo):
                            os.remove(alvo)
            mins = (time.time() - t0) / 60
            janela = pasta.replace("/", "\\")
            avisar(pid, f"💾 {rotulo}, pedido por {p['usuario']}, está no {pc['nome']} em `{janela}`"
                        + (" (DLC/atualizações nas subpastas DLC e Updates)" if fmt != "cartao" and any(x[2] for x in locais) else "") + " "
                        f"({len(locais)} arquivo(s), {gb(p['tamanho'])}, {mins:.0f} min, conferido por SHA-256). Apagado do servidor." + nota_conv
                        + nota_arte)
            log(f"#{pid}: ok em {mins:.0f} min → {pasta}")
            est.pop(str(pid), None)
            if tmp_conv:
                shutil.rmtree(tmp_conv, ignore_errors=True)
        except Exception as e:  # noqa: BLE001
            log(f"#{pid}: falhou: {e}")
            pc_falhou.add(p["pc"])
            if tmp_conv:
                shutil.rmtree(tmp_conv, ignore_errors=True)
                tmp_conv = None
            r = relatar(pid, "baixado", f"cópia falhou, tento de novo em 5 min: {str(e)[:200]}", falhou=True)
            if primeira_vez(pid, "erro_copia"):
                parados = r.get("parados") or []
                avisar(pid, f"❌ Não consegui copiar {rotulo} para o {pc['nome']}: {str(e)[:300]}\n"
                            "Continua no servidor; tento de novo a cada 5 min (sem repetir este aviso)."
                            + (f"\n⏸️ Os outros pedidos de {p['usuario']} ({', '.join('#' + str(x) for x in parados)}) "
                               "pararam e voltam quando este for entregue." if parados else
                               f"\n⏸️ Os próximos pedidos de {p['usuario']} só começam depois que este for entregue."))

    if not TESTE:  # antes de desligar os PCs: um erro lá não pode fazer os avisos "1ª vez" se repetirem
        os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
        vivos = {str(p["id"]) for p in pend}
        tmp = ESTADO + ".tmp"
        with open(tmp, "w") as f:
            json.dump({k: v for k, v in est.items() if k in vivos}, f)
        os.replace(tmp, ESTADO)
    if base.MODO_COPIA and not TESTE:
        base.MODO_COPIA.fim()  # retoma os torrents antes de desligar os PCs
    for chave in acordados:
        base.desligar(base.PCS[chave])  # não desliga se alguém começou a usar; nunca levanta exceção


if __name__ == "__main__":
    main()
