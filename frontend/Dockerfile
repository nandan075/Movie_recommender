FROM node:22-bookworm-slim
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build && chown -R node:node /app/node_modules
USER node
EXPOSE 5173
CMD ["node","node_modules/vite/bin/vite.js","--host","0.0.0.0","--strictPort"]
