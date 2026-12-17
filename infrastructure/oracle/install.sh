#!/usr/bin/env bash
# Prepara una VM Ubuntu 24.04 de Oracle Cloud para ALBY SmartScan. Ejecutar con: sudo bash install.sh
set -euo pipefail
apt-get update
apt-get install -y docker.io docker-compose-v2 unzip netfilter-persistent iptables-persistent
systemctl enable --now docker
usermod -aG docker "${SUDO_USER:-ubuntu}"
# Las imágenes Ubuntu de Oracle bloquean 80/443 con iptables aunque la Security List los permita.
for port in 80 443; do
  iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null \
    || iptables -I INPUT 6 -p tcp --dport "$port" -m state --state NEW -j ACCEPT
done
netfilter-persistent save
echo "Listo. Cierra la sesión SSH y vuelve a entrar para usar docker sin sudo."
