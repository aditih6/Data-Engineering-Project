#!/usr/bin/env bash
# Run once on each student's Ubuntu VM: installs Docker + Tailscale and joins the team network.
set -euo pipefail

if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
  echo ">> Docker installed. Log out and back in once so 'docker' works without sudo."
fi

if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi
sudo tailscale up            # opens a login URL: log in with the account invited to the team tailnet

echo
echo "This VM's Tailscale IP (send it to the team, it goes into .env as NODEx_IP):"
tailscale ip -4
