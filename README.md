# minerva-seerr

Portal de pedidos de jogos para a casa, no estilo do Overseerr/Jellyseerr, em cima do catálogo público do
**Minerva Archive**.

A pessoa entra, procura o jogo, escolhe a versão (região, idioma, revisão) e, no Xbox 360, as DLCs e
atualizações que quer. O app manda o **qBittorrent** baixar **só esses arquivos** do torrent da coleção, sem
baixar a coleção inteira. Opcionalmente, um worker leva o resultado para o PC de quem pediu e apaga do servidor.

- **Hospedar o seu:** [docs/INSTALAR.md](docs/INSTALAR.md) (Docker Compose, ~15 min)
- **Operar no dia a dia:** [docs/OPERACAO.md](docs/OPERACAO.md)
- **Como funciona por dentro:** [docs/ARQUITETURA.md](docs/ARQUITETURA.md)

![Caixas 3D: passando o mouse, a caixa vira e o disco ou cartucho sai](docs/img/caixa-3d.gif)

## O que tem

- **Explorar**: busca rápida e tolerante (SQLite FTS5; "gta 4", "ff7", "halo iii" e "pokémon" acham o jogo),
  filtro por console, rolagem infinita, botão **↻ Surpreenda-me** (um jogo ao acaso do que está na tela) e a faixa
  **Em alta lá fora**: os mais votados na comunidade do LaunchBox, por aba e por console; na aba R36S e nos consoles
  retrô, os **mais jogados no RetroAchievements** (com a Web API Key do RA em Ajustes). A página do jogo mostra
  quantas conquistas ele tem no RA.
- **Selo "já é seu"**: os cards mostram **NO SEU PC** (já entregue para você) ou **PEDIDO** (em andamento).
- **Caixas 3D**: cada jogo aparece como a caixa de verdade, na proporção do console (DVD, CD, cartucho de
  papelão…), com lombada. Passando o mouse (ou tocando, no celular), a caixa vira e o disco sai girando, ou o
  cartucho sobe. Sem arte do disco, a própria capa vira o disco.
- **Capas de três fontes**, escolhidas por certeza: libretro-thumbnails (nome exato do arquivo), LaunchBox Games
  DB (scan em alta, com lombada, disco e cartucho) e IGDB. Casamento certo vence aproximado, de qualquer fonte.
  Jogo sem nenhuma capa usa a arte alternativa do LaunchBox (caixa de fã/reconstruída/3D, panfleto, cartucho, disco).
- **Página do jogo**: caixa, sinopse, ano, nota e gênero (IGDB), versões agrupadas e, no
  Xbox 360, um interruptor por DLC e por title update. O total é conferido contra o limite enquanto você escolhe.
- **Solicitações**: progresso ao vivo, previsão de chegada ("CHEGA NO PC hoje ~23:10", pela velocidade, pela fila
  e pelos horários em que o servidor não copia), cancelar (na fila), apagar do servidor (baixando, baixado ou com
  erro, antes de ir para o PC; o dono nos próprios pedidos, o admin em todos), aprovar (admin) e repetir.
- **Entregar como**: CDs (PS1, Sega CD, PC Engine CD, Neo Geo CD, Saturn, Dreamcast) podem chegar em `.chd`
  (vários discos ganham `.m3u`) e jogos de Xbox 360 em **GOD** para o Aurora ou em **pasta extraída**
  (`default.xex` e arquivos soltos, para mods); o worker converte no servidor
  (`chdman`, `iso2god-rs`) e, se falhar, entrega o `.zip`. Toda cópia para o PC é conferida por **SHA-256**.
- **Monte seu cartão (R36S)**: escolhe o espaço do cartão e os consoles; o Minerva enche com os jogos mais
  populares de cada um, revezando consoles, já nas pastas do ArkOS (`roms/<console>`), CDs em `.chd` e a lista de
  BIOS que faltam. Conta como um pedido do dia, com teto próprio (Ajustes).
- **Fila de downloads**: um pedido baixa por vez (ajustável; 0 = sem limite); os outros ficam "esperando a vez" e
  começam sozinhos, por ordem de pedido.
- **Ajustes** (admin): limite de GB por pedido, pedidos por dia, quantos baixam ao mesmo tempo, espaço mínimo no qBit, aprovação, pasta no PC,
  teste do qBit, chaves do IGDB, atualização do índice, usuários e troca de senha.
- **Usuários** com papel (admin/usuário) e um PC de entrega por pessoa.
- **Link de configuração de uso único** para criar o primeiro admin e colar chaves sem terminal.
- Funciona no celular; visual "telemetria" (grafite, fonte mono, títulos condensados, acento amarelo).

| Explorar | Página do jogo com DLCs | No iPhone |
|---|---|---|
| ![Explorar](docs/img/explorar.jpg) | ![Jogo](docs/img/jogo-dlc.jpg) | ![iPhone](docs/img/iphone.jpg) |

## Em uma linha cada

| Peça | Tecnologia |
|---|---|
| Backend | Python 3.13, FastAPI, SQLite (WAL, FTS5 trigram) |
| Frontend | Jinja + HTMX + Alpine.js, servidos pelo próprio app (sem build, sem CDN de JS) |
| Downloads | qBittorrent Web API v2 (torrent da coleção parado → prioridade 0 em tudo → liga só o pedido) |
| Metadados | libretro-thumbnails (GitHub), LaunchBox Games DB (capas, lombada, disco, cartucho), IGDB (Twitch, opcional) |
| Entrega | worker em Python no host: Wake-on-LAN, SSH + `tar`, aviso no Discord (opcional) |
| Conversão | `chdman` (MAME) e `iso2god-rs` no host, chamados pelo worker |
| Testes | 144 testes `unittest`, incluindo bencode/infohash com padding e o `so=` de um torrent real |

## Coleções

Padrão: Redump Xbox 360, Xbox (clássico) e PS2, No-Intro SNES e N64 (BigEndian), mais as DLCs e os title updates do Xbox 360, e os
consoles do **R36S** (lista `R36S` em `app/config.py`): Atari 2600/5200/7800, NES, Master System, Mega Drive, Sega CD,
32X, Game Boy/Color/Advance, Game Gear, Neo Geo Pocket/Color, WonderSwan/Color, PC Engine/CD, PlayStation, MSX/MSX2,
Nintendo DS, PSP, Dreamcast, Saturn, Atari Lynx, ColecoVision, Intellivision, Vectrex, SG-1000, Odyssey 2,
Virtual Boy, Pokémon Mini, Neo Geo CD, **Arcade** (FinalBurn Neo, separado em Neo Geo, CPS1, CPS2, CPS3 e o resto) e
**DOS/ScummVM** (eXoDOS e eXoScummVM). PICO-8 não existe no Minerva.
`MINERVA_COLECOES` no `.env` troca a lista (separada por `;`; `*` = as ~1.050 coleções do índice).

## Xbox clássico no Xbox 360

O chip **XBOX→360** em Explorar lista só os jogos de Xbox que rodam no Xbox 360: a lista oficial de
retrocompatibilidade da Microsoft (466 jogos, fechada em 2007), guardada em `app/catalog/dados/xbox360_retro.json`
(copiada da Wikipédia, CC BY-SA). O card ganha o selo `360`, e a página do jogo mostra a região e os problemas
conhecidos. Regerar a lista: `python -m app.catalog.xbox360 atualizar`.

![Filtro XBOX→360](docs/img/xbox-360.jpg)

## Aba R36S

Mostra só o que roda no R36S original (RK3326, 1 GB, ArkOS). As plataformas marcadas com `~` (N64, DS, PSP,
Dreamcast, Saturn, Virtual Boy, Neo Geo CD) rodam só parte dos jogos. Cada plataforma mostra a pasta do cartão do ArkOS e o que fazer com o
arquivo (os de CD vêm em `.zip` e precisam ser descompactados ou convertidos para `.chd`). A lista fica em
`app/catalog/r36s.py`.

Toda entrega de jogo do R36S leva a arte pronta para o ArkOS: `downloaded_images/<rom>.png` (640×480, tela do jogo +
capa) e a entrada no `gamelist.xml` da pasta (mesclado com o que já existe). Basta copiar a pasta para o cartão.

![Aba R36S](docs/img/r36s.jpg)

## Aba Xbox 360

O que roda num Xbox 360 desbloqueado por software (BadAvatar), em dois grupos:

- **Sem mod**: jogos do próprio 360 e os de Xbox clássico da lista oficial de retrocompatibilidade. O console roda
  com o software dele mesmo; o desbloqueio só serve para abrir a cópia do HD pelo Aurora (num 360 de fábrica, só com
  o disco). Xbox clássico fora da lista não roda no 360, nem com mod, e fica fora da aba.
- **Com mod · emulador**: consoles leves pelos emuladores homebrew (RetroArch 360, PCSXR 360, Mupen64-360,
  FB Alpha 360) — NES, SNES, Game Boy/Color/Advance, Mega Drive, Master System, Game Gear, SG-1000, Sega CD,
  PC Engine e Atari 2600; PlayStation, N64 e Arcade com `~` (só parte dos jogos; o FB Alpha do 360 usa romsets antigos).

A página do jogo mostra o grupo, o emulador e a dica. A lista fica em `app/catalog/console360.py`.

![Aba Xbox 360](docs/img/xbox360-aba.jpg)

## Rodando rápido

```bash
cp .env.example .env && chmod 600 .env      # ajuste MINERVA_URL e QBIT_URL
docker compose up -d --build
docker compose exec app python -m app.indexer atualizar
docker compose exec app python -m app.configurar   # abra o link e crie o admin
```

Detalhes, qBittorrent, HTTPS, IGDB e entrega no PC: [docs/INSTALAR.md](docs/INSTALAR.md).

## Segurança

- Feito para a **rede de casa**. Não exponha na internet; para acesso de fora, use VPN (Tailscale/WireGuard).
- Senhas com PBKDF2-SHA256 (240 mil iterações), sessão em cookie `HttpOnly` + `SameSite=Lax` (+ `Secure` por HTTPS).
- Ações de admin (ajustes, indexador, capas, aprovação) exigem sessão de admin; o worker usa um token próprio.
- Segredos só no `.env` (600) e no banco do app; nada disso vai para o git.

## Aviso

O app só organiza um índice público e pede ao seu qBittorrent os arquivos escolhidos. Você é responsável pelo que
baixa; respeite as leis do seu país.

## Neste homelab

- Roda no **CT210** `minerva` (10.0.77.41, Debian 13, Docker) em `/opt/minerva-seerr`; nome
  **https://minerva.home** pelo Caddy do CT204; DNS pelo curinga `*.home` do Pi-hole (CT203).
- Conversão no host: `chdman` (pacote `mame-tools`) e `/usr/local/bin/iso2god` (iso2god-rs v1.8.1).
- qBittorrent do **CT206** (categoria `minerva`); entrega pelo worker `/usr/local/bin/homelab-minerva-entrega.py`
  (cron `/etc/cron.d/homelab-minerva-entrega`, mesmo lock do torrentbot `/run/homelab-torrent-destino.lock`).
- Avisos no #pedidos-torrent pelo bot do torrentbot (CT201). Monitor no Uptime Kuma `CT210 - Minerva Web` e item
  "Minerva" no painel `homepage.home`.
- Documentação do homelab: `/opt/homelab-memory/services/ct210-minerva-seerr.md` e `/root/mudancas-homelab.md`.

---
Projetado e operado por feartsOFC. O Claude Code ajudou na investigação e na manutenção.

Histórico de versões: [CHANGELOG.md](CHANGELOG.md).
