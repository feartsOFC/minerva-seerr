# Arquitetura

```
 navegador ──(https)──▶ proxy reverso (opcional) ──▶ minerva-seerr :8000  (FastAPI + SQLite, um container)
                                                       │  índice (.torrent das coleções) ◀── cdn.minerva-archive.org
                                                       │  capas e fichas ◀── libretro-thumbnails (GitHub) · IGDB (Twitch) · LaunchBox
                                                       │
                                                       ├─▶ qBittorrent (Web API v2): torrent da coleção entra PARADO,
                                                       │   prioridade 0 em tudo, liga só os arquivos pedidos e inicia
                                                       │
 worker de entrega no host (cron 5 min, opcional) ◀── /api/worker/entregas (token)
   └─ WoL no PC do dono → cópia por SSH (tar → tar.exe) → confere tamanhos → avisa o app
      → app tira o arquivo do torrent (ou apaga o torrent) → aviso no Discord
```

Um processo só (uvicorn), um banco só (`data/minerva.db`), sem fila e sem serviço extra. Um laço em segundo plano
sincroniza o status com o qBittorrent a cada 20 s.

## Módulos

```
app/
  main.py            API JSON, laço de status, API do worker, link de configuração de uso único
  configurar.py      CLI: gera o link de configuração
  config.py          caminhos (MINERVA_DADOS), URL do índice, coleções padrão
  indexer/           bencode, torrent/infohash, magnet, banco (SQLite + FTS5 trigram), atualização, CLI
  catalog/           análise de nomes No-Intro/Redump (titles.py), catálogo por jogo/versão/complemento,
                     arcade.py (DAT do FBNeo), r36s.py (o que roda no R36S) e console360.py
                     (aba Xbox 360: sem mod × com mod/emulador), busca.py (busca tolerante: romanos,
                     siglas, acento) e cartao.py (monte seu cartão do R36S)
  meta/              libretro, IGDB, capas (lote: python -m app.meta.capas X360)
  pedidos.py         limites, envio ao qBit, sincronização, liberação, API do worker, pedido de cartão
  previsao.py        previsão de chegada no PC (fila de download + faixas bloqueadas do worker)
  conversao.py       formatos de entrega (original / .chd / GOD) por plataforma
  meta/arte_r36s.py  arte "mix" 640×480 do R36S (tela do libretro + capa escolhida; cache em data/capas/NNN/<id>-r36s-*.png),
                     servida ao worker em GET /api/worker/arte/{jogo}; o worker grava downloaded_images/ e mescla o gamelist.xml
  meta/retroachievements.py  jogadores por jogo no RetroAchievements (Web API Key do usuário; 1 chamada/s,
                     cache de 30 dias em ra_jogadores; jogos.ra_id/ra_conquistas/ra_jogadores)
  qbit.py            cliente da Web API v2 do qBittorrent
  usuarios.py        usuários, senhas (PBKDF2), sessões; CLI
  web/               páginas (Jinja + HTMX + Alpine locais) e CSS
worker/minerva_entrega.py   entrega no PC (roda no host, fora do container)
tests/                      unittest (os de web/API pulam sem FastAPI instalado)
```

## 1. Indexador

- Lê a listagem plana do CDN (`/` lista os `.torrent`), filtra pelas coleções escolhidas e baixa com
  `If-Modified-Since`. Coleção sem mudança volta 304 e não é baixada de novo.
- Decodifica o bencode guardando os bytes exatos do dicionário `info`, e o infohash v1 é o SHA-1 desses bytes.
- **`so=` (BEP 53)** é o índice do arquivo em `info.files`, **contando** os arquivos de enchimento (padding,
  BEP 47: `attr` com `p`, `.pad/…`, `_____padding_file…`). Eles saem da lista visível, mas a numeração continua
  a mesma.
- O qBittorrent **esconde** os paddings e põe a pasta-raiz no nome. Por isso a numeração dele é outra, e o app
  acha cada arquivo no qBit **pelo caminho**, nunca pelo número do `so=`.
- Busca: tabela FTS5 com tokenizer `trigram` sobre o nome dos arquivos (acha "guitar hero" e "hero III").

## 2. Catálogo

- `titles.analisar(nome)` separa título, região, idiomas, revisão (`Rev 1`, `v1.02`), disco (`Disc 2`,
  `Disco 2`, `Disque 2`, partes nomeadas como `Game Disc` e `Install Disc`) e tipo (jogo/demo/beta/bônus). O
  artigo final vai para a frente ("Legend of Zelda, The" → "The Legend of Zelda").
- Um **jogo** = plataforma + chave do título; uma **versão** = região + idiomas + revisão + tipo + extras; os
  discos da mesma versão andam juntos.
- A versão principal é escolhida por região (Brasil, EUA, Mundo, Europa, Japão) e pela revisão mais nova.
- IDs estáveis (`UNIQUE(plataforma_id, chave)`): reindexar não muda os links nem os pedidos.

## 3. Complementos (DLC e title updates)

As coleções `… (Digital)` e `… (Title Updates)` não criam jogos. Cada arquivo `(DLC)`/`(Addon)` ou `(vN)` é preso
ao jogo-base da mesma plataforma:
1. Prefixo mais longo antes de ` - ` igual ao título de um jogo ("Guitar Hero III - Legends of Rock - Muse Track
   Pack" → Guitar Hero III; rótulo "Muse Track Pack").
2. Algarismos romanos valem o mesmo que arábicos ("Assassin's Creed 2" → "Assassin's Creed II").
3. Sem nome igual, vale o **único** jogo cujo título começa pelo nome ("Minecraft" → "Minecraft - Xbox 360
   Edition"). Com dois candidatos, a DLC não é ligada, para não cair no jogo errado.

Arquivos sem jogo-base (jogos XBLA, DLC de jogo fora do catálogo) viram `avulso`. O vínculo é refeito sempre que
uma coleção muda.

## 3b. Arcade (FinalBurn Neo) e eXo

- **Arcade**: no torrent `FinalBurn Neo` os arquivos só têm o nome curto (`kof98.zip`). O app baixa o DAT oficial do
  FBNeo (GitHub `libretro/FBNeo`, cache de 7 dias em `data/dats/`) e tira dele o nome de verdade, o jogo-pai
  (`cloneof`), as dependências (`romof`) e o driver (`sourcefile`). Pelo driver o arcade vira cinco plataformas:
  Neo Geo, CPS1, CPS2, CPS3 e Arcade. Só a pasta `arcade/` entra (as de console repetem o No-Intro).
- Jogo = pai + clones; a versão principal é o pai, depois os clones, por último bootleg/hack.
- O set é **dividido**: o clone só tem o que muda. Por isso cada versão guarda em `arquivos.requer` a cadeia
  clone → pai → BIOS, e o pedido leva esses arquivos junto (o tamanho mostrado já soma tudo). A BIOS não vira jogo.
- Sem o DAT (sem rede e sem cache) os jogos aparecem pelo nome curto, todos em "Arcade".
- **eXo**: do torrent `eXo` (2,4 TB) só entram os jogos do eXoDOS (versão completa) e do eXoScummVM. Pacotes de
  idioma, mídia, Win3x/Win9x e utilitários ficam fora. Ano solto no nome (`Doom (1993)`) não conta como versão.

## 3c. Xbox clássico no Xbox 360

- `catalog/xbox360.py` marca `jogos.x360=1` (e `x360_obs`: região e problemas) nos jogos de Xbox que estão na lista
  oficial de retrocompatibilidade (`dados/xbox360_retro.json`). Roda sozinho sempre que a coleção do Xbox é
  reindexada.
- Casamento: título igual; senão prefixo/sufixo ("SpongeBob SquarePants: Battle for Bikini Bottom" × "Nickelodeon
  SpongeBob SquarePants - Battle for Bikini Bottom"), só com um candidato e com os mesmos números no título.
  Medido no Redump: 451 de 466.

## 4. Capas e fichas

- **libretro-thumbnails**: lista os arquivos do repositório da plataforma pela API do GitHub (cache de 7 dias),
  casa o nome com `difflib`. Uma trava de números impede pegar a continuação errada (Halo 2 ≠ Halo 3); casamento
  aproximado fica marcado como "incerto".
- **IGDB**: token client-credentials da Twitch, limite de 4 req/s, busca pelo título dentro da plataforma.
- **LaunchBox Games DB**: o banco aberto inteiro (`Metadata.zip`, ~110 MB) é baixado no máximo 1× por semana;
  lemos só as plataformas do catálogo e guardamos um índice de ~9 MB (`data/capas/_listas/launchbox.json`:
  título e nomes alternativos → frente, lombada, disco e cartucho, melhor região primeiro; o zip é apagado).
  O casamento roda em lote depois de cada atualização do índice (ou `POST /api/capas/launchbox`, ou
  `python -m app.meta.capas launchbox`, ~1,5 min). Chave igual ou sem espaços = certo; difflib ≥ 0,9 com a trava
  de números = incerto (só para quem não tem casamento certo de outra fonte).
- **Escolha da capa** (`capas.escolher`): cada fonte grava uma candidata em `capas_candidatas`; a melhor vai para
  `jogos.capa_*`. Ordem: libretro certo → LaunchBox certo → IGDB certo → os três incertos, nessa ordem → por
  último `launchbox_alt` (arte alternativa do LaunchBox para jogo sem `Box - Front`: `ALTERNATIVAS` em
  `meta/launchbox.py`, prints de fora; v0.10.0), que só entra em jogo sem nenhuma outra candidata. O
  libretro casa pelo nome exato do arquivo (região e revisão certas); o LaunchBox tem o scan na proporção real e
  os extras da caixa 3D; o IGDB padroniza tudo em 3:4 (deforma caixa de SNES/PS1) e fica para os modernos. Se a
  imagem escolhida falha no download, a candidata cai e a próxima assume. Libretro/LaunchBox desligados nos
  ajustes saem da escolha; o IGDB desligado só para de consultar a API. Medido em 29/11: 6.161 trocas na primeira
  rodada; jogos sem capa 13.364 → 10.064 (o resto é quase todo disco de demo/revista e jogo japonês obscuro).
- **Caixa 3D** (`_caixa.html` + CSS, sem biblioteca): a capa é a frente de uma caixa em CSS 3D, com a proporção
  real da imagem e a espessura do formato do console (DVD, CD, UMD, DS, estojo, papelão, flyer). Lombada, disco e
  cartucho vêm de `/capas/{id}/lombada|disco|cartucho` (WebP com transparência, em cache), só quando o casamento
  com o LaunchBox é certo ou a frente veio dele; o card só os pede quando existem, e a mídia só no primeiro hover.
  Sem lombada, usa a borda da capa escurecida; sem arte do disco, a própria capa vira o disco.
- **Movimento** (`static/minerva.css` + `static/minerva.js`): um estado só, `--k` (0 fechada → 1 aberta), move caixa,
  mídia e sombra, e os atrasos também dependem dele — abrindo, a caixa vira (~70°, a arte continua à vista) e a
  mídia sai de trás dela com uma leve mola e para ao lado (`--fim`, sem sobrepor); fechando, a mídia volta primeiro.
  A perspectiva fica na `.cena` (plana) e a mídia tem `z-index: -1`: ela não entra na ordenação 3D da caixa (o Chrome
  erra a ordem com lombadas grossas). O giro do disco são duas Web Animations em camadas (`.giro` faz a rampa de
  aceleração/frenagem, `.eixo` gira constante), sem JS por quadro; para no ângulo em que estava. Também: cards entram em cascata curta, capas
  aparecem com fade sobre o contorno da caixa, a grade escurece durante a busca, e o card "vira" a capa grande da
  página do jogo (View Transitions entre documentos, nome `capa`). `prefers-reduced-motion` desliga tudo.
- As imagens são reduzidas para JPEG de 480 px (~40–90 KB) e ficam em `data/capas`. Falhas só são tentadas de
  novo depois de 7 dias. Sem capa, o app desenha um SVG no estilo da interface.

## 5. Pedidos

1. Confere: a versão e os complementos pertencem ao jogo; o tamanho total (DLCs incluídas) cabe no limite; a
   cota diária (o admin não tem); e não há pedido ativo repetido.
2. Status inicial `aguardando_vez`, ou `aguardando_aprovacao` se a aprovação estiver ligada e quem pediu não for admin.
   **Fila**: só vai para o qBit se houver vaga — no máximo `baixando_max` pedidos (padrão 1; 0 = sem limite) em
   `na_fila`/`baixando`/`pausado`. Sem vaga, fica em `aguardando_vez`; a sincronização manda o próximo, por ordem
   de pedido, quando um vira `baixado` ou é cancelado. Um pedido em `sem_espaco` não ocupa vaga.
3. **Envio ao qBit**: se o torrent da coleção ainda não existe, ele entra **parado**, com todos os arquivos em
   prioridade 0. Depois o app liga só os do pedido e inicia. Se já existe (outro pedido da mesma coleção), só
   liga os arquivos novos.
4. Se o espaço livre no qBit menos o que falta baixar dos pedidos ativos ficar abaixo do mínimo → `sem_espaco`.
   O pedido começa sozinho quando liberar.
5. **Sincronização** (20 s): progresso por arquivo e velocidade; `baixado` quando todos os arquivos chegam a 100%.
   A cada 5 min, **conferência**: nos torrents dos pedidos em andamento, arquivo ligado que nenhum pedido usa é
   desligado ("carona" que divide pedaço com o arquivo pedido) e arquivo de pedido baixando que ficou desligado e
   incompleto é religado. Tudo vai para o log (`conferência …`); nada é apagado do disco.
6. **Liberação** (entregue ou cancelado): se nenhum outro pedido ativo usa o torrent, apaga o torrent com os
   arquivos. Se não, só põe os arquivos deste pedido em prioridade 0 e devolve a lista para o worker apagar do
   disco.

Status: `aguardando_aprovacao → aguardando_vez → na_fila → baixando → baixado → entregando → entregue` (mais `sem_espaco`,
`pausado`, `erro`, `cancelado`).

## 5a. Cancelar e apagar (antes de ir para o PC)

- Em Solicitações, o dono vê os próprios pedidos e o admin vê todos. Na fila (`aguardando_*`, `sem_espaco`) o botão é
  **Cancelar**; já no qBit (`na_fila`, `baixando`, `pausado`, `baixado`) é **Apagar**: o pedido vira `cancelado` e o que
  já baixou sai do servidor. Copiando para o PC (`entregando`) não dá.
- Torrent sem outro pedido: o app apaga o torrent com os arquivos pelo qBit. Torrent dividido: o app desliga os
  arquivos do pedido e põe na tabela `apagar_pendente`; o worker do host apaga do disco (pasta final ou de
  incompletos) em `GET /api/worker/apagar` e confirma em `POST /api/worker/apagar/{id}`. Arquivo que voltou a ser
  pedido antes do worker passar não é apagado.
- Se o worker já tinha pego o pedido para entregar, o relato devolve `{"cancelado": true}` e ele não copia.

## 5b. Dono travado (entrega falhou)

- Quando o worker não consegue copiar um pedido para o PC (`falhou=true` no relato), o pedido volta para `baixado`
  com `pedidos.falha_entrega` preenchido e a **fila desse dono para**: os pedidos dele que estavam no download voltam
  para `aguardando_vez` (arquivos desligados no qBit; o que já baixou fica no disco e continua de onde parou) e
  nenhum outro pedido dele começa. A vaga vai para os outros donos.
- A fila do dono volta a andar sozinha quando o pedido que falhou é entregue ou cancelado.
- Motivo: sem isso, com 5 pedidos na fila e o PC desligado, os 5 baixavam e o PC, ao voltar, recebia tudo de uma vez
  (HD do servidor saturado). Esperar o horário (faixa bloqueada) não trava a fila.
- `GET /api/worker/entregas` devolve no máximo **um pedido por dono** (o mais antigo) a cada rodada, e o worker pula
  os outros pedidos de um PC que acabou de falhar na mesma rodada (nada de um WoL de 6 min por pedido).

## 6. Entrega (worker no host)

- `GET /api/worker/entregas` (header `X-Minerva-Token`) lista os pedidos `baixado` e os `entregando` parados há
  mais de 2 h.
- Usa o worker do projeto **pedidos-torrent** como biblioteca: PCs (IP, MAC, usuário SSH, pastas), faixas
  bloqueadas (por exemplo, horário de ponta da tarifa e janela de backup), WoL, SSH e aviso no Discord. Também
  usa o mesmo lock no cron.
- Acha o arquivo na pasta final ou na de incompletos do qBit (quando só parte do torrent é pedida, o qBit não
  move o arquivo). Copia com `tar --format=pax` → `ssh` → `tar.exe -x` no Windows e confere o tamanho de cada
  arquivo. Tenta até 3 vezes. A leitura do `tar` passa pelo `leitor_tar` do worker base: no host do homelab ele
  pausa os torrents durante a cópia e limita a leitura se o disco saturar (modo cópia); fora dele, só `nice`.
- Pastas no PC: `Jogos\<plataforma>`, `…\DLC\<jogo>`, `…\Updates\<jogo>` (nomes sem acento nem caracteres
  proibidos no Windows). A pasta é criada com `[IO.Directory]::CreateDirectory`, porque o `New-Item` do
  PowerShell 5.1 não aceita `-LiteralPath`.
- Se não consegue copiar, volta o pedido para `baixado` com a mensagem e avisa **uma vez**. Desliga o PC só se
  foi ele que ligou.
- **Conferência**: depois do tamanho, compara o SHA-256 de cada arquivo no servidor (`sha256sum` pelo `leitor_tar`)
  com o do PC (`Get-FileHash`). O torrent já garante o arquivo do servidor; isto pega a cópia corrompida. Se não
  bater, apaga o arquivo no PC e falha (a próxima rodada copia de novo). O app marca `conferido='sha256'`.
- **Conversão**: arquivos com `pedido_arquivos.converter` (`chd`/`god`/`xex`; `xex` = pasta extraída, lida pelo
  próprio worker em Python — `extrair_xiso`, sistema de arquivos XDVDFS, XGD2/XGD3) são extraídos e convertidos um por vez em
  `.minerva-conv-<pedido>` ao lado deles, no disco de mídia, antes do WoL; a árvore resultante vai por
  `copiar_arvore` (tamanho + SHA-256). Discos do mesmo jogo ganham `.m3u`. Se a conversão falhar, vai o `.zip`.
- **Agenda**: a cada rodada o worker manda `POST /api/worker/agenda` com as faixas bloqueadas dos próximos 4 dias
  (já com feriados) e a velocidade da cópia; o app usa isso na previsão de chegada.

## 6a. Monte seu cartão (R36S)

`cartao.escolher` pega até 400 candidatos por console (jogadores no RetroAchievements, depois votos do LaunchBox,
depois nota do IGDB) e reveza os
consoles até encher 95% do espaço escolhido, pulando o que não cabe. `pedidos.criar_cartao` faz um pedido só
(`jogo_id=0`, `formato='cartao'`) com a versão principal de cada jogo em `Cartao R36S <data>/roms/<pasta do
ArkOS>`; CDs com `converter='chd'`. Conta como 1 pedido do dia; o teto é `cartao_max_gb` (padrão 64), não o
limite por pedido. Arcade, DOS/ScummVM e PSP ficam de fora.

## Banco (SQLite)

| Tabela | Conteúdo |
|---|---|
| `colecoes`, `arquivos`, `busca` (FTS5) | índice: coleção, infohash, trackers, arquivos com `idx` (= `so=`), catálogo por arquivo |
| `plataformas`, `jogos`, `metadados`, `capas_candidatas`, `capas_extras` | catálogo agrupado, capas (candidatas por fonte e a escolhida), fichas do IGDB, extras da caixa 3D |
| `usuarios`, `sessoes` | contas e sessões (30 dias) |
| `pedidos`, `pedido_arquivos` | pedidos e arquivos de cada pedido (`subpasta` para DLC/updates) |
| `ajustes` | configuração da tela de Ajustes, chaves do IGDB, token do link de configuração (só o hash) |

As tabelas e colunas novas são criadas sozinhas ao abrir o banco (`CREATE … IF NOT EXISTS` e `ALTER TABLE ADD
COLUMN`).

## API (resumo)

| Rota | Quem |
|---|---|
| `GET /api/saude` | qualquer um na rede (healthcheck) |
| `GET /api/busca`, `/api/jogos`, `/api/jogos/{id}`, `/api/plataformas`, `/api/colecoes`, `/api/arquivos/…`, `/api/indexador`, `/capas/{id}`, `/capas/{id}/{lombada,disco,cartucho}` | usuário logado |
| `POST /api/login`, `/api/logout`, `GET /api/eu` | sessão |
| `POST /api/pedidos`, `GET /api/pedidos`, `POST /api/pedidos/{id}/cancelar` | usuário logado |
| `POST /api/pedidos/{id}/aprovar`, `/api/indexador/atualizar`, `/api/capas/*` (casar, launchbox, igdb/validar), `GET /api/qbit/teste` | admin |
| `GET/POST /api/worker/entregas…`, `/api/worker/apagar…`, `POST /api/worker/agenda` | token do worker |
| `/c/{código}`, `/configurar` | link de uso único |
