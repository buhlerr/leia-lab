#!/bin/sh
# Admin (8000) e API (8080) da Leia so para os conectores do acesso publico e para os containers da
# propria stack (redes internas do Docker, interfaces br-*: o admin chama a API por http://leia-api:8080).
# A LAN entra por eth0 e continua barrada. Idempotente, e a troca e um unico commit do
# iptables-restore: nao ha instante em que a cadeia exista sem o DROP (VIT-33).
#
# Os IPs dos conectores vem de LEIA_FIREWALL_ALLOW (separados por espaco), que o servico le de
# /etc/default/leia-admin-firewall na producao. Os valores reais ficam em docs/OPERACAO.local.md,
# fora do git. Sem a variavel o script para sem tocar no iptables, para nao trancar os conectores.
set -e
allow="${LEIA_FIREWALL_ALLOW:-}"
if [ -z "$(printf '%s' "$allow" | tr -d ' \t')" ]; then
  echo "leia-admin-firewall: LEIA_FIREWALL_ALLOW vazio; nada aplicado" >&2
  exit 1
fi
rules='*filter
:LEIA-ADMIN - [0:0]
'
for src in $allow; do
  case "$src" in
    *[!0-9./]*) echo "leia-admin-firewall: endereco invalido em LEIA_FIREWALL_ALLOW: $src" >&2; exit 1 ;;
  esac
  rules="$rules-A LEIA-ADMIN -s $src -j RETURN
"
done
rules="$rules-A LEIA-ADMIN -i br-+ -j RETURN
-A LEIA-ADMIN -j DROP
"
for port in 8000 8080; do
  set -- DOCKER-USER -p tcp -m conntrack --ctorigdstport "$port" --ctdir ORIGINAL -j LEIA-ADMIN
  iptables -C "$@" 2>/dev/null || rules="$rules-I $*
"
done
printf '%sCOMMIT\n' "$rules" | iptables-restore --noflush
