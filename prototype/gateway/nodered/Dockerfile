# Smart Parking ISGA - image Node-RED de la passerelle edge
# Noeuds ajoutes : InfluxDB 2 (historique) et SQLite (badges, journal, alertes).
FROM nodered/node-red:4.0

USER root
RUN apk add --no-cache --virtual .build-deps build-base python3 \
 && cd /usr/src/node-red \
 && npm install --no-audit --no-update-notifier --no-fund --omit=dev \
      node-red-contrib-influxdb@^0.7 \
      node-red-node-sqlite@^1 \
 && apk del .build-deps \
 && chown -R node-red:root /usr/src/node-red

COPY entrypoint-smartparking.sh /usr/src/node-red/entrypoint-smartparking.sh
RUN sed -i 's/\r$//' /usr/src/node-red/entrypoint-smartparking.sh \
 && chmod 755 /usr/src/node-red/entrypoint-smartparking.sh

USER node-red
ENTRYPOINT ["/usr/src/node-red/entrypoint-smartparking.sh"]
