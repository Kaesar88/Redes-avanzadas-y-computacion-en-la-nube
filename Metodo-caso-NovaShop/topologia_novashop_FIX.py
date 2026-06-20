#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
topologia_novashop.py — laboratorio Mininet del Método Caso 01. (FIX bufferbloat residual)

CAMBIO CLAVE respecto al original:
TCLink(use_htb=True) crea un HTB+qdisc en LOS DOS extremos del enlace
servidor<->switch (srv-eth0 Y s1-ethX). El script original solo sustituía
la qdisc de srv-eth0 por FQ-CoDel, dejando intacta la cola FIFO por defecto
que Mininet pone en el lado del switch (s1-ethX) limitando al mismo ancho
de banda. Esa segunda cola, nunca tocada, seguía bufferbloateando el
tráfico aunque "srv-eth0" mostrara fq_codel limpio.

Solución: identificar también la interfaz del switch hacia el servidor y
aplicarle la MISMA disciplina de cola (fifo gigante o fq_codel) que a
srv-eth0, para que ambos extremos del enlace de salida estén coordinados.
"""
import argparse

try:
    from mininet.net import Mininet
    from mininet.node import OVSBridge
    from mininet.link import TCLink
    from mininet.cli import CLI
    from mininet.log import setLogLevel, info
except ImportError:
    raise SystemExit(
        "Mininet no está instalado. En Linux:  sudo apt install mininet\n"
        "En macOS/Windows usa la VM oficial de Mininet o Containerlab "
        "(ver novashop.clab.yml).")


def apply_qdisc(node, iface, bw, aqm, queue_pkts):
    """Aplica la misma disciplina de cola (FIFO gigante o AQM) a una interfaz dada."""
    node.cmd("tc qdisc del dev %s root 2>/dev/null" % iface)
    node.cmd("tc qdisc add dev %s root handle 1: htb default 10" % iface)
    node.cmd("tc class add dev %s parent 1: classid 1:1 htb rate %dmbit burst 15k" % (iface, bw))
    node.cmd("tc class add dev %s parent 1:1 classid 1:10 htb rate %dmbit" % (iface, bw))

    if aqm and aqm != "fifo":
        if aqm == "cake":
            node.cmd("tc qdisc add dev %s parent 1:10 cake bandwidth %dmbit" % (iface, bw))
        else:
            node.cmd("tc qdisc add dev %s parent 1:10 %s" % (iface, aqm))
        info("    -> %s con HTB (rate %d Mbit) en %s\n" % (aqm, bw, iface))
    else:
        node.cmd("tc qdisc add dev %s parent 1:10 handle 10: pfifo limit %d" % (iface, queue_pkts))
        info("    -> FIFO con límite de %d paquetes (bufferbloat) en %s\n" % (queue_pkts, iface))


def build(bw, delay, clients, aqm, queue_pkts):
    net = Mininet(switch=OVSBridge, link=TCLink, controller=None)
    info("*** Creando servidor y switch de borde\n")
    server = net.addHost("srv", ip="10.0.0.254/24")
    s1 = net.addSwitch("s1")

    # Enlace servidor <-> switch: ESTE es el cuello de botella (enlace de salida).
    link = net.addLink(server, s1, bw=bw, delay="%dms" % delay, use_htb=True)

    info("*** Creando %d cliente(s)\n" % clients)
    for i in range(1, clients + 1):
        h = net.addHost("cli%d" % i, ip="10.0.0.%d/24" % i)
        net.addLink(h, s1, bw=1000, delay="1ms")   # acceso rápido; el cuello es la salida

    net.start()

    # Nombres reales de las dos interfaces que forman el enlace de salida.
    # link.intf1 -> lado servidor (srv-eth0); link.intf2 -> lado switch (s1-ethX)
    srv_iface = link.intf1.name
    sw_iface = link.intf2.name

    info("\n*** Disciplina de cola del enlace de salida (AMBOS extremos: %s y %s):\n"
         % (srv_iface, sw_iface))

    # Aplica la MISMA disciplina a los dos extremos del enlace.
    # Antes solo se tocaba srv-eth0 y el lado del switch quedaba con el
    # HTB+FIFO por defecto de TCLink, manteniendo el bufferbloat oculto.
    apply_qdisc(server, srv_iface, bw, aqm, queue_pkts)
    apply_qdisc(s1, sw_iface, bw, aqm, queue_pkts)

    info("    Comprueba con:\n")
    info("      srv tc -s qdisc show dev %s\n" % srv_iface)
    info("      s1 tc -s qdisc show dev %s\n" % sw_iface)

    info("\n*** Laboratorio listo. Ideas (ver lab_qos.sh y README):\n")
    info("    srv iperf3 -s &\n")
    info("    cli1 iperf3 -c 10.0.0.254 -t 30 &      # carga de fondo\n")
    info("    cli2 ping -c 50 10.0.0.254             # mide la latencia bajo carga\n")
    info("    (repite con --aqm fq_codel y compara el RTT)\n\n")
    CLI(net)
    net.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bw", type=int, default=100, help="Mbit/s del enlace de salida")
    ap.add_argument("--delay", type=int, default=10, help="ms de propagación base")
    ap.add_argument("--clients", type=int, default=3)
    ap.add_argument("--aqm", default="fifo",
                    choices=["fifo", "fq_codel", "codel", "cake"],
                    help="disciplina de cola del enlace de salida")
    ap.add_argument("--queue-pkts", type=int, default=2000,
                    help="tamaño de la cola FIFO en paquetes (grande = bufferbloat)")
    args = ap.parse_args()
    setLogLevel("info")
    build(args.bw, args.delay, args.clients, args.aqm, args.queue_pkts)
