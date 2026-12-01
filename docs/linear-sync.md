# Sincronização das tarefas com o Linear

<!-- Gerado por ~/.t3-factory/skills/beads-linear-setup/setup.py. Para mudar, mude o modelo em
     skills/beads-linear/templates/ do t3-factory e rode o setup de novo. -->

Beads e Linear (time `VIT`, projeto `leia-lab`) sincronizam nos dois sentidos: o que muda no Linear
(fechar, reabrir, prioridade, título, rótulos) chega ao Beads, e o Linear mostra as tarefas abertas. Em
conflito, vence a edição mais recente. A configuração (`linear.team_id`, `linear.state_map.*`,
`linear.outbound_state_map.*`) fica no banco do Beads e viaja com `bd dolt push` / `bd dolt pull`.

```bash
op run --env-file=.env.op -- scripts/linear-sync.sh --dry-run   # ver antes
op run --env-file=.env.op -- scripts/linear-sync.sh             # sincronizar
```

Rode no início da sessão (depois de `bd dolt pull`) e no fim (antes de `bd dolt push`). O script
(`scripts/linear_sync.py`) só age quando algo mudou:

1. Pergunta ao Linear quais issues do projeto `leia-lab` mudaram desde a última rodada e puxa só essas
   (o time é dividido com outros repos). Depois tira do fim da descrição de cada bead as seções que o `bd`
   anexa ao enviar (`## Acceptance Criteria`, `## Design`, `## Notes`) e o marcador
   `<!-- bd-idempotency -->`: a puxada os devolve, e sem a limpeza cada ida e volta somava uma cópia. Só
   sai a seção igual ao campo do bead, ignorando o que o Linear reescreve (links, `\*`); uma seção editada
   no Linear fica.
2. Envia só os beads novos ou alterados (hash de título, descrição, critérios, status, prioridade, tipo,
   rótulos e pai): os abertos e os fechados que já estão no Linear, para irem a Done lá.
3. Tira o responsável das issues que acabou de criar (o Linear as atribui ao dono da chave, e isso travaria
   `bd ready --unassigned`) e põe no projeto `leia-lab` as issues do repo que estejam sem projeto.

O estado fica em `.local/linear-sync-state.json`, fora do git e por máquina; sem ele a rodada é completa.
Para forçar uma rodada completa, apague esse arquivo.

## Regras

- **Não rode `bd linear sync` puro:** ele puxaria as issues dos outros repos do time e enviaria as tarefas
  fechadas que nunca foram ao Linear.
- **Não defina `linear.project_id`:** no `bd` ele restringe a sincronização a um projeto e bloqueia a criação
  de issues. Um projeto do Linear por repositório; os épicos viram issues-pai dentro dele.
- Critério de aceite, design e notas se editam no Beads. No Linear, edite título, estado, prioridade,
  rótulos e responsável.
- Estados: `open` → Todo, `in_progress` → In Progress, `closed` → Done. Na volta, Backlog e Todo viram `open`,
  In Progress e In Review viram `in_progress`, Done, Canceled e Duplicate viram `closed`.
- Prioridade: P0 ↔ Urgent, P1 ↔ High, P2 ↔ Medium, P3 ↔ Low, P4 ↔ No priority.
- Tipos (`task`, `feature`) não viram rótulo. Comentários, anexos e dependências não sincronizam.
- Issue criada direto no Linear entra no Beads na próxima sincronização se estiver no projeto `leia-lab`.
- A chave vem do 1Password (`LINEAR_API_KEY` no `.env.op`). Na VPS, antes do `op run`:
  `export OP_SERVICE_ACCOUNT_TOKEN="$(cat ~/.config/op/<repo>.token)"`.
