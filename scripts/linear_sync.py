"""Sincroniza o Beads com o Linear so quando algo mudou. Copia de ~/.t3-factory/skills/beads-linear.

Uso, da raiz do repo:  op run --env-file=.env.op -- scripts/linear-sync.sh [--dry-run]

1. Puxa do Linear so as issues do projeto deste repo que mudaram desde a ultima rodada: varios repos
   dividem um time, e o `bd linear sync --pull` traria o time inteiro. Issue criada no Linear precisa
   estar no projeto para chegar aqui. Depois tira da descricao de cada bead as secoes que o bd anexa ao enviar
   (## Acceptance Criteria, ## Design, ## Notes), que a puxada traz de volta.
2. Envia so os beads novos ou que mudaram (hash de titulo, descricao, status, prioridade,
   rotulos e pai): os abertos, e os fechados que ja estao no Linear (para irem a Done la).
   Um bead fechado que nunca foi ao Linear nunca vai.
3. Poe no projeto do Linear toda issue deste repo que esteja sem projeto (o bd nao sabe de projetos),
   e tira o responsavel das issues que este envio criou.

Time: `bd config get linear.team_id`. Projeto: `bd config get linearsync.project`, ou o prefixo das issues.
O projeto tem de existir no time. O beads-linear-setup do t3-factory deixa tudo isso pronto.

O estado (hashes e horario da ultima rodada) fica em .local/linear-sync-state.json, fora do git e por
maquina: uma maquina sem estado faz uma rodada completa.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

STATE = Path(".local/linear-sync-state.json")
API = "https://api.linear.app/graphql"
USER_AGENT = "beads-linear-sync"
_IDENT = re.compile(r"linear\.app/[^/]+/issue/([A-Z]+-\d+)")
_PUSHED_FIELDS = ("title", "description", "acceptance_criteria", "status", "priority", "issue_type", "labels", "parent")
_BD_SECTION = re.compile(r"(?:^|\n+)## (Acceptance Criteria|Design|Notes)\n+")
_BD_MARKER = re.compile(r"\n?^<!-- bd-idempotency: [0-9a-f]{12} -->$", re.M)
_BD_SECTION_FIELD = {"Acceptance Criteria": "acceptance_criteria", "Design": "design", "Notes": "notes"}
_AUTOLINK = re.compile(r"<(https?://[^>\s]+)>")
_LINKIFIED = re.compile(r"\[([^\]]+)\]\(<?(?:https?://)?\1/?>?\)")
_MD_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!<>~|])")
BD = shutil.which("bd-go") or shutil.which("bd") or "bd"


def gql(query: str, variables: dict | None = None) -> dict:
    req = urllib.request.Request(
        API,
        data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={"Authorization": os.environ["LINEAR_API_KEY"], "Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req) as resp:
        body = json.load(resp)
    if body.get("errors"):
        raise SystemExit(f"Linear: {body['errors']}")
    return body["data"]


def bd(*args: str) -> None:
    subprocess.run([BD, *args], check=True)


def bd_config(key: str, *fallbacks: str) -> str:
    for k in (key, *fallbacks):
        value = subprocess.run([BD, "config", "get", k], check=True, capture_output=True, text=True).stdout.strip()
        if value and not value.endswith("(not set)"):
            return value
    raise SystemExit(f"bd config {key} nao esta definido; rode ~/.t3-factory/skills/beads-linear-setup/setup.py")


def beads() -> list[dict]:
    out = subprocess.run([BD, "list", "--all", "--json"], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def fingerprint(b: dict) -> str:
    data = {k: b.get(k) for k in _PUSHED_FIELDS}
    data["labels"] = sorted(data["labels"] or [])
    data["description"] = data["description"] or None  # a limpeza grava "" onde o bd guardava None
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _flat(text: str) -> str:
    return " ".join(_AUTOLINK.sub(r"\1", _LINKIFIED.sub(r"\1", _MD_ESCAPE.sub(r"\1", text))).split())


def own_description(b: dict) -> str:
    """O bd envia ao Linear a descricao seguida de ## Acceptance Criteria, ## Design e ## Notes, e a puxada
    devolve tudo isso a descricao; cada ida e volta somava uma copia. Tira do fim as secoes iguais ao campo
    do bead (o Linear muda espacos e poe links entre < >), e o marcador que o bd poe ao criar a issue.
    Uma secao editada no Linear fica."""
    description = _BD_MARKER.sub("", b.get("description") or "")
    while heads := list(_BD_SECTION.finditer(description)):
        last = heads[-1]
        field = b.get(_BD_SECTION_FIELD[last.group(1)]) or ""
        if not field or _flat(description[last.end():]) != _flat(field):
            break
        description = description[: last.start()]
    return description


def strip_bd_sections(all_beads: list[dict], dry_run: bool) -> list[str]:
    cleaned = []
    for b in all_beads:
        own = own_description(b)
        if own == (b.get("description") or ""):
            continue
        if not dry_run:
            subprocess.run([BD, "update", b["id"], "--body-file", "-", "--allow-empty-description"], input=own, text=True, check=True, capture_output=True)
        b["description"] = own
        cleaned.append(b["id"])
    return cleaned


def project_id(project: str, team_id: str) -> str:
    found = gql(
        "query($n: String!, $t: ID!) { projects(filter: {name: {eq: $n}, accessibleTeams: {id: {eq: $t}}}) { nodes { id } } }",
        {"n": project, "t": team_id},
    )["projects"]["nodes"]
    if not found:
        raise SystemExit(f"Linear: projeto {project!r} nao existe no time; rode o beads-linear-setup")
    return found[0]["id"]


def changed_in_project(pid: str, since: str | None) -> list[str]:
    issue_filter: dict = {"project": {"id": {"eq": pid}}}
    if since is not None:
        issue_filter["updatedAt"] = {"gt": since}
    idents, after = [], None
    while True:
        page = gql(
            "query($f: IssueFilter, $a: String) { issues(first: 100, after: $a, filter: $f) "
            "{ nodes { identifier } pageInfo { hasNextPage endCursor } } }",
            {"f": issue_filter, "a": after},
        )["issues"]
        idents += [n["identifier"] for n in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            return idents
        after = page["pageInfo"]["endCursor"]


def to_push(all_beads: list[dict], hashes: dict[str, str]) -> list[str]:
    ids = []
    for b in all_beads:
        linked = "linear.app" in (b.get("external_ref") or "")
        if b["status"] == "closed" and not linked:
            continue
        if hashes.get(b["id"]) != fingerprint(b):
            ids.append(b["id"])
    return ids


def assign_project(pid: str, all_beads: list[dict], dry_run: bool) -> list[str]:
    linked = {m.group(1) for b in all_beads if (m := _IDENT.search(b.get("external_ref") or ""))}
    loose, after = [], None
    while True:
        page = gql(
            "query($a: String) { issues(first: 100, after: $a, filter: {project: {null: true}}) "
            "{ nodes { id identifier } pageInfo { hasNextPage endCursor } } }",
            {"a": after},
        )["issues"]
        loose += [n for n in page["nodes"] if n["identifier"] in linked]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    if not dry_run:
        for issue in loose:
            gql(
                "mutation($id: String!, $p: String!) { issueUpdate(id: $id, input: {projectId: $p}) { success } }",
                {"id": issue["id"], "p": pid},
            )
    return sorted(i["identifier"] for i in loose)


def unassign_created(before: list[dict], after: list[dict]) -> list[str]:
    """O Linear atribui ao criador a issue criada pela chave de API, e a puxada levaria isso ao Beads,
    onde um responsavel trava `bd ready --unassigned` e o `bd close` dos agentes. Tira so das recem-criadas:
    uma atribuicao feita a mao no Linear continua valendo."""
    unlinked = {b["id"] for b in before if "linear.app" not in (b.get("external_ref") or "")}
    created = [m.group(1) for b in after if b["id"] in unlinked and (m := _IDENT.search(b.get("external_ref") or ""))]
    for ident in created:
        gql("mutation($id: String!) { issueUpdate(id: $id, input: {assigneeId: null}) { success } }", {"id": ident})
    return created


def main() -> None:
    dry_run = "--dry-run" in sys.argv[1:]
    extra = ["--dry-run"] if dry_run else []
    team_id = bd_config("linear.team_id")
    project = bd_config("linearsync.project", "issue_prefix")
    state = json.loads(STATE.read_text()) if STATE.is_file() else {"last_sync": None, "hashes": {}}
    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")

    pid = project_id(project, team_id)
    if changed := changed_in_project(pid, state["last_sync"]):
        print(f"{len(changed)} issue(s) do projeto {project} mudaram no Linear: puxando")
        bd("linear", "pull", *changed, *extra)
    else:
        print("Linear sem mudancas desde a ultima rodada")

    current = beads()
    if cleaned := strip_bd_sections(current, dry_run):
        print(f"{'Limparia' if dry_run else 'Limpou'} o que o bd anexa a descricao de {len(cleaned)} bead(s): {', '.join(cleaned)}")
    pending = to_push(current, state["hashes"])
    if pending:
        print(f"Enviando {len(pending)} bead(s): {', '.join(pending)}")
        bd("linear", "sync", "--push", "--issues", ",".join(pending), *extra)
        before, current = current, beads()
        if not dry_run and (created := unassign_created(before, current)):
            print(f"Sem responsavel no Linear (criadas agora): {', '.join(created)}")
    else:
        print("Beads sem mudancas desde a ultima rodada")

    moved = assign_project(pid, current, dry_run) if pending else []
    if moved:
        print(f"{len(moved)} issue(s) {'iria(m)' if dry_run else 'foi(foram)'} para o projeto {project}: {', '.join(moved)}")

    if not dry_run:
        # Depois do envio: as issues que este envio tocou nao contam como mudanca do Linear na proxima rodada.
        finished = dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds") if pending else started
        STATE.parent.mkdir(exist_ok=True)
        hashes = {b["id"]: fingerprint(b) for b in current if b["status"] != "closed" or "linear.app" in (b.get("external_ref") or "")}
        STATE.write_text(json.dumps({"last_sync": finished, "hashes": hashes}, indent=1))


if __name__ == "__main__":
    main()
