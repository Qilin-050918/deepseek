FROM node:24-bookworm-slim AS build
WORKDIR /web
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN npm install --global pnpm@12.30.1 && pnpm install --frozen-lockfile
COPY tsconfig.json vite.config.ts index.html ./
COPY src ./src
COPY tests ./tests
RUN pnpm run build

FROM nginx:stable-alpine
COPY --from=build /web/dist/ /usr/share/nginx/html/
# Compose 将 deploy/web.conf 只读挂载为默认站点，不把仓库根目录作为构建上下文。
