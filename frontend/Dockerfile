FROM node:20-alpine
ARG FRONTEND_PORT=3055
ENV PORT=$FRONTEND_PORT

WORKDIR /app/frontend
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./

EXPOSE $PORT
CMD ["sh", "-c", "npm run dev -- --host 0.0.0.0 --port $PORT"]
