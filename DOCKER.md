# Local Docker development

Install Docker with a recent Docker Compose version supporting `include`.

From the project root, copy the example and edit it as needed.

```bash
cp .env.example .env
docker compose up --build
```

Open http://localhost:8081 for the web app and http://localhost:8001/docs
for the API documentation. The frontend and backend directories also contain
Compose files that start the same pair of services. Run `docker compose up
--build` from either directory.

The browser calls the API using `EXPO_PUBLIC_API_URL`. If you change
`BACKEND_PORT`, update that URL too. If you change `FRONTEND_PORT`, update
`EXPO_PACKAGER_PROXY_URL` to the matching browser address. Use your machine's
LAN address for the API URL when accessing the web app from another device.
Backend settings can also be supplied in the root `.env`.

SQLite data persists in the `resume-data` Docker volume. Stop services with
`docker compose down`. Rebuild with `docker compose up --build` after source
changes, since the images contain copies of the source files.
