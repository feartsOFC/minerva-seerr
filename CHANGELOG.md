# Changelog

Formato: [SemVer](https://semver.org/lang/pt-BR/). Mais nova em cima.

## [0.13.2] — 25/12/2026

### Corrigido
- A busca do catálogo também olha o título do jogo. Antes, palavras de 3 letras ou mais só eram procuradas no nome do
  arquivo, e os jogos de arcade, que têm arquivo com nome abreviado (`ssf2.zip`), não apareciam pelo título.

## [0.13.1] — 19/12/2026

### Corrigido
- A tela de login mostra o ícone da Minerva na aba do navegador. Antes ela não declarava ícone, e o navegador pedia
  `/favicon.ico`, que dava 404. Ela também passa a pedir o kit de interações com `?v=1.1.2`, a versão da cópia.

## [0.13.0] — 18/12/2026

### Novo
- Interações do kit do homelab (**kit de interações v1.1.2**, cópia em `app/web/static/interacoes.{js,css}`, para
  o projeto rodar fora do homelab). Só onde o elemento já existia:
  - **Segurar para confirmar** (1,5 s) em Cancelar/Apagar pedido e em "Apagar chave" do RetroAchievements, no lugar
    da janela de confirmação. Um clique rápido não faz nada e mostra "segure para confirmar".
  - **Chaves liga/desliga** com amassada nos ajustes (aprovação do admin, fontes de capa), nas DLCs/atualizações da
    página do jogo e em "Demos e betas". O formulário continua mandando os mesmos campos.
  - **Marca deslizante** nas abas e nos filtros de plataforma; na troca de página a marca vai da aba antiga até a nova.
  - **Esqueleto** no formato do conteúdo enquanto carrega: a lista do "Monte seu cartão" e o "carregando mais" do
    catálogo (uma fileira de cards).
  - **Progresso no botão** em Solicitar, Pedir o cartão, Testar conexão, Salvar e validar (IGDB/RetroAchievements) e
    Atualizar agora/Forçar do indexador (este com a porcentagem real). Termina em ✓ ou ✗ pelo resultado.
  - **Ímã** nos botões principais (Solicitar, Pedir o cartão, Entrar), só com mouse.
  - **Inclinação pela velocidade** dos cards do catálogo ao rolar (página e faixa "Em alta").
- **Coração** na página do jogo, por usuário: vermelho = **favorito**, verde = **já tenho** (os dois podem ficar
  ligados). Enche com degradê ao marcar. Os cards mostram ♥ vermelho/verde nos jogos marcados, e o Explorar ganhou
  os filtros **♥ Favoritos** e **♥ Já tenho** (o marcado por último aparece primeiro). Tabela nova `marcas`, criada
  sozinha na primeira partida.
- "Reduzir movimento" do aparelho desliga as animações; segurar para confirmar continua exigindo segurar.

### Mudou
- A atualização de 5 s das solicitações não troca um pedido enquanto alguém segura Cancelar/Apagar, e ignora o que o
  kit põe nos botões (antes de comparar), para não recriar pedidos que não mudaram.

### Corrigido
- "Demos e betas" com "Todas" selecionado dava erro 422 (o link mandava `plataforma=` vazio).

## [0.12.2] — 14/12/2026

### Mudou
- `/api/saude` mais leve: soma os totais de cada coleção em vez de percorrer os ~140 mil arquivos a cada chamada.
  Com healthcheck, Uptime Kuma e painel chamando ~4×/min, eram ~110 MB/min de leitura no banco e o healthcheck
  chegava a passar do tempo (container "unhealthy") quando o disco estava ocupado.
- O app mantém uma conexão com o banco aberta enquanto roda: antes, cada requisição criava e apagava os arquivos
  `minerva.db-wal`/`-shm` do SQLite.
- `POST /api/worker/agenda` só grava no banco quando as faixas ou a velocidade mudam (o worker manda a cada 5 min).

### Corrigido
- Worker: com o app fora do ar (CT reiniciando), cada rodada deixava três erros e um traceback no log. Agora fica uma
  linha só ("app fora do ar …; rodada pulada") e tenta de novo na rodada seguinte.

### Testes
- Saúde igual à soma da tabela `arquivos`; agenda não regrava quando nada mudou; worker distingue app fora do ar de
  erro HTTP (`tests/test_worker_app.py`).

## [0.12.1] — 04/12/2026

### Corrigido
- Arte do R36S: jogo cuja capa não veio do libretro (ex.: Final Fantasy VII, capa do LaunchBox) saía só com a capa,
  sem a tela do jogo. Agora a tela também é procurada pelo nome do arquivo da ROM (Redump/No-Intro usam os nomes do
  libretro) e, no arcade, pelo título do jogo.
- Tela que no libretro é um atalho para outro arquivo (ex.: "Final Fantasy VII (USA) (Disc 1)" → "Final Fantasy VII
  (USA)") não era baixada: o nome do destino ia com espaços sem codificar. As artes já guardadas são refeitas.

### Testes
- Entrega da arte de ponta a ponta contra um "PC falso" (`tests/pc_falso.py`, pasta local que entende os comandos
  PowerShell do worker): cartão com vários discos (.m3u + discos escondidos), nomes com apóstrofo e `&`, mescla com o
  gamelist.xml que já existia, segunda entrega sem duplicar, jogo sem arte, PC que falha.
- Tamanhos de tela de cada console (NES, GBA, GB, PS1, arcade vertical, HD) cabendo na caixa sem cobrir a capa.
- Contrato app × worker (campos `arte_jogo`/`arte_nome` e a rota `/api/worker/arte/{id}`).

## [0.12.0] — 04/12/2026

### Novo
- Arte do R36S nas entregas: todo jogo de console do R36S (pedido avulso ou cartão) chega com
  `downloaded_images/<nome da ROM>.png` e entra no `gamelist.xml` da pasta, pronto para o EmulationStation do ArkOS.
  A imagem segue o padrão "mix" 640×480 (a tela do R36S): tela do jogo no alto à direita, capa embaixo à esquerda com
  sombra, fundo transparente, PNG com paleta (~40–80 KB). Telas do libretro-thumbnails; capa = a que o Minerva já
  mostra. Sem tela, vai só a capa, centralizada.
- `gamelist.xml` mesclado: jogo que já estava é atualizado sem perder vezes jogado/favorito; entrada de arquivo que
  não existe mais na pasta sai. Jogo de vários discos aparece pelo `.m3u`, com os `.chd` escondidos.
- Se a arte falhar, a ROM é entregue do mesmo jeito e o aviso no Discord diz que a arte ficou para depois.

## [0.11.0] — 02/12/2026

### Novo
- Limite de tentativas de login: 5 senhas erradas seguidas do mesmo usuário (ou 20 de um mesmo endereço) em 15 min
  bloqueiam novas tentativas até a janela passar (tela de login e `/api/login`, que responde 429 com `Retry-After`).
  Cada tentativa custa um PBKDF2 de 240 mil iterações; sem limite dava para forçar senha e ocupar a CPU.

### Mudou
- A primeira página depois de reiniciar o app abre na hora: plataformas e ranking "Em alta" são calculados uma vez
  quando o app sobe (antes a primeira visita levava ~2 s).
- Worker de entrega: se alguém começou a usar o PC durante a cópia (sessão ativa com teclado/mouse nos últimos
  15 min), o PC que o worker ligou **não** é desligado no fim.

### Corrigido
- Envio ao qBit que falha no meio (pedido com vários torrents, como o cartão R36S): os arquivos que já tinham sido
  ligados eram deixados baixando sem dono; agora são desligados.
- Dois pedidos feitos ao mesmo tempo (dois cliques, duas abas) podiam passar juntos do limite de pedidos do dia e da
  checagem de duplicado; a checagem e a gravação agora são uma operação só.
- Worker de entrega: só apaga/copia arquivos que estão de fato dentro da pasta do qBit (um nome com `../` vindo do
  torrent ou do app não sai mais dela).
- Worker de entrega: erro ao desligar o PC no fim da rodada não impede mais de gravar o estado (os avisos de
  "primeira vez" não se repetem a cada 5 min).

## [0.10.1] — 02/12/2026

### Mudou
- Páginas e capas mais rápidas: o banco não refaz mais a checagem de esquema/migrações a cada requisição (antes
  rodava em toda página, em cada atualização de 5 s das listas e em cada capa da grade); agora roda uma vez quando
  o app sobe. Menos chance de "database is locked".
- A lista de plataformas (com a contagem de jogos), que aparece em toda página, fica em memória por 5 min e é
  refeita na hora quando o índice muda.
- Busca com termo curto ("ff 7", "halo 3") filtra os títulos primeiro em C e só depois confere a palavra inteira.

## [0.10.0] — 01/12/2026

### Novo
- Mais capas: jogo sem nenhuma capa passa a usar a melhor arte com cara de capa do LaunchBox — caixa reconstruída
  ou feita por fãs, caixa 3D, panfleto, cartucho ou disco (~1.580 jogos, sobretudo DOS, Arcade e NES). Só entra
  quando não há capa de nenhuma fonte, nem incerta; a página do jogo mostra "LAUNCHBOX · ARTE ALTERNATIVA".
  Telas de título/prints não são usadas.

## [0.9.2] — 01/12/2026

### Corrigido
- RetroAchievements: PSP, Atari 5200 e Atari 7800 eram pulados (ids de console trocados/nome diferente no RA); agora
  entram no ranking e no cartão.

## [0.9.1] — 01/12/2026

### Corrigido
- Pedido novo podia ir para **erro** ("qBittorrent recusou o torrent: Fails.") quando o qBit estava lento: a página e
  a sincronização mandavam o mesmo pedido ao mesmo tempo e o segundo envio tentava pôr de novo o torrent que o
  primeiro tinha acabado de adicionar. Agora é um envio por vez, e um "Fails." com o torrent já no qBit segue normal.
- Entrega de jogo convertido (GOD, .chd, pasta extraída) falhava no PC com "Linha de comando muito longa": a lista
  com dezenas de arquivos ia num comando só do PowerShell. Agora vai em lotes (testado com o 1º GOD real, Red Dead
  Redemption, convertido em 16 min).
- Capa genérica do IGDB (um "!" cinza no fundo preto, ex.: 15 Move Hole Puzzle) não é mais usada: o jogo aparece
  como caixa sem capa, com o título na lombada.

## [0.9.0] — 01/12/2026

### Novo
- Xbox 360: novo formato de entrega **pasta extraída (default.xex)**, com os arquivos do jogo soltos, para mods e
  traduções. O servidor extrai a ISO sozinho (sem programa externo); o aviso no Discord explica onde pôr a pasta no
  Aurora e alerta quando algum arquivo passa de 4 GB (não cabe em pendrive/HD FAT32).

### Corrigido
- A busca de jogadores do RetroAchievements desistia numa queda de internet/DNS e não voltava sozinha. Agora espera
  a rede voltar (até ~15 min por jogo), só desiste depois de 10 jogos seguidos sem resposta e o app retoma a busca
  sozinho: 2 min depois de subir, 1 h depois de um erro e 1 vez por dia para atualizar.

## [0.8.1] — 01/12/2026

### Corrigido
- Durante a busca de jogadores do RetroAchievements, entrar no site e fazer pedidos podia travar por até 30 s (a busca
  segurava o banco entre os lotes). Agora cada jogo é gravado na hora.

## [0.8.0] — 01/12/2026

### Novo
- **RetroAchievements**: campo para a Web API Key em Ajustes (validada na hora; nunca volta para a tela). O Minerva
  casa os jogos retrô com o RA e busca quantas pessoas jogam cada um (em segundo plano, 1 consulta por segundo; a
  primeira vez leva horas, depois só o que tem mais de 30 dias).
- A aba R36S e os consoles retrô mostram **Em alta lá fora · mais jogados no RetroAchievements**; o **cartão do R36S**
  escolhe primeiro os mais jogados no RA.
- A página do jogo mostra quantas conquistas ele tem no RA, com link para o site.

## [0.7.0] — 01/12/2026

### Novo
- **Monte seu cartão (R36S)**: escolha o espaço do cartão e os consoles; o Minerva enche com os jogos mais populares
  de cada um, revezando consoles, nas pastas do ArkOS (`roms/<console>`), CDs em `.chd` e aviso das BIOS. Conta como
  1 pedido do dia, com teto próprio em Ajustes (padrão 64 GB).
- **Entregar como**: CDs podem chegar em `.chd` (vários discos com `.m3u`) e jogos de Xbox 360 em **GOD** para o
  Aurora. O servidor converte antes de copiar; se falhar, vai o `.zip`.
- **Conferência por SHA-256** de toda cópia para o PC ("CONFERIDO ✓"); arquivo que chega diferente é apagado e
  copiado de novo.
- **Previsão de chegada** em Solicitações e na página do jogo ("CHEGA NO PC hoje ~23:10").
- **Em alta lá fora**: ranking pelos votos da comunidade do LaunchBox, por aba e por console.
- **↻ Surpreenda-me**: abre um jogo ao acaso do que está na tela.
- **Selo "já é seu"** nos cards: NO SEU PC / PEDIDO.
- **Busca tolerante**: números ↔ romanos, siglas ("gta", "ff7", "mgs") e acentos.

### Mudou
- A API do catálogo e as capas exigem login (antes: qualquer um na rede); `/api/saude` continua aberta.

## [0.6.2] — 01/12/2026

### Corrigido
- Pedido com **erro** agora pode ser apagado (antes só tinha "Repetir"): o que o qBittorrent já tinha baixado sai do servidor, como nos outros pedidos apagados.
- No celular, tamanhos e tempos ("6,3 GB", "HÁ 18 H") não quebram mais deixando a unidade sozinha na linha de baixo.

## [0.6.1] — 30/11/2026

### Corrigido
- Caixas de jogos sem capa: a lombada mostrava pedaços do título deitado (era recortada da frente "SEM CAPA"). Agora tem o título em pé, de cima para baixo, como numa caixa de verdade. Jogos com capa não mudam.

## [0.6.0] — 30/11/2026

### Novo
- Aba **Xbox 360** (pedido de um usuário), para o 360 desbloqueado por software (BadAvatar), em dois grupos:
  - **Sem mod**: jogos de Xbox 360 e os de Xbox clássico da lista oficial de retrocompatibilidade (os de fora da lista
    não aparecem e a página deles diz que não rodam nem com mod).
  - **Com mod · emulador**: NES, SNES, Game Boy/Color/Advance, Mega Drive, Master System, Game Gear, SG-1000, Sega CD,
    PC Engine e Atari 2600; PlayStation, N64 e Arcade marcados `~` (só parte dos jogos).
  - A página do jogo mostra o selo SEM MOD / COM MOD, o emulador e a dica.
- **R36S**: 9 consoles leves novos — Atari Lynx, ColecoVision, Intellivision, Vectrex, SG-1000, Odyssey 2, Pokémon Mini,
  e Virtual Boy e Neo Geo CD (`~`), com pasta do ArkOS, BIOS necessária e capas (libretro e LaunchBox).

### Corrigido
- No celular, as abas quebram em duas linhas em vez de empurrar "Ajustes" para fora da tela.

## [0.5.2] — 30/11/2026

### Corrigido
- Busca ao vivo e "carregando mais" com "Todas" selecionado davam erro 422 e não atualizavam a grade (o formulário mandava `plataforma=` vazio).
- Página do jogo e solicitações: a atualização a cada 5 s trocava a lista inteira, fechando o "MAGNET ENVIADO", recriando as miniaturas, reiniciando o pulso do "●" e fazendo a barra pular. Agora só o pedido que mudou é trocado, a barra anda do valor antigo até o novo e o pulso segue num relógio só.
- A grade escurece durante uma busca demorada (o seletor nunca casava desde a 0.5.0).

### Mudou
- Clicar num card aberto fecha a caixa rapidamente enquanto a página do jogo carrega, e ela voa fechada até a capa grande (antes aparecia um disco "fantasma" no meio do voo).
- Voltando do jogo, a capa só voa para o card se a imagem dele já carregou (senão pousava numa caixa vazia).

## [0.5.1] — 30/11/2026

### Corrigido
- Fitas (N64, DS, GB/GBA, Mega Drive…) não ficam mais cortadas pela caixa: a mídia sai de trás dela e termina inteira ao lado, em qualquer formato de caixa e em qualquer navegador (a mídia não disputa mais profundidade 3D com a caixa).
- Giro do disco sem travadas: aceleração e frenagem feitas pela GPU (duas camadas), sem JavaScript a cada quadro e sem filtros sobre o disco girando.
- iPad com mouse ou trackpad: o hover abre as caixas como no computador.

### Mudou
- A caixa vira um pouco mais (~70°) ao abrir, e o disco ficou um pouco menor, para caber ao lado dela.

## [0.5.0] — 30/11/2026

### Mudou
- Animações da caixa 3D refeitas: a caixa vira só até ~64° (a capa continua à vista) e o disco ou cartucho sai de trás dela, sólido, com uma leve mola; ao fechar, a mídia volta primeiro e a caixa depois. Sombra no chão e reflexo de luz parado sobre o disco.
- O disco acelera ao abrir e freia ao fechar, parando onde estava (antes começava girando no máximo e voltava ao zero num salto).
- Cards sem mídia levantam e endireitam no hover.

### Novo
- Do card para a página do jogo, a caixa "voa" até a capa grande (e volta), nos navegadores com View Transitions.
- Cards entram em cascata curta (página, busca, carregar mais); capas aparecem com fade sobre o contorno da caixa; a grade escurece durante a busca.
- Transições curtas em botões, chips e versões; o "●" de em andamento pulsa em vez de piscar.
- Tudo respeita "reduzir movimento" do sistema.

## [0.4.0] — 29/11/2026
Primeira versão marcada; reúne tudo desde 26/11.

### Novo
- Capas por certeza: libretro → LaunchBox Games DB → IGDB, com casamento exato antes do aproximado e troca automática se o download falhar.
- Caixas 3D nos cards: proporção real da capa, lombada, espessura por console; no hover a caixa vira e o disco sai girando (ou o cartucho sobe).
- Consoles do R36S e aba `/r36s` (arcade pelo DAT do FBNeo com pai e BIOS, DOS/ScummVM pelo eXo).
- Xbox clássico no catálogo com chip XBOX→360 (lista oficial de retrocompatibilidade).
- Apagar pedido baixando/baixado antes de ir para o PC (dono ou admin).
- Entrega que falha trava a fila do dono até o pedido ser entregue ou cancelado.
- Fila de downloads (1 por vez, ajustável) e conferência dos arquivos ligados no qBit a cada 5 min.
- Portal de pedidos sobre o Minerva Archive: catálogo, IGDB, DLCs do Xbox 360, qBittorrent e entrega no PC (26/11).

### Corrigido
- Script copiado dentro do `<title>` da página do jogo.
- Capa genérica antiga presa no cache do navegador.
