# syntax=docker/dockerfile:1
# This fork's image, which is RomM's official one with our changes on top, and the tests a
# new release has to pass first. `.github/README.md` has the commands that build it.
#
# Two build contexts come from RomM's own `docker/Dockerfile`, so that their versions always
# match the release: `frontend` is its `frontend-build` stage, and `uv` its `uv-stage`.
ARG ROMM_VERSION
ARG PLAYWRIGHT_VERSION


FROM rommapp/romm:${ROMM_VERSION} AS image
# nginx doesn't run as root, and in some setups nothing does. `go+rX` lets them read these
# files even if the umask of the host that builds the image made them private.
COPY --from=frontend --chmod=go+rX /front/dist /var/www/html
# The official `__version__.py` stays, because it holds the release's number.
COPY --chmod=go+rX --exclude=tests --exclude=romm_test --exclude=__version__.py ./backend /backend
RUN python3 -m compileall -q /backend
COPY --chmod=go+rX ./docker/nginx/default.conf /etc/nginx/nginx.conf


FROM frontend AS frontend-tests
RUN npm run typecheck
RUN npx vitest run --project app \
    src/share-links src/components/GameActions src/utils/auditEvents.test.ts


# Runs against a MariaDB on 127.0.0.1, the only address RomM's test setup accepts.
FROM image AS backend-tests
COPY --from=uv /usr/local/bin/uv /usr/local/bin/uv
COPY ./pyproject.toml ./uv.lock /src/
RUN uv sync --project /src --frozen --no-cache --inexact --extra test
COPY ./backend /backend
COPY ./docker/nginx/default.conf /docker/nginx/default.conf
WORKDIR /backend
ENTRYPOINT []
CMD ["sh", "-c", "valkey-server --save '' --daemonize yes >/dev/null && exec pytest -p no:cacheprovider tests/share_links tests/test_api_import_is_fork_safe.py tests/endpoints/test_openapi_docs.py tests/endpoints/roms/test_download_audit.py"]


# The finished image, plus what `smoke_test.py` needs to check it from the inside.
FROM image AS smoke-tests
COPY ./.github/scripts/seed_e2e_library.py ./.github/scripts/seed_e2e_users.py ./fork/smoke_test.py /smoke/


# Shares a game in a real browser, on the server `E2E_BASE_URL` names.
FROM mcr.microsoft.com/playwright:v${PLAYWRIGHT_VERSION}-noble AS browser-tests
WORKDIR /front
COPY --from=frontend /front ./
ENV CI=1
CMD ["npx", "playwright", "test", "--reporter=list", "rom/share-links.spec.ts", "rom/actions-menu.spec.ts"]
