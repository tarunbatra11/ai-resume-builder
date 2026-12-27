FROM node:22-bookworm-slim
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY app.json tsconfig.json ./
COPY src ./src
COPY assets ./assets
EXPOSE 8081
CMD ["npm", "run", "web", "--", "--port", "8081", "--host", "lan"]
