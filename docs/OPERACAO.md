# Operação da Leia (M6)

Como o que está em produção no homelab é protegido, restaurado e vigiado. O acesso entra pelo host
Proxmox do homelab e chega ao container de produção com `pct exec`. O host, o alias SSH, o IP da LAN e
o ID do container ficam em `docs/OPERACAO.local.md`, fora do git; este documento descreve o desenho e
os procedimentos, com esses valores como `<placeholders>`.

> Valores reais (host, alias SSH e chave, IPs da LAN, ID do container, caminhos de produção, id do
> túnel, organização do Access, portas): `docs/OPERACAO.local.md`. Se ele não existir na máquina, peça
> ao dono.

Não use SSH direto no IP do container de produção: outro aparelho na rede já respondeu por esse IP
(conflito de ARP, ver bead `leia-lab-1g1.10`).

## Instância reserva na VPS (desde 2026-11-24)

Em 2026-11-24 o homelab parou de responder. Não tinha caído: o host Docker do homelab bateu no limite
de 2 GB de memória e passou a reler o próprio código do disco sem parar (load 145, SSD 97% ocupado), o
que deixou todos os containers lentos, a Leia inclusive. Resolvido no mesmo dia: o limite do host subiu
para 3 GB e o Coolify (4 containers) foi parado, com `restart=no`, sem apagar nada.

Antes do diagnóstico, a Leia subiu **do zero** na VPS do dono como reserva, sem os dados de produção:
não havia cópia deles fora do homelab (o bucket de backup só tem os containers de estado crítico e o
roteador; bead `leia-lab-usd`). A produção continua no homelab; nada público aponta para a VPS. Parada
em 2026-11-24 com `docker compose stop` (volume e arquivos mantidos); `sudo docker compose start`
religa.

| Peça | Estado |
|---|---|
| Pasta | diretório de produção fora do repo (caminho no arquivo local): `docker-compose.yml` do projeto, `app-<sha>/` (o `git archive` do build) e os `.env` (`chmod 600`: `pg.env`, `roles.env`, `api.env`, `django.env`) |
| Imagem | `leia-api:<sha>` (`origin/master`), a mesma para API e admin |
| Postgres | container dedicado, `127.0.0.1:<porta-pg>` (porta no arquivo local), volume próprio. **Não** é o de testes da 5433 |
| API | container da API, `127.0.0.1:<porta-api>` (a 8080 da VPS é de outro serviço) |
| Admin | container do admin, `127.0.0.1:<porta-admin>`; superusuário `admin`, senha em `django.env` |
| Dados | `init --real` + `apply-matrix --versao v3`: sem as edições do admin nem o histórico da produção |
| Modelos | offline (chaves em branco no `api.env`); embeddings da base são `offline-hash-v1` e precisam de reindexação quando a chave real entrar |
| Acesso público | nenhum: o túnel aponta para a produção no homelab |
| Backup | **nenhum ainda** (bead `leia-lab-uwc`) |

Os comandos rodam com `sudo docker` (o usuário comum da VPS não está no grupo `docker`):

```bash
cd <dir-producao> && sudo docker compose ps
curl -sf http://127.0.0.1:<porta-api>/healthz
ssh -L <porta-admin>:127.0.0.1:<porta-admin> <alias-da-vps>   # admin no navegador do seu PC
```

O que entrar aqui (análises, edições do admin) não volta sozinho para a produção (bead `leia-lab-uwc`).

## Acesso público: Cloudflare Tunnel (migrado do Pangolin em 2026-11-23)

Em 2026-11-23 a VPS do Pangolin parou de responder em 80/443 (TCP aceita, TLS trava). `admin`,
`leia-api` e `mlflow` saíram do Pangolin e passaram para um Cloudflare Tunnel. Os demais subdomínios
ainda caem no wildcard `*.rauvbr.com` → VPS do Pangolin.

| Peça | Estado (2026-11-23) |
|---|---|
| Túnel | um túnel Cloudflare, gerenciado pelo painel/API (conta "Vitor Account"); nome e id no arquivo local |
| Conector | `cloudflared` em um container da LAN, serviço systemd, token em arquivo `chmod 600` fora do git (host, IP e caminho no arquivo local) |
| Rotas (ingress) | `admin.rauvbr.com`, `leia-api.rauvbr.com` e `mlflow.rauvbr.com` apontam para as portas internas do container de produção; o mapa URL → porta está no arquivo local. O resto → 404 |
| DNS | CNAME proxied de cada nome para o túnel; ganham do wildcard |
| Login | **Cloudflare Access** (código por e-mail) em `admin` e `mlflow`. `leia-api` sem Access: a barreira é o bearer |
| Portas 8000/8080 na LAN | **fechadas**: só os conectores (host Proxmox e container do cloudflared) passam. Firewall `leia-admin-firewall.service` na produção (cadeia `LEIA-ADMIN` em `DOCKER-USER`, reaplicada no boot) |
| Django | `DJANGO_ALLOWED_HOSTS` e `DJANGO_CSRF_TRUSTED_ORIGINS` com `admin.rauvbr.com`; `DJANGO_BEHIND_HTTPS_PROXY=true` |

Quem pode entrar no admin e no mlflow é decidido no Cloudflare Access (Zero Trust → Access →
Applications → política `donos`), antes do login do Django. Para incluir uma pessoa: adicione o e-mail
na política **e** crie o usuário no Django nos grupos `editor` ou `leitor`.

Estado do túnel: `systemctl status cloudflared` e `journalctl -u cloudflared` no container do conector
(entrada pelo host Proxmox, como no resto do documento). Se o conector mudar de máquina, atualize o
`LEIA_FIREWALL_ALLOW` em `/etc/default/leia-admin-firewall` na produção (IPs dos conectores separados
por espaço; valores no arquivo local) e rode `systemctl restart leia-admin-firewall`. Sem essa variável o
script para sem tocar no iptables.

O Newt e o Pangolin continuam instalados para os outros serviços; a chave da API do Pangolin
(1Password, item `Pangolin API Key - leialab` do cofre `DEV`) só vale para eles.

## Admin: https://admin.rauvbr.com

O Django Admin (`src/management/`) por trás do Cloudflare Access e do login do Django (grupos `editor` e
`leitor`). Superfície: edição da **matriz de risco** (histórico em `domain_history`), a página **Nova
análise** (o arquivo vai pelo servidor à API, ver "Rastreio da API") e, para cada análise, o **relatório
e a trilha** gravados na auditoria do Postgres.

## API para a camada FE: https://leia-api.rauvbr.com

| Peça | Estado (2026-11-21) |
|---|---|
| Endereço | **https://leia-api.rauvbr.com** (Cloudflare Tunnel), SSL, **sem Access**: a barreira é o bearer `LEIA_API_TOKEN` (o FE chama do servidor dele) |
| Caminho | Cloudflare → túnel → `cloudflared` no container do conector → porta da API no container de produção |
| Serviço | `api` no compose de produção (container `leia-api`, imagem `leia-api:<sha>`, build do diretório `api/` da produção, separado do `management/` do admin), `entrypoint: python -m src.api`, healthcheck em `/healthz` |
| Segredos | `api.env` na produção (chmod 600): `DATABASE_URL` do login `api_login` (membro de `leia_api`, o papel mínimo da API) e `LEIA_API_TOKEN` (64 hex). Gerados no próprio container, nunca impressos |
| Porta 8080 na LAN | **fechada**: mesma cadeia `LEIA-ADMIN` da 8000 (`deploy/firewall/`) |
| Modelos | OpenRouter e TypeSafe em modo offline até as chaves entrarem (`leia-lab-8tr.9`); quando entrarem, vão no `api.env` |

Passar o token ao FE: leia `LEIA_API_TOKEN` do `api.env` de produção pelo host Proxmox (`pct exec`).
Para trocar o token, edite o `api.env` e rode `docker compose up -d --no-deps api`.

Superfície: contrato OpenAPI em `/docs`; `GET /v1/analyses/{id}` devolve o relatório e a trilha.
A API não tem rota que liste análises.

Atualizar a API para um commit novo (o admin não é tocado):

```bash
git archive --format=tar.gz -o leia-api-<sha>.tar.gz <sha> pyproject.toml uv.lock src deploy .dockerignore
# na produção: mv api api.bak-<data>; mkdir api; tar -xzf leia-api-<sha>.tar.gz -C api
# troque a tag em image: leia-api:<sha> no compose, então:
docker compose build api && docker compose up -d --no-deps api
```

Commit que muda o `src/db/schema.sql` ou o contrato entre admin e API (ex.: o `Idempotency-Key`
obrigatório do VIT-8) não segue o roteiro acima sozinho. Nessa ordem:

1. Rode `python -m src.cli init` com o `DATABASE_URL` do **dono** das tabelas (`leia`), do código do
   commit novo. O `api_login` e o `django_login` não são donos e não alteram tabela; sem isso a API
   nova falha no INSERT (coluna `idempotency_key` ausente). O init é idempotente e pode rodar com a
   API antiga no ar.
2. Atualize a API **e** o admin para o mesmo commit e suba os dois juntos. O admin antigo não manda o
   header, e a API nova responde 422 a toda "Nova análise" dele.

## Segredos (1Password)

Os segredos de desenvolvimento ficam no 1Password, cofre `DEV`, itens com a tag `leia-lab` (ADR-0003).
O `.env.op` na raiz é versionado e só tem referências `op://`. Os valores entram só no processo filho,
sem `.env` em disco:

```bash
op run --env-file=.env.op -- uv run python -m src.cli gold-run --label real-v1 --trace
```

| Variável | Item no cofre `DEV` |
|---|---|
| `OPENROUTER_API_KEY` | `OpenRouter API Key - leialab` (a chave paga, a mesma do `api.env` de produção) |
| `TYPESAFE_API_KEY` | `TypeSafe API Key - leialab` |
| `LANGSMITH_API_KEY` | `LangSmith API Key - leialab` (`LANGSMITH_PROJECT=leia-lab` vai em claro no `.env.op`) |
| `LINEAR_API_KEY` | `Linear` |
| Fora do `.env.op` | `Pangolin API Key - leialab`, `Langfuse - leialab` (o projeto não usa; guardados na migração do Shelve) |

- **Windows:** a CLI `op` usa o app desktop do 1Password (Settings → Developer → Integrate with
  1Password CLI). Rode pelo Git Bash, como antes.
- **VPS:** conta de serviço **só de leitura** no cofre `DEV`, com o token em arquivo `chmod 600` fora
  do git (caminho no arquivo local). Antes do `op run`:
  `export OP_SERVICE_ACCOUNT_TOKEN="$(cat <arquivo-do-token>)"`.
- **Não use `op inject` nem `op read` para gravar valores em arquivo** em sessão de agente.
- O 1Password **não** guarda `DATABASE_URL` nem `LEIA_API_TOKEN`: os dois existem só nos `.env` de
  produção, que continuam como estão e não leem do 1Password.
- `LEIA_HOMELAB_PG_HOST`, `LEIA_HOMELAB_PG_PASSWORD` / `LEIA_HOMELAB_DIRECTUS_PASSWORD` seguem como
  variáveis de usuário do Windows (host no arquivo local).

## Sincronização das tarefas com o Linear

Regras, comandos e o que o script faz: [`linear-sync.md`](linear-sync.md), gerado pelo setup
`beads-linear-setup` do t3-factory (o script e o modelo vivem lá; mude lá e rode o setup de novo).
Neste repo: workspace `rauvbr`, time `VIT`, projeto `leia-lab`. As 62 tarefas fechadas antes do espelho
ficam só no Beads.

## Postgres de produção

| Peça | Onde |
|---|---|
| Banco `leia_lab` (Leia **e** Directus, que dividem o banco) | container de produção, `leia-lab-postgres`, na porta 5432 do container |
| Tabelas | da Leia: `analyses`, `analysis_trail`, a matriz (`risk_matrix`) e o histórico `domain_history`; as demais do domínio estão em `src/db/schema.sql` |
| Como chegar | pelo host Proxmox (`<alias-ssh-proxmox>`): `ssh <alias> "pct exec <ct> -- docker exec leia-lab-postgres psql -U leia -d leia_lab"` |
| Leitura segura | `default_transaction_read_only=on` antes de ler |

### Papéis de banco (VIT-22)

Criados e concedidos pelo `src/db/schema.sql` (idempotente, versionado); logins pessoais recebem um
papel por `GRANT`. Testado em `tests/test_db_roles.py`.

| Papel | Pode | Quem o usa |
|---|---|---|
| `leia` (login) | tudo: é o dono das tabelas, roda `init`, aplica versões de dado | operação |
| `leia_app` | escrita na matriz e no corpus, leitura do histórico; em `analyses` sem `DELETE`, em `analysis_trail` sem `UPDATE`/`DELETE` | `django_login` (admin) |
| `leia_api` | leitura da matriz e do corpus; em `analyses` só `INSERT`/`SELECT` e `UPDATE` **das colunas do término** (`status`, `minuta_type`, `report`, `finished_at` — coluna nova nasce bloqueada), em `analysis_trail` só `INSERT`/`SELECT` | `api_login` (API) |
| `leia_readonly` | `SELECT` nas tabelas do domínio, nada mais | consultas |

Deploy na produção (roda **após o merge**, com o ok do dono — D2): nada de novo no dia a dia, o `init`
do commit novo cria os papéis e os grants. Só o `api_login` muda de papel:

```bash
# 1. init com o DATABASE_URL do dono (leia), como em qualquer mudanca de schema.sql
# 2. troca do papel do login da API (uma linha, reversivel):
ssh <alias-ssh-proxmox> "pct exec <ct> -- docker exec leia-lab-postgres psql -U leia -d leia_lab \
  -c 'GRANT leia_api TO api_login; REVOKE leia_app FROM api_login;'"
# 3. restart da API, para recriar as conexoes com o papel novo:
ssh <alias-ssh-proxmox> "pct exec <ct> -- docker compose -f <dir-producao>/docker-compose.yml restart api"
```

Checagem pós-troca (esperado: `edita_matriz = f`, `cria_analise = t`, e o `curl` sem erro):

```bash
ssh <alias-ssh-proxmox> "pct exec <ct> -- docker exec leia-lab-postgres psql -U leia -d leia_lab \
  -c \"SELECT has_table_privilege('api_login', 'risk_matrix', 'UPDATE') AS edita_matriz, \
has_table_privilege('api_login', 'analyses', 'INSERT') AS cria_analise;\""
curl -sf https://leia-api.rauvbr.com/healthz
```

Banco migrado de PG ≤ 14 (não criado do zero no ≥ 15): conferir também que `PUBLIC` não tem
`CREATE` no schema `public` (`SELECT nspacl FROM pg_namespace WHERE nspname = 'public'`; em PG
17 criado do zero já não tem). Se ainda tiver: `REVOKE CREATE ON SCHEMA public FROM PUBLIC;` —
sem isso qualquer login cria tabela no espaço da Leia.

O `django_login` continua em `leia_app`, o papel que edita a matriz. Para dar a alguém só leitura:
`GRANT leia_readonly TO <login>`.

## Minutas de teste e textos do gold

`leia-minutas-teste-mascaradas/` (git-ignored, `LEIA_MINUTAS_DIR`): as minutas de teste já mascaradas e
os textos do conjunto gold. Nunca commitados ou enviados; existem por máquina — no checkout Windows e
na cópia da VPS (caminhos no arquivo local). O gold roda contra elas (`src/eval/gold.py`,
`gold-run`/`gold-compare` no CLI).

## Backup e restore do Postgres

| O quê | Onde |
|---|---|
| Script de backup | `deploy/backup/leia-pg-backup.sh` → instalado em `/usr/local/sbin/` no host Proxmox |
| Agendamento | `leia-pg-backup.timer` (systemd no host Proxmox): todo dia às 03:15, `Persistent=true` |
| Destino | um diretório de backup no host Proxmox, fora do container e com `chmod 700` (caminho no arquivo local), **14 cópias** |
| Conteúdo | `pg_dump -Fc` do banco `leia_lab` inteiro (Leia **e** Directus, que dividem o banco) + `.counts` (linhas por tabela) + `.sha256` |
| Prova de restore | `deploy/backup/leia-pg-restore-test.sh` (instalado ao lado) |

A prova de restore restaura o dump mais recente num banco **descartável** no mesmo Postgres, compara a
contagem de cada tabela com o manifesto, confere que o gatilho append-only voltou (o `TRUNCATE` no
histórico tem de falhar) e apaga o banco descartável. O `leia_lab` não é tocado.

```bash
ssh <alias-ssh-proxmox> /usr/local/sbin/leia-pg-restore-test.sh          # dump mais recente
ssh <alias-ssh-proxmox> journalctl -u leia-pg-backup.service -n 20       # últimos backups
```

**Último restore testado: 2026-11-15 23:02 (-03)**, dump `leia_lab-20261115-230220.dump`: 52 tabelas
idênticas ao manifesto, gatilho append-only ativo. Também conferido que um manifesto adulterado
(`risk_matrix` 999 contra 6) faz o teste falhar.

Cópia fora do homelab: decidido (2026-11-16) que vem do backup do Proxmox guardado na VPS do usuário,
configurado por ele. O dump diário daqui fica no host Proxmox; o backup do host leva o diretório de
backup junto se o job incluir o host, ou o container inteiro via vzdump.

## Rastreio (LangSmith): quem vê o quê

- **O que vai para a LangSmith:** só conteúdo mascarado (o grafo nunca vê texto cru) e o apelido
  `documento-…` do arquivo. Chaves e `DATABASE_URL` nunca entram: os spans dos clientes registram só
  os argumentos permitidos (`src/tracing.py`). Isso é provado em `tests/test_tracing.py`.
- **Quando:** só com `--trace` no CLI. **Não defina `LANGSMITH_TRACING=true` no ambiente**: o SDK
  passaria a rastrear toda execução.
- **Quem vê:** os membros do workspace da LangSmith (hoje, só o dono da conta). Ao convidar alguém, a
  pessoa vê **todos** os traços do projeto `leia-lab`.
- **Links públicos:** não compartilhe traços por link público (`share_run`). Um traço tem o texto
  mascarado da minuta inteira, e o mascaramento é heurístico (nome de quem não aparece depois de um
  rótulo como "LOCADOR:" pode escapar).
- **Retenção:** no plano gratuito os traços expiram sozinhos (14 dias segundo a ADR-0002; confira no
  painel da conta). A auditoria **não** depende deles: ela está em `analysis_trail` no Postgres.
- **Apagar:** apagar o projeto `leia-lab` na LangSmith remove todos os traços de uma vez.

## Rastreio da API: MLflow self-hosted

A API grava um trace MLflow por análise quando o `api.env` define `MLFLOW_TRACKING_URI`
(`http://leia-mlflow:5000`). Sem a variável, nada sai da API. O trace é marcado com
`leia.analysis_id` e o detalhe da análise no admin linka o trace no MLflow.

- **O que vai:** só conteúdo mascarado, a mesma política do `--trace` do CLI. A LangSmith fica
  fora da API.
- **Quem vê:** quem alcança o MLflow interno (`LEIA_MLFLOW_PUBLIC_URL`, hoje
  https://mlflow.rauvbr.com).
- **Admin:** a página **Nova análise** envia o arquivo pelo servidor à API
  (`LEIA_API_URL`/`LEIA_API_TOKEN` no `django.env`). O link do trace precisa de `LEIA_MLFLOW_URL`
  no `django.env`; sem ela o detalhe mostra "sem trace".
- **Apagar:** os traces ficam no MLflow do homelab; apagar o experimento `leia-lab` remove todos.
  A auditoria segue no Postgres (`analysis_trail`).

## Limite do plano

```bash
uv run python -m src.cli trace-usage            # [ok] 3/5000 tracos em leia-lab desde 2026-11-01
uv run python -m src.cli trace-usage --limit 5000 --warn 0.8   # sai com código 2 a partir de 80%
```

Conta os traços raiz (1 por análise) do projeto no mês. O limite vale para a **organização**: se
houver outros projetos, o número é um piso. A conferência final no painel de billing foi fechada em
2026-11-16 (`leia-lab-etv`): 10 traços faturáveis no mês em `Workspace 1` (3 em 13/11 e 7 em 16/11),
confirmando 1 unidade por análise sem cobrança de sub-runs. `list_runs` do SDK sai depois de
31/01/2027: migrar para `client.runs.query()`.

## Pendente

- Ligar `DJANGO_BEHIND_HTTPS_PROXY=true` no `django.env` de produção no próximo deploy do admin (exige
  o código deste PR).
- O IP do container de produção já teve conflito de ARP com outro aparelho (bead `leia-lab-1g1.10`). O
  ARP fixo está no host Proxmox, mas não no container do conector, que também roda Newt: identifique o
  aparelho ou fixe o ARP lá também.
