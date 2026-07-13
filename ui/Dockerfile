# Web tier: Astro UI + RAG /api/chat (retrieval + Claude generation).
# Its own isolated node_modules — no shared deps with the Python ETL.
# Runs as the unprivileged `node` user.
FROM node:22-bookworm

COPY docker-entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

WORKDIR /app
RUN chown -R node:node /app

USER node

EXPOSE 4321

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["npm", "run", "dev"]
