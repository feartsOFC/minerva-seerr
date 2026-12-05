"""PC falso para testar o worker sem Windows: uma pasta local faz o papel do disco do PC.

Imita só o que `entregar_arte` (worker/minerva_entrega.py) manda ao PC: o PowerShell que lê o gamelist.xml em base64 e
lista a pasta, o Remove-Item/Move-Item do gamelist.xml.minerva, e a cópia (`copiar`). Comando que ele não conhece
falha alto (returncode 1), para um comando novo no worker não passar despercebido no teste.
"""
import base64
import os
import re
import shutil
from types import SimpleNamespace

ARG = r"'((?:[^']|'')*)'"


def _lit(s):
    return s.replace("''", "'")


class PCFalso:
    def __init__(self, raiz):
        self.raiz = raiz
        self.comandos = []

    def local(self, caminho_pc):
        """'E:/torrents/Jogos/x' → <raiz>/E/torrents/Jogos/x"""
        return os.path.join(self.raiz, caminho_pc.replace(":", "").replace("\\", "/").lstrip("/"))

    def _r(self, codigo=0, saida="", erro=""):
        return SimpleNamespace(returncode=codigo, stdout=saida, stderr=erro)

    def ps(self, pc, script, timeout=300):
        self.comandos.append(script)
        m = re.search(rf"Join-Path {ARG} 'gamelist.xml'; if \(Test-Path", script)
        if m and "ReadAllBytes" in script and "Get-ChildItem -File" in script:
            pasta = self.local(_lit(m.group(1)))
            arq = os.path.join(pasta, "gamelist.xml")
            b64 = base64.b64encode(open(arq, "rb").read()).decode() if os.path.isfile(arq) else ""
            nomes = sorted(f for f in os.listdir(pasta) if os.path.isfile(os.path.join(pasta, f))) if os.path.isdir(pasta) else []
            if not os.path.isdir(pasta):
                return self._r(1, "", "Get-ChildItem : Cannot find path")
            return self._r(0, (b64 + "\r\n" if b64 else "") + "---\r\n" + "".join(n + "\r\n" for n in nomes))
        m = re.fullmatch(rf"Remove-Item -LiteralPath \(Join-Path {ARG} 'gamelist.xml.minerva'\) -Force -ErrorAction SilentlyContinue", script)
        if m:
            arq = os.path.join(self.local(_lit(m.group(1))), "gamelist.xml.minerva")
            if os.path.exists(arq):
                os.remove(arq)
            return self._r()
        m = re.fullmatch(rf"Move-Item -LiteralPath \(Join-Path {ARG} 'gamelist.xml.minerva'\) -Destination \(Join-Path {ARG} 'gamelist.xml'\) -Force", script)
        if m:
            pasta = self.local(_lit(m.group(1)))
            os.replace(os.path.join(pasta, "gamelist.xml.minerva"), os.path.join(pasta, "gamelist.xml"))
            return self._r()
        return self._r(1, "", f"PC falso não conhece o comando: {script[:120]}")

    def copiar(self, pc, arquivos_host, destino):
        pasta = self.local(destino)
        os.makedirs(pasta, exist_ok=True)
        for caminho, tamanho in arquivos_host:
            assert os.path.getsize(caminho) == tamanho, caminho
            shutil.copyfile(caminho, os.path.join(pasta, os.path.basename(caminho)))
