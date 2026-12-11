# leia-lab

Laboratório pessoal de IA aplicada: um pipeline que lê contratos de locação residencial e explica, em português simples, as cláusulas que podem prejudicar quem assina.

## O problema

Quem aluga um imóvel recebe um contrato cheio de termos jurídicos e assina sem entender o que está aceitando. O leia-lab aponta cada cláusula arriscada, diz por quê e mostra a lei que trata do assunto.

## O que é este repositório

Um objeto de estudo da LEIA, projeto de inovação do meu MBA no UniSenac, cujo código fica em um repositório privado. Aqui eu testei um pipeline em etapas, com LangGraph, como alternativa ao loop de agentes usado na LEIA. A comparação e a decisão estão em `docs/research/` e `docs/adr/`. Não há resultado de precisão medido com modelo real.

## Como funciona

| Etapa | O que faz | Usa IA? |
|---|---|---|
| Ler e mascarar | troca nomes, CPFs e endereços por marcadores antes de qualquer chamada externa | Não |
| Classificar | confere se é locação residencial | Sim |
| Ficha | acha prazo, aluguel, garantia e índice | Sim, para escolher |
| Triar | separa as cláusulas e marca os riscos da matriz | Sim |
| Buscar | acha as leis de cada cláusula arriscada (busca híbrida com pgvector) | Sim |
| Redigir | explica cada risco em português simples | Sim |
| Validar e gravar | aplica a gravidade da matriz e grava a análise e a trilha | Não |

A gravidade de um risco nunca vem da IA: vem da matriz de riscos, versionada e editável num painel Django Admin. Cada análise grava qual versão da matriz usou, numa trilha que não pode ser alterada.

## Decisões que tomei

- **Mascarar antes de tudo:** o texto original e o nome do arquivo nunca entram no pipeline, no banco nem no rastreio.
- **Gravidade fora da IA:** o modelo explica, a matriz decide.
- **Trilha própria no Postgres:** ferramenta de rastreio guarda dados por tempo limitado e não registra qual regra decidiu cada ponto.
- **Gabarito para medir:** cláusulas com a resposta esperada, para comparar versões.

Usei agentes de código para implementar e para levantar opções. As decisões acima foram minhas.

## Limites

- A matriz de riscos não foi validada por advogado.
- No gabarito, 7 cláusulas de um contrato foram revisadas por um advogado; as demais são rótulos de protótipo.
- É apoio à leitura, não parecer jurídico.

## Stack

Python 3.12, LangGraph, FastAPI, PostgreSQL com pgvector, Django Admin, Docker, pytest.

## Como rodar

Sem chave de IA, o pipeline roda inteiro com respostas fixas no lugar dos modelos. Isso prova o encadeamento, não a qualidade: veja `docs/MODO-OFFLINE.md`.

```bash
uv sync
docker compose up -d postgres
scripts/ci.sh
```

Termos do domínio: `GLOSSARY.md`.
