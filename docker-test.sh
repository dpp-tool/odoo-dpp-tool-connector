#!/bin/sh
# Installs the module on a throw-away Odoo 18 and runs its tests. Usage: ./docker-test.sh [test|serve]
set -e
cd "$(dirname "$0")"
docker network inspect odoodpp >/dev/null 2>&1 || docker network create odoodpp >/dev/null
docker inspect odoodpp-db >/dev/null 2>&1 || docker run -d --name odoodpp-db --network odoodpp \
  -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres postgres:16 >/dev/null
docker start odoodpp-db >/dev/null; sleep 4
if [ "${1:-test}" = "serve" ]; then
  docker rm -f odoodpp-web >/dev/null 2>&1 || true
  docker run -d --name odoodpp-web --network odoodpp -p 127.0.0.1:8069:8069 -v "$PWD":/mnt/extra-addons:ro \
    -e HOST=odoodpp-db -e USER=odoo -e PASSWORD=odoo odoo:18 -d dppdemo -i dpp_tool_connector --without-demo=all
else
  docker run --rm --network odoodpp -v "$PWD":/mnt/extra-addons:ro -e HOST=odoodpp-db -e USER=odoo -e PASSWORD=odoo \
    odoo:18 -d dpptest_$$ -i dpp_tool_connector --without-demo=all --test-tags /dpp_tool_connector --stop-after-init --log-level=warn 2>&1
fi
