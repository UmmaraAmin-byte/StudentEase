#!/bin/bash
# Puts ExamReady on a server paid from the Azure for Students credit. Run it in Azure Cloud Shell
# (https://shell.azure.com, choose Bash), where you are signed in already.
#
#   bash azure.sh               makes the server and installs ExamReady. Safe to run again.
#   bash azure.sh stop          turns the server off, so that it uses much less of the credit
#   bash azure.sh start         turns it on again, with the same address
#   bash azure.sh admin EMAIL   makes the account with this email an administrator
set -euo pipefail

name=examready
repo=https://github.com/UmmaraAmin-byte/StudentEase
# Two processors and 8 GB of memory, cheapest first.
sizes=(Standard_B2as_v2 Standard_B2s_v2 Standard_B2ms)

say() { printf '\n%s\n' "$*"; }
fail() { printf '\n%s\n' "$*" >&2; exit 1; }

group=$(az vm list --query "[?name=='$name'] | [0].resourceGroup" --output tsv)

show() { az vm show --show-details --resource-group "$group" --name "$name" --query "$1" --output tsv; }

# Cloud Shell may forget its key between visits, so the server is told the current one each time.
connect() {
  mkdir -p ~/.ssh
  [ -f ~/.ssh/id_rsa ] || ssh-keygen -q -t rsa -b 4096 -N '' -f ~/.ssh/id_rsa
  az vm user update --resource-group "$group" --name "$name" --username azureuser \
    --ssh-key-value "$(cat ~/.ssh/id_rsa.pub)" --output none
  address=$(show fqdns)
}

remote() {
  ssh -i ~/.ssh/id_rsa -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 \
    "azureuser@$address" "$@"
}

ask() {   # ask QUESTION: puts the answer in $answer
  printf '%s: ' "$1"
  read -r answer
  case $answer in *[\'\$\\]*) fail "Please run this again and enter a text without ' \$ or \\" ;; esac
}

create() {
  say "Preparing your Azure account. This can take a few minutes."
  local provider region size try label regions
  for provider in Microsoft.Compute Microsoft.Network Microsoft.Storage; do
    az provider register --namespace "$provider" --wait --output none
  done
  # A student account may use only a few regions, which Azure chooses for each account.
  regions=$(az policy assignment list --query "[].parameters.listOfAllowedLocations.value[]" --output tsv || true)
  [ -n "$regions" ] || regions="centralindia uaenorth southeastasia westeurope"
  for size in "${sizes[@]}"; do
    for region in $regions; do
      say "Trying $size in $region"
      label=$name$((RANDOM % 9000 + 1000))
      try=$name-$region-$RANDOM
      az group create --name "$try" --location "$region" --output none || continue
      if az vm create --resource-group "$try" --name "$name" --location "$region" --size "$size" \
        --image Ubuntu2404 --admin-username azureuser --generate-ssh-keys \
        --os-disk-size-gb 64 --storage-sku StandardSSD_LRS \
        --public-ip-sku Standard --public-ip-address-dns-name "$label" --output none &&
        az vm open-port --resource-group "$try" --name "$name" --port 80,443 --priority 900 --output none; then
        group=$try
        return
      fi
      # Only the group made a moment ago, so that a half-made server costs nothing.
      az group delete --name "$try" --yes --no-wait || true
    done
  done
  fail "Azure offered no server of this size. Copy the red messages above and send them to Claude."
}

install() {
  connect
  if remote test -f /opt/examready/.installed < /dev/null; then
    say "ExamReady is installed already: https://$address"
    return
  fi
  local owner contact key
  ask "Your name, which students see in the terms of use"; owner=$answer
  ask "Your contact email, which students see"; contact=$answer
  printf 'Your Gemini key (it stays hidden while you paste it, then press Enter): '
  read -rs key
  echo
  case $key in *[!A-Za-z0-9._-]*) fail "That does not look like a Gemini key. Please run this again." ;; esac
  # Through the connection and not as an argument, where other programs could read the key.
  printf "DOMAIN='%s'\nOPERATOR_NAME='%s'\nOPERATOR_CONTACT='%s'\nGEMINI_API_KEY='%s'\nPRICE_PKR=0\n" \
    "$address" "$owner" "$contact" "$key" | remote 'umask 077; cat > answers.env'
  say "Installing. This takes about 15 minutes, and you can leave this window open."
  remote "cat > install.sh" <<END
set -eu
# Room for building the app next to the running one.
[ -f /swapfile ] || { fallocate -l 4G /swapfile; chmod 600 /swapfile; mkswap /swapfile; swapon /swapfile; echo '/swapfile none swap sw 0 0' >> /etc/fstab; }
command -v docker > /dev/null || curl -fsSL https://get.docker.com | sh
[ -d /opt/examready ] || git clone $repo /opt/examready
cd /opt/examready
umask 077
[ -f .env ] || cat .env.example /home/azureuser/answers.env > .env
infra/server.sh install
touch .installed
rm -f /home/azureuser/answers.env
END
  # As a service of its own, it goes on if this window closes.
  # shellcheck disable=SC2016  # $! belongs to the server
  remote 'sudo systemctl reset-failed examready-install 2> /dev/null; systemctl is-active --quiet examready-install ||
    sudo systemd-run --quiet --unit examready-install --setenv HOME=/root bash /home/azureuser/install.sh
    sudo journalctl --follow --output cat --unit examready-install & log=$!
    while systemctl is-active --quiet examready-install; do sleep 5; done; kill $log
    test -f /opt/examready/.installed' < /dev/null ||
    fail "The installation stopped. Copy the last 20 lines above and send them to Claude. Nothing is lost."
  say "ExamReady runs at https://$address"
  echo "In the phone app, type: $address"
}

case ${1:-} in
  '')
    if [ -z "$group" ]; then create; fi
    install
    ;;
  stop | start | admin)
    [ -n "$group" ] || fail "There is no ExamReady server in this account yet."
    case $1 in
      stop) az vm deallocate --resource-group "$group" --name "$name" --output none; say "The server is off." ;;
      start) az vm start --resource-group "$group" --name "$name" --output none; say "On. Wait 3 minutes, then open https://$(show fqdns)" ;;
      admin)
        [[ ${2:-} =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || fail "Write the email too: bash azure.sh admin you@example.com"
        connect
        remote "cd /opt/examready && sudo docker compose exec -T api python -m app.admin make-admin $2" < /dev/null
        ;;
    esac
    ;;
  *) fail "Use: bash azure.sh, or with stop, start or admin EMAIL" ;;
esac
