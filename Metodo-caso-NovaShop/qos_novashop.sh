#!/usr/bin/env bash
# qos_novashop.sh — aplica o revierte AQM + DiffServ en el enlace de salida.
# Idempotente: puede ejecutarse varias veces sin duplicar configuración.
#
# Uso:
#   ./qos_novashop.sh apply  <interfaz> <ancho_banda_mbit>
#   ./qos_novashop.sh revert <interfaz>

set -euo pipefail

ACCION="${1:?Uso: $0 apply|revert <interfaz> [ancho_banda_mbit]}"
IFACE="${2:?Falta la interfaz, ej: eth0}"
BW="${3:-1000}"

limpiar() {
    tc qdisc del dev "$IFACE" root 2>/dev/null || true
}

aplicar() {
    limpiar
    tc qdisc add dev "$IFACE" root handle 1: htb default 30
    tc class add dev "$IFACE" parent 1: classid 1:1 htb rate "${BW}mbit"
    tc class add dev "$IFACE" parent 1:1 classid 1:10 htb rate $((BW*30/100))mbit ceil "${BW}mbit" prio 0  # EF checkout
    tc class add dev "$IFACE" parent 1:1 classid 1:20 htb rate $((BW*50/100))mbit ceil "${BW}mbit" prio 1  # AF navegación
    tc class add dev "$IFACE" parent 1:1 classid 1:30 htb rate $((BW*20/100))mbit ceil "${BW}mbit" prio 2  # BE estáticos

    tc qdisc add dev "$IFACE" parent 1:10 fq_codel
    tc qdisc add dev "$IFACE" parent 1:20 fq_codel
    tc qdisc add dev "$IFACE" parent 1:30 fq_codel

    # Clasificación por puerto de la pasarela de pago (nunca por payload: PCI-DSS)
    tc filter add dev "$IFACE" parent 1: protocol ip u32 match ip dport 8443 0xffff flowid 1:10

    echo "QoS aplicado en $IFACE (EF/AF/BE con FQ-CoDel, ${BW}mbit)."
}

revertir() {
    limpiar
    echo "QoS revertido en $IFACE (cola por defecto del sistema)."
}

case "$ACCION" in
    apply)  aplicar ;;
    revert) revertir ;;
    *) echo "Acción no reconocida: $ACCION (usa apply|revert)"; exit 1 ;;
esac
